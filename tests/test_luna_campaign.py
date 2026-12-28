"""The paid Luna path with a fake OpenAI transport: strict schema, one repair, hard budget."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from app.agent_schemas import Decision, evidence_bound_schema
from app.approvals import decide
from app.bootstrap import seed
from app.capabilities import load_config
from app.errors import DomainError
from app.execution import dispatch
from app.learning_analysis import capture_terminal_campaigns
from app.main import create_app
from app.mock_agents import execute
from app.models import (
    Agent,
    AgentMessage,
    Approval,
    Artifact,
    ArtifactFile,
    BudgetAccount,
    BudgetReservation,
    CostEntry,
    Job,
    ModelRoute,
    ResearchPortfolio,
    SharedExperience,
    SourceObservation,
    TeamTask,
    Workflow,
)
from app.openai_provider import OpenAIProvider
from app.product_engine import prepare_product
from app.product_response import response_contract
from app.products import acceptance_digest
from app.queue import claim_job, finish_job
from app.response_binding import lesson_sources
from app.role_contracts import CONTRACTS
from app.team_memory import experiences
from app.workflow_controls import resume_guard, state
from app.workflow_schemas import WorkflowCreate
from app.workflows import advance_workflows, create_workflow, refresh_costs

LIMITS = {
    "financial-analyst": ("0.12288", 4096),
    "independent-reviewer": ("0.90112", 8192),
    "learning": ("0.016384", 16384),
    "manager": ("0.57344", 8192),
    "marketing": ("0.01024", 4096),
    "market-research": ("0.12288", 4096),
    "performance": ("0.01024", 4096),
    "product-creator": ("0.24576", 32768),
    "quality": ("0.1024", 4096),
}
NICHE = "repairable cable management clips"
DOUBTS = [
    "No supplied source shows that anybody pays for this",
    "No attributed prices of competing products",
    "Costs and platform fees are assumptions only",
    "The sample of public discussions is small and biased",
    "No comparable trend measurement is available",
]


def live(settings, budget="0.5"):
    return settings.model_copy(
        update={
            "mode": "LIVE",
            "paid_calls_enabled": True,
            "api_budget": Decimal(budget),
            "openai_api_key": SecretStr("offline-fake-key"),
            "usd_pln_rate": Decimal(load_config("models.json")["fx"]["usd_pln"]),
            "fx_valid_until": (datetime.now(UTC) + timedelta(days=1)).isoformat(),
        }
    )


def start(
    factory, settings, *, cost="0.25", niches=(), generation=None, purpose="experiment", steps=24
):
    with factory.begin() as s:
        seed(s)
        for agent in s.scalars(select(Agent)):
            limit, tokens = LIMITS[agent.id]
            agent.task_limit_usd, agent.max_output_tokens = Decimal(limit), tokens
        for account in s.scalars(select(BudgetAccount)):
            limit = LIMITS.get(account.key.removeprefix("agent:"), ("1",))[0]
            account.limit_usd = Decimal(1) if account.key == "system" else Decimal(limit)
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "openai")):
            route.enabled = route.id.endswith(".test.openai.3")
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Offline Luna path",
                objective="Find one small useful digital product for English-speaking makers",
                niches=list(niches),
                provider="openai",
                max_cost_usd=Decimal(cost),
                max_steps=steps,
                autonomous=True,
                start_paused=True,
                purpose=purpose,
                generation=generation,
            ),
            "offline-luna",
        )
        wid = workflow.id
    advance_workflows(factory, settings)
    with factory.begin() as s:
        # Prepared is not started: no job exists before the owner's grant and start.
        assert s.scalar(select(func.count()).select_from(Job)) == 0
        grant = s.scalar(select(Approval).where(Approval.status == "pending"))
        assert grant.kind == "campaign_execution"
        decide(s, grant.id, Decision(decision="approve", reason="Offline transport only"))
    with factory.begin() as s:
        workflow = s.get(Workflow, wid)
        resume_guard(s, workflow)
        workflow.status = "running"
    return wid


def body(text, *, usage, status="completed"):
    return {
        "id": "resp-" + uuid.uuid4().hex,
        "object": "response",
        "created_at": 1,
        "status": status,
        "incomplete_details": None if status == "completed" else {"reason": "max_output_tokens"},
        "model": "gpt-6-luna",
        "output": [
            {
                "id": "msg",
                "type": "message",
                "role": "assistant",
                "status": status,
                "content": [{"type": "output_text", "text": text, "annotations": []}],
            }
        ],
        "usage": {
            "input_tokens": usage[0],
            "output_tokens": usage[1],
            "total_tokens": sum(usage),
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        },
    }


def conforms(value, schema, defs, path="$"):
    """The subset of JSON Schema used for strict output; returns the first violations."""
    if "$ref" in schema:
        return conforms(value, defs[schema["$ref"].removeprefix("#/$defs/")], defs, path)
    if "anyOf" in schema:
        tried = [conforms(value, item, defs, path) for item in schema["anyOf"]]
        return [] if any(not item for item in tried) else min(tried, key=len)
    kinds = {
        "object": dict,
        "array": list,
        "string": str,
        "boolean": bool,
        "integer": int,
        "number": (int, float),
        "null": type(None),
    }
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: {value!r} not in enum"]
    if "const" in schema and value != schema["const"]:
        return [f"{path}: not const"]
    if "type" in schema and not isinstance(value, kinds[schema["type"]]):
        return [f"{path}: not {schema['type']}"]
    errors = []
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        if set(value) != set(properties):
            errors.append(f"{path}: keys {sorted(set(value) ^ set(properties))}")
        for key in set(value) & set(properties):
            errors += conforms(value[key], properties[key], defs, f"{path}.{key}")
    if isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", 10**6):
            errors.append(f"{path}: item count {len(value)}")
        for index, item in enumerate(value):
            errors += conforms(item, schema.get("items", {}), defs, f"{path}[{index}]")
    if isinstance(value, str) and not (
        schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 10**6)
    ):
        errors.append(f"{path}: length {len(value)}")
    return errors


def violations(request):
    """What a strict provider would never have returned for this very request."""
    return lambda value: conforms(value, schema_of(request), schema_of(request).get("$defs", {}))


def schema_of(request):
    return request["text"]["format"]["schema"]


def step(factory, settings, respond, requests, usage=(6000, 1200), *, strict=False):
    """One worker tick; the real adapter runs, only its HTTP transport is fake."""
    advance_workflows(factory, settings)
    claim = claim_job(factory, "offline-luna", settings=settings)
    if not claim:
        return None
    dispatch(factory, claim, settings)

    def handle(request):
        requests.append(json.loads(request.content))
        text, status = respond(claim)
        if strict:
            assert violations(requests[-1])(json.loads(text)) == [], claim.snapshot["team_phase"]
        return httpx2.Response(200, json=body(text, usage=usage, status=status))

    with httpx2.Client(transport=httpx2.MockTransport(handle)) as client:
        outcome = OpenAIProvider(api_key="fake", authorized=True, http_client=client).execute(
            claim.snapshot,
            claim.payload["text"],
            "offline",
            images=[
                item["data_url"]
                for item in (claim.snapshot.get("visual_input") or {}).get("images", [])
            ],
        )
    finish_job(factory, claim, prepare_product(outcome, claim.snapshot, claim.payload["text"]))
    return claim


BRIEF = {
    "goal": "A printable gauge that shows which clearance fits on this printer",
    "customer": "Makers who design mating printed parts",
    "criteria": [
        {
            "id": "clear_use",
            "dimension": "usability",
            "requirement": "Explain how to read the gauge",
            "verification": "design_review",
        },
        {
            "id": "real_size",
            "dimension": "functionality",
            "requirement": "The stored part has measurable dimensions",
            "verification": "measurement",
        },
    ],
}
HOLE = {
    "id": "pin",
    "object": "7.5 mm test pin",
    "kind": "through_hole",
    "size_mm": 7.5,
    "length_mm": 5,
    "max_play_mm": 0.8,
}
PRODUCT = {
    "selection": "auto",
    "requirements": {"category": "utility_3d", "deliverables": ["stl"]},
    "template": "declarative-product-v1",
    "design_brief": {**BRIEF, "checks": {"fits": [HOLE]}},
}
DESIGN = {
    "rationale": "One plate with a single test hole keeps the print short",
    "solid": {
        "nodes": [
            {"id": "plate", "operation": "box", "size_mm": [40, 20, 6]},
            {"id": "hole", "operation": "cylinder", "size_mm": [8, 8, 10]},
            {"id": "gauge", "operation": "difference", "inputs": ["plate", "hole"]},
        ],
        "output": "gauge",
    },
    "fit_locations": [{"fit": "pin", "node": "hole", "axis": "z"}],
}


class Luna:
    """Contract-complete answers as cautious as the real model: it never fully endorses."""

    def __init__(self, **changes):
        self.changes, self.seen = changes, []

    def __call__(self, claim):
        context = json.loads(claim.payload["text"])
        role, stage = claim.snapshot["role"], claim.snapshot["stage"]
        self.seen.append((stage, context))
        value = execute(claim.snapshot, claim.payload["text"])["result"]
        contract = response_contract(role, claim.payload["text"])
        value = {key: item for key, item in value.items() if key in contract.model_fields}
        if role in {"manager", "independent_reviewer"}:
            value.update(recommendation="research_more", confidence="low", risks=DOUBTS)
        if stage.startswith("look-"):  # Most tests are not about the shared refinement.
            value["recommendation"] = "proceed"
        if stage.startswith(("niches", "research")):
            for finding in value["findings"]:
                finding["category"] = "utility_3d"
        if stage == "order":
            value["product_order"] = PRODUCT
        if stage == "questions":
            value = {"questions": []}
        if stage == "order-final":
            value["product_order"] = context["coordination"]["current_order"]
        if role == "product_creator" and stage != "questions":
            value["generation"] = {"design": DESIGN}
        if role == "learning":
            value["lessons"] = [lesson(context["learning_analysis"])]
        if stage in self.changes:
            value.update(self.changes[stage](context))
        answer = contract.model_validate(value).model_dump(mode="json")
        design = (answer.get("generation") or {}).get("design") or {}
        for item in (design.get("solid") or {}).get("nodes", []):
            del item["position_mm"]  # The provider's schema does not offer it.
        return json.dumps(answer), "completed"


def faulty(context, issue, verdict="fail"):
    """Quality points at one criterion of the order; the rest passes on the stored files."""
    contract = context["product"]["review_contract"]
    refs = [ref for ref in contract["evidence"] if ref.startswith(("file:", "design:"))][:4]
    refs += [ref for ref in contract["evidence"] if ref.startswith("measurement:")][:2]
    return {
        "verdict": "fail",
        "issues": [issue],
        "requirement_reviews": [
            {
                "criterion_id": item["id"],
                "verdict": verdict if index == 0 else "pass",
                "evidence_refs": refs,
                "explanation": "Judged from the stored files only",
                "correction": "Explain the scale" if index == 0 else "",
            }
            for index, item in enumerate(contract["criteria"])
        ],
    }


def lesson(analysis):
    return {
        "conclusion": "Rejected answers cost a call without new evidence",
        "recommendation": "Check supplied identifiers before answering",
        "source_job_ids": [sorted(lesson_sources(analysis))[0]],
        "scope": "process",
        "target_agents": ["manager"],
    }


@pytest.fixture
def free_sources(monkeypatch):
    """The search is real host code; only the public network read is replaced."""
    from app import niche_search

    found = []

    def collect(session, adapter, query):
        found.append((adapter, query))
        if adapter == "owner_import" or "drawer" not in query:
            return {"status": "ok", "sources": [], "network_request": adapter != "owner_import"}
        row = SourceObservation(
            fingerprint=uuid.uuid4().hex * 2,
            niche=query,
            url=f"https://example.org/found/{len(found)}",
            title="Drawer dividers never fit",
            excerpt="How can I print a divider? The clearance fails on my printer",
            evidence_type="public_discussion",
            reliability="unverified",
            provenance={"adapter": adapter},
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        session.add(row)
        session.flush()
        return {"status": "ok", "sources": [row], "network_request": True}

    monkeypatch.setattr(niche_search, "collect_sources", collect)
    return found


def run(factory, settings, wid, luna, *, ticks=120):
    requests, stages = [], []
    for _ in range(ticks):
        claim = step(factory, settings, luna, requests, usage=(9600, 1800), strict=True)
        if claim:
            stages.append(claim.snapshot["stage"])
        with factory() as s:
            if s.get(Workflow, wid).status != "running":
                break
    refresh_costs(factory)
    return requests, stages


def report(session, workflow):
    return (
        workflow.status,
        workflow.error_code,
        workflow.brief.get("execution_blocker"),
        [
            (j.execution_snapshot["stage"], j.status, j.error_code)
            for j in session.scalars(select(Job).order_by(Job.created_at))
        ],
    )


LESSON = ["learning", "learning_review"]
LOOKS = ["look-manager", "look-reviewer"]
FULL = [
    "niches",
    "research",
    "finance",
    "manager",
    "reviewer",
    "order",
    "questions",
    "product",
    "quality",
    *LOOKS,
    "acceptance",
    *LESSON,
]


def test_the_owners_routes_give_four_roles_a_stronger_model(factory, settings, free_sources):
    """Switching the routes off is the whole way back: every other test here runs without them."""
    settings = live(settings, "3")
    wid = start(factory, settings, cost="2.95")
    strong = {"product-creator": "decision"}
    strong |= dict.fromkeys(("manager", "market-research", "quality"), "visual")
    with factory.begin() as s:
        for account in s.scalars(select(BudgetAccount)):
            account.limit_usd = Decimal(3)
        for name, alias in strong.items():
            agent, model = s.get(Agent, name), load_config("models.json")["models"][alias]
            agent.task_limit_usd = Decimal("1.6")
            s.add(
                ModelRoute(
                    id=f"{name}.strong",
                    role=agent.role,
                    provider="openai",
                    model=model["id"],
                    complexity=3,
                    input_per_million=Decimal(model["input"]),
                    cached_input_per_million=Decimal(model["cached"]),
                    output_per_million=Decimal(model["output"]),
                    max_input_tokens=65536,
                    max_output_tokens={"product-creator": 16384, "manager": 8192}.get(name, 4096),
                    enabled=True,
                    price_valid_until=datetime.now(UTC) + timedelta(days=1),
                )
            )
    run(factory, settings, wid, Luna())
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        used = {
            (job.agent_id, job.execution_snapshot["route"]["model"])
            for job in s.scalars(select(Job))
        }
        for name, model in used:
            alias = strong.get(name, "economy")
            assert model == load_config("models.json")["models"][alias]["id"], name
        assert set(strong) < {name for name, _ in used}


def test_cautious_luna_leads_from_an_objective_to_an_accepted_product(
    factory, settings, free_sources
):
    settings, luna = live(settings), Luna()
    wid = start(factory, settings)
    requests, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert sorted(stages) == sorted(FULL) and stages[:3] == FULL[:3]
        assert stages[5:8] == FULL[5:8] and stages[-3:] == FULL[-3:]
        # The researcher's niches were searched, never the text of the objective.
        assert {adapter for adapter, _ in free_sources} >= {"hn", "github.repositories"}
        assert not any("english-speaking" in query for _, query in free_sources)
        assert workflow.brief["selected_niche"] == "drawer divider sizes"
        compared = dict(luna.seen)["research"]["coordination"]["candidates"]
        # Niches without a source are compared too: a missing source is a risk, not a verdict.
        assert len(compared) == 4 and not workflow.brief.get("rejected_niches")
        assert [item["niche"] for item in compared if item["evidence_ids"]] == [
            "drawer divider sizes"
        ]
        assert dict(luna.seen)["research"]["sources"]
        jobs = {j.execution_snapshot["stage"]: j for j in s.scalars(select(Job))}
        # Both decisions saw research and finance, one identical package and no other opinion.
        assert jobs["manager"].payload == jobs["reviewer"].payload
        package = json.loads(jobs["manager"].payload["text"])
        figures = package["financial_analysis"]["calculations"]
        assert package["research"]["selected_niche"] == "drawer divider sizes"
        assert figures["basis"] == "agent_assumptions" and "price" in figures["assumed_fields"]
        assert "decisions" not in package
        # The Creator received the Manager's concrete order.
        order = json.loads(jobs["product"].payload["text"])
        assert order["generation"]["design_brief"]["goal"] == BRIEF["goal"]
        assert set(order["decisions"]) == {"manager", "reviewer", "order"}
        artifact = s.scalar(select(Artifact))
        assert artifact.qa["passed"] and "stl" in str(artifact.manifest["generation"])
        # Nothing was published and no decision is waiting; publication stays with the owner.
        assert not s.scalar(select(Approval).where(Approval.status == "pending"))
        spent = s.scalar(select(func.sum(CostEntry.amount)))
        assert workflow.spent_usd == spent <= Decimal("0.25")
        assert len(requests) == s.scalar(select(func.count()).select_from(CostEntry)) == 14
        root = s.scalar(select(ResearchPortfolio))
        assert len(root.state["candidates"]) == 4 and root.state["frontier"] == []
        for job in s.scalars(select(Job)):
            assert job.execution_snapshot["route"]["max_output_tokens"] == LIMITS[job.agent_id][1]
        assert sorted(r["max_output_tokens"] for r in requests) == sorted(
            LIMITS[job.agent_id][1] for job in s.scalars(select(Job))
        )
        for request in requests:
            assert request["model"] == "gpt-6-luna"
            assert request["text"]["format"]["strict"] is True


@pytest.mark.parametrize("stage", ["manager", "reviewer"])
@pytest.mark.parametrize("reason", ["need", "rights", "safety", "feasibility"])
def test_only_a_hard_blocker_stops_before_production(
    factory, settings, free_sources, stage, reason
):
    settings = live(settings)
    blocker = {"reason": reason, "explanation": "A concrete fact from the supplied package"}
    wid = start(factory, settings)
    _, stages = run(factory, settings, wid, Luna(**{stage: lambda _: {"hard_blockers": [blocker]}}))
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert (workflow.status, workflow.error_code) == ("stopped", "blocked_" + reason)
        assert sorted(stages) == sorted([*FULL[:5], *LESSON])
        assert s.scalar(select(func.count()).select_from(Artifact)) == 0


def test_a_plain_rejection_without_a_hard_reason_is_a_recorded_risk(
    factory, settings, free_sources
):
    settings = live(settings)
    wid = start(factory, settings)
    run(factory, settings, wid, Luna(reviewer=lambda _: {"recommendation": "reject"}))
    with factory() as s:
        assert s.get(Workflow, wid).status == "completed"
        advice = s.scalar(select(AgentMessage).where(AgentMessage.recipient == "owner"))
        assert json.loads(advice.body)["recommendation"] == "reject"


@pytest.mark.parametrize("status", ["source_error", "backoff", "incomplete_measurement"])
def test_broken_sources_never_hold_the_campaign(factory, settings, monkeypatch, status):
    from app import niche_search

    def collect(session, adapter, query):
        late = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
        return {"status": status, "sources": [], "network_request": False, "resume_at": late}

    monkeypatch.setattr(niche_search, "collect_sources", collect)
    settings = live(settings)
    luna = Luna()
    wid = start(factory, settings)
    _, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        # The purchase case decides; the missing sources stay visible as unknowns and risks.
        assert workflow.status == "completed", report(s, workflow)
        assert sorted(stages) == sorted(FULL)
        assert dict(luna.seen)["research"]["sources"] == []
        assert {item["status"] for item in workflow.brief["search"]["log"]} == {status}


def test_quality_and_manager_can_each_send_the_product_back(
    factory, pg_engine, settings, free_sources
):
    settings = live(settings)
    issue = {"severity": "major", "description": "The scale is not explained"}
    luna = Luna(
        quality=lambda context: faulty(context, issue),
        **{
            "acceptance-r1": lambda _: {
                "recommendation": "reject",
                "reasons": ["The order asks for a readable scale"],
            }
        },
    )
    wid = start(factory, settings)
    _, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert stages[7] == "product" and sorted(stages[8:11]) == [*LOOKS, "quality"]
        # The customer's look runs beside each quality check.
        assert [stage for stage in stages[11:] if not stage.startswith("look-")] == [
            "product-r1",
            "quality-r1",
            "acceptance-r1",
            "product-r2",
            "quality-r2",
            "acceptance-r2",
            *LESSON,
        ]
        seen = dict(luna.seen)
        assert seen["product-r1"]["feedback"]["issues"][0] == issue
        assert "readable scale" in json.dumps(seen["product-r2"]["feedback"]["final_acceptance"])
        assert s.scalar(select(func.count()).select_from(Artifact)) == 3
        last = s.scalar(select(Artifact).order_by(Artifact.created_at.desc()).limit(1)).id
        # A real correction outgrew the input limit: it repeated the market material and the
        # same design three times. The order is settled, so only what must change is sent.
        for key in ("product-r1", "product-r2"):
            assert not {"sources", "research", "market_intelligence"} & set(seen[key])
            assert seen[key]["generation"]["design_brief"]["goal"] == BRIEF["goal"]
            assert seen[key]["previous_product"]["design"]["solid"]["output"] == "gauge"
            assert not {"observed_product", "product_review"} & set(seen[key]["feedback"])
        assert not {"sources", "research", "file_checks"} & set(seen["acceptance-r2"])
        assert seen["acceptance-r2"]["quality"]["verdict"] == "pass"
        assert seen["acceptance-r2"]["artifact_qa"]["passed"]
    # Three versions are one product in the panel: only the newest is listed.
    with TestClient(create_app(settings, pg_engine)) as client:
        headers = {"Authorization": "Bearer " + settings.api_token.get_secret_value()}
        listed = client.get("/v1/products", headers=headers).json()
        assert [item["id"] for item in listed] == [str(last)]
        history = client.get(f"/v1/products/{last}/versions", headers=headers).json()
        assert len(history) == 3


def pictures(request):
    return [part for part in request["input"][0]["content"] if part["type"] == "input_image"]


def test_the_team_refines_one_product_by_its_pictures(factory, settings, free_sources):
    settings, views = live(settings), {"look-manager": "Dull front", "look-reviewer": "Thin edge"}

    def look(stage):
        return lambda _: {"recommendation": "research_more", "reasons": [views[stage]]}

    luna = Luna(**{stage: look(stage) for stage in views})
    wid = start(factory, settings)
    requests, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        # Quality had passed the first version, yet it is refined; then the customer looks again.
        assert stages[11] == "product-r1"
        assert sorted(stages[12:14]) == ["look-manager-r1", "quality-r1"]
        assert stages[14:] == ["acceptance-r1", *LESSON]
        assert "open_issues" not in workflow.brief
        assert workflow.brief["team_review"] is True
    seen, sent = dict(luna.seen), dict(zip(stages, requests, strict=True))
    team = seen["product-r1"]["feedback"]["team_review"]
    assert team == {"manager": ["Dull front"], "reviewer": ["Thin edge"]}
    for stage in stages:
        shown = stage.startswith(("quality", "look", "acceptance")) or stage == "product-r1"
        assert len(pictures(sent[stage])) == (4 if shown else 0), stage
    # The Creator sees its own previous version; nobody's text carries the picture bytes.
    names = [item["name"] for item in seen["product-r1"]["visual_context"]["images"]]
    assert names == [f"photo-{number}.png" for number in range(1, 5)]
    assert "data_url" not in json.dumps(seen["product-r1"])
    assert seen["look-manager"]["research"] and "finance" not in seen["look-manager"]


def test_without_a_valid_picture_quote_the_campaign_goes_on_blind(
    factory, settings, free_sources, monkeypatch
):
    monkeypatch.setattr("app.visual_quality.vision_quote", lambda model, now: None)
    settings = live(settings)
    wid = start(factory, settings)
    requests, stages = run(factory, settings, wid, Luna())
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
    assert not set(LOOKS) & set(stages) and not any(pictures(item) for item in requests)


def test_a_look_nobody_would_pay_for_is_corrected_and_then_named():
    from types import SimpleNamespace

    from app.process import Outcome, product_stages

    def task(revision):
        return SimpleNamespace(
            key=f"product-r{revision}", kind="creation", status="succeeded", revision=revision
        )

    brief, passed = {"team_review": True}, {"verdict": "pass", "file_checks": {"passed": True}}
    dull = {"recommendation": "research_more", "reasons": ["A door knob."]}
    results = {f"quality-r{number}": {**passed, "issues": []} for number in (1, 2)}
    results |= {"look-manager-r1": dull, "look-manager-r2": dull, "look-reviewer": dull}
    (stage,) = product_stages(brief, [task(1)], results, ())
    assert stage.key == "product-r2" and "look-manager-r1" in stage.after
    # With no correction left the campaign ends, but the owner is told the truth.
    (stage,) = product_stages(brief, [task(1), task(2)], results, ())
    assert stage.key == "acceptance-r2"
    results["acceptance-r2"] = {"recommendation": "proceed"}
    with pytest.raises(Outcome) as end:
        product_stages(brief, [task(1), task(2)], results, ())
    assert (end.value.code, end.value.open_issues) == (None, ["Nie do sprzedaży: A door knob."])


def test_a_correction_that_breaks_a_sound_version_does_not_replace_it():
    from types import SimpleNamespace

    from app.process import Outcome, product_stages

    products = [
        SimpleNamespace(key=f"product-r{n}", kind="creation", status="succeeded", revision=n)
        for n in (1, 2)
    ]
    dull = {"recommendation": "research_more", "reasons": ["Plain."]}
    results = {
        "quality-r1": {"verdict": "pass", "issues": [], "file_checks": {"passed": True}},
        "quality-r2": {"verdict": "fail", "issues": [], "file_checks": {"passed": False}},
        "look-manager-r1": dull,
        "look-manager-r2": dull,
    }
    brief = {"team_review": True}
    (stage,) = product_stages(brief, products, results, ())
    assert stage.key == "acceptance-r1" and stage.after[0] == "product-r1"
    results["acceptance-r1"] = {"recommendation": "proceed"}
    with pytest.raises(Outcome) as end:
        product_stages(brief, products, results, ())
    assert end.value.open_issues == ["Nie do sprzedaży: Plain. [najlepsza wersja: 2]"]


def test_the_best_looking_usable_version_stays_when_the_corrections_are_used_up():
    from types import SimpleNamespace

    from app.process import product_stages

    def task(key, n, kind="creation"):
        return SimpleNamespace(key=f"{key}-r{n}", kind=kind, status="succeeded", revision=n)

    products = [task("product", n) for n in (0, 1, 2)]
    results = {"quality": {"verdict": "fail", "issues": [], "file_checks": {"passed": False}}}
    results["look-manager"] = {"recommendation": "research_more", "appeal": 9}
    for n, appeal in ((1, 6), (2, 4)):
        results[f"quality-r{n}"] = {"verdict": "fail", "file_checks": {"passed": True}}
        results[f"look-manager-r{n}"] = {"recommendation": "research_more", "appeal": appeal}
    looks = [task("look-manager", n, "assessment") for n in (1, 2)]
    # A broken file never wins, however nice; and nobody decides before the last look is in.
    (stage,) = product_stages({"team_review": True}, products + looks, results, ())
    assert stage.key == "acceptance-r1" and stage.after[0] == "product-r1"
    # Equal marks: the correction gained nothing, so the earlier version stays.
    results["look-manager-r2"]["appeal"] = 6
    (stage,) = product_stages({"team_review": True}, products + looks, results, ())
    assert stage.key == "acceptance-r1"
    del results["look-manager-r2"]
    stages = product_stages({"team_review": True}, products + looks[:1], results, ())
    assert [stage.key for stage in stages] == ["look-manager-r2"]


@pytest.mark.parametrize("broken", [False, True])
def test_the_first_design_sees_real_objects_and_never_waits_for_them(
    factory, settings, free_sources, monkeypatch, broken
):
    import io

    from PIL import Image

    asked, buffer = [], io.BytesIO()
    Image.new("RGB", (60, 40), "green").save(buffer, "PNG")

    def fetch(url, timeout, agent):
        assert "(owner@example.org)" in agent
        asked.append(url)
        if broken:
            raise OSError("offline")
        if url.startswith("https://thumb.wikimedia.org/"):
            return buffer.getvalue()
        if len(asked) == 1:
            return b'{"error": {"code": "cirrussearch-too-busy-error"}}'
        info = {
            "thumburl": "https://thumb.wikimedia.org/a.png",
            "descriptionurl": f"https://commons.wikimedia.org/{len(asked)}",
        }
        page = {"index": 1, "title": "File:Bowl.png", "imageinfo": [info]}
        return json.dumps({"query": {"pages": {"1": page}}}).encode()

    monkeypatch.setattr("app.public_research.get_bytes", fetch)
    monkeypatch.setattr("app.public_research.time.sleep", lambda seconds: None)
    queries = {"product_order": PRODUCT, "reference_queries": ["carved bowl", "glazed: bowl"]}
    settings, luna = live(settings), Luna(order=lambda _: queries)
    settings.public_contact = "owner@example.org"
    wid = start(factory, settings)
    requests, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
    sent = dict(zip(stages, requests, strict=True))
    assert len(pictures(sent["product"])) == (0 if broken else 2)
    assert "glazed+bowl" in "".join(asked)


def test_a_lost_opinion_does_not_stop_the_product():
    from types import SimpleNamespace

    from app.process import product_stages

    def task(key, status="succeeded"):
        return SimpleNamespace(
            key=key, kind="creation" * (key == "product"), status=status, revision=0
        )

    tasks = [task("product"), task("look-manager", "failed"), task("look-reviewer")]
    results = {"product": {}, "look-reviewer": {"recommendation": "proceed"}}
    (stage,) = product_stages({"team_review": True}, tasks, results, ())
    assert stage.key == "quality"
    results["quality"] = {"verdict": "pass", "issues": [], "file_checks": {"passed": True}}
    (stage,) = product_stages({"team_review": True}, tasks, results, ())
    assert stage.key == "acceptance"


def test_what_nobody_can_check_is_a_risk_and_not_a_correction(factory, settings, free_sources):
    settings = live(settings)
    doubt = {"severity": "major", "description": "Nobody printed the part or opened it in Excel"}
    luna = Luna(quality=lambda context: faulty(context, doubt, "unverifiable"))
    wid = start(factory, settings)
    _, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert "product-r1" not in stages
        result = next(
            job.result for job in s.scalars(select(Job)) if job.agent_id == "quality" and job.result
        )
        assert (result["agent_verdict"], result["verdict"]) == ("fail", "pass")
        assert result["product_review"]["unverified_risks"] == ["clear_use"]
        # The doubt itself stays visible for the Manager's and the owner's decision.
        assert result["issues"] == [{**doubt, "severity": "minor", "recorded_as": "risk"}]
        assert doubt["description"] in json.dumps(dict(luna.seen)["acceptance"]["quality"])
        # A default size that nobody ordered once failed a correct part.
        assert dict(luna.seen)["quality"]["product"]["dimensions"] is None


def test_quality_sees_the_stored_workbook_and_its_calculated_rows():
    from types import SimpleNamespace

    from app.dynamic_products import sheet_files
    from app.product_specs import ProductSpec
    from app.quality_evidence import file_contents

    columns = [
        {"key": "hours", "label": "Hours", "kind": "number"},
        {"key": "rate", "label": "Rate", "kind": "number"},
        {
            "key": "amount",
            "label": "Amount",
            "kind": "calculated",
            "operation": "multiply",
            "operands": ["hours", "rate"],
        },
    ]
    raw = {
        "template": "declarative-product-v1",
        "selection": "explicit",
        "formats": ["xlsx"],
        "requirements": {"category": "template", "deliverables": ["xlsx"]},
        "design_brief": {"goal": "Track billable hours", "customer": "Freelancers"},
        "design": {"rationale": "One table is enough here", "sheet": {"columns": columns}},
    }
    spec = ProductSpec.model_validate(raw)
    files = [
        SimpleNamespace(name=name, content=content) for name, content in sheet_files(spec).items()
    ]
    seen = file_contents(files, spec.model_dump(mode="json"))["workbook.xlsx"]
    assert seen["sheets"][0]["headers"] == ["Hours", "Rate", "Amount"]
    assert seen["sheets"][0]["first_row_formulas"]["Amount"].startswith("=IF(")
    blank, filled = seen["calculated_examples"]
    assert blank == {"inputs": "blank", "results": {"Amount": "blank"}}
    assert filled["results"] == {"Amount": "6.0000"}
    broken = [SimpleNamespace(name="workbook.xlsx", content=b"not a workbook")]
    assert file_contents(broken, {}) == {"workbook.xlsx": {"unreadable": True}}


def test_a_solid_in_separate_pieces_goes_back_with_the_measured_gap(
    factory, pg_engine, settings, free_sources
):
    """Campaign 004 delivered a clip whose cable seat floated above the rest."""
    floating = {
        "rationale": "The upper pad was meant to rest on the plate",
        "solid": {
            "nodes": [
                {"id": "plate", "operation": "box", "size_mm": [40, 20, 6], "center_mm": [0, 0, 3]},
                {
                    "id": "pad",
                    "operation": "box",
                    "size_mm": [10, 10, 4],
                    "center_mm": [0, 0, 15],
                },
                {"id": "clip", "operation": "union", "inputs": ["plate", "pad"]},
            ],
            "output": "clip",
        },
        "fit_locations": [{"fit": "pin", "node": "pad", "axis": "z"}],
    }
    settings, wid = live(settings), start(factory, settings)
    luna = Luna(product=lambda _: {"generation": {"design": floating}})
    _, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert "quality-r1" in stages and "product-r2" not in stages
        feedback = dict(luna.seen)["product-r1"]["feedback"]
        (name,) = feedback["failed_file_checks"]
        assert feedback["failed_file_checks"][name] == ["one_piece", "functional_fits"]
        measured = feedback["measured_in_failed_files"][name]
        # The Creator is told which ordered function the file lacks, not only that it failed.
        (missing,) = measured["functional_fits"]
        assert missing["object"] == HOLE["object"] and "solid material" in missing["problem"]
        assert measured["piece_count"] == 2
        assert [piece["gap_to_nearest_mm"] for piece in measured["separate_pieces"]] == [
            [0, 0, 7]
        ] * 2
        assert "open_issues" not in workflow.brief
        # The Creator sees where its parts really are, not only the numbers it wrote.
        nodes = dict(luna.seen)["product-r1"]["previous_product"]["design"]["solid"]["nodes"]
        assert nodes[1]["real_range"] == {"from_mm": [-5, -5, 13], "to_mm": [5, 5, 17]}
        assert not any("position_mm" in item for item in nodes)
        faulty_part = s.scalar(select(Artifact).order_by(Artifact.created_at).limit(1))
        stl = s.scalar(
            select(ArtifactFile).where(
                ArtifactFile.artifact_id == faulty_part.id, ArtifactFile.name.endswith(".stl")
            )
        )
        path = f"/v1/products/{faulty_part.id}/files/{stl.id}/preview"
    # A part that misses its order once disappeared from the panel instead of being shown.
    with TestClient(create_app(settings, pg_engine)) as client:
        headers = {"Authorization": "Bearer " + settings.api_token.get_secret_value()}
        shown = client.get(path, headers=headers)
        assert shown.status_code == 200 and shown.json()["kind"] == "mesh"


def test_one_question_round_ends_in_the_managers_final_order(factory, settings, free_sources):
    settings, wider = live(settings), {**HOLE, "size_mm": 7.2}
    question = {"question": "Which pin size decides about the fit?", "proposal": "Use 7.2 mm"}

    def decide_order(context):
        order = context["coordination"]["current_order"]
        assert context["coordination"]["creator_questions"] == [question]
        checks = {**order["design_brief"]["checks"], "fits": [wider]}
        return {
            "product_order": {**order, "design_brief": {**order["design_brief"], "checks": checks}}
        }

    luna = Luna(questions=lambda _: {"questions": [question]}, **{"order-final": decide_order})
    wid = start(factory, settings)
    _, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert stages[5:9] == ["order", "questions", "order-final", "product"]
        seen = dict(luna.seen)
        # The review costs little: it sees the order, not the market material again.
        assert seen["questions"]["generation"]["design_brief"]["goal"] == BRIEF["goal"]
        assert not {"sources", "research"} & set(seen["questions"])
        fits = seen["product"]["generation"]["design_brief"]["checks"]["fits"]
        assert [item["size_mm"] for item in fits] == [7.2]
        # No product was made of the questions, and Quality got the measured function.
        assert s.scalar(select(func.count()).select_from(Artifact)) == 1
        evidence = seen["quality"]["product"]["review_contract"]["evidence"]
        (measured,) = evidence["measurement:openscad.stl:functional_fits"]
        assert measured["passed"] and measured["measured"]["diameter_mm"] == pytest.approx(
            8, abs=0.1
        )


def test_a_solid_ordered_without_a_measurable_function_is_repaired(factory, settings, free_sources):
    settings, attempts = live(settings), []

    def order(context):
        attempts.append(context["coordination"].get("recovery_feedback"))
        return {} if len(attempts) > 1 else {"product_order": {**PRODUCT, "design_brief": BRIEF}}

    wid = start(factory, settings)
    run(factory, settings, wid, Luna(order=order))
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert attempts[0] is None and "checks.fits" in attempts[1]["instruction"]


def test_the_order_keeps_the_part_and_the_host_picks_the_tools(factory, settings, free_sources):
    """Campaign 007: a part with a leaflet was refused, so a mere document replaced it."""
    settings, attempts = live(settings), []

    def order(context):
        attempts.append(context["coordination"])
        kind = {"category": "document", "deliverables": ["pdf"]}
        if len(attempts) > 1:
            kind = {"category": "utility_3d", "deliverables": ["stl", "html"], "max_adapters": 1}
        return {"product_order": {**PRODUCT, "requirements": kind}}

    wid, requests, luna = start(factory, settings), [], Luna(order=order)
    for _ in range(120):  # Not strict: the provider's schema would already refuse the document.
        step(factory, settings, luna, requests)
        with factory() as s:
            if s.get(Workflow, wid).status != "running":
                break
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert attempts[0]["production"]["categories"] == ["utility_3d"]
        assert "not replace a part" in attempts[1]["recovery_feedback"]["instruction"]
        assert workflow.brief["product_order"]["requirements"]["max_adapters"] == 3
        names = {row.name for row in s.scalars(select(ArtifactFile))}
        assert {"openscad.stl", "original-workbook.html"} <= names


def test_a_sentence_broken_into_lines_is_still_in_the_document():
    from app.design_validation import validate_dynamic_file
    from app.product_recipes import _pdf

    sentence = "Measure actual lid sizes and test fit and grip before specifying or using a design"
    raw = {
        "template": "declarative-product-v1",
        "selection": "explicit",
        "formats": ["pdf"],
        "requirements": {"category": "document", "deliverables": ["pdf"]},
        "design_brief": {
            "goal": "Explain the measurements",
            "customer": "Makers",
            "checks": {"required_text": [sentence]},
        },
        "design": {"rationale": "Plain text is enough here"},
    }
    text = {"heading": "Limits", "body": "Before anything else is done, please " + sentence}
    product = {
        "title": "Brief",
        "description": "About lids",
        "sections": [text],
        "usage_instructions": "Read it",
        "provenance_notes": [],
    }
    assert validate_dynamic_file("workbook.pdf", _pdf(product), raw)["checks"]["required_text"]
    text["body"] = "Something else"
    assert not validate_dynamic_file("workbook.pdf", _pdf(product), raw)["checks"]["required_text"]


def test_an_opening_larger_than_the_allowed_part_is_not_ordered():
    from app.product_engine import check_ordered_functions
    from app.product_specs import ProductSpec

    checks = {"fits": [{**HOLE, "size_mm": 25}], "max_extents_mm": [26, 20, 20]}
    order = {**PRODUCT, "design_brief": {**BRIEF, "checks": checks}}
    with pytest.raises(DomainError, match="product_order_contradictory"):
        check_ordered_functions(ProductSpec.model_validate(order))
    checks["max_extents_mm"] = [40, 30, 25]
    check_ordered_functions(ProductSpec.model_validate(order))


@pytest.mark.parametrize("only_repeats", [False, True])
def test_a_new_campaign_does_not_repeat_an_earlier_product(
    factory, settings, free_sources, only_repeats
):
    from app.niche_search import repeats

    assert repeats("bench cable clip", ["desk cable clip"])
    assert repeats("cable organizer", ["desk cable clip", "bench cable clip"])
    assert repeats("cord end holder", ["desk cable clip"])  # Campaign 008: other words, same thing.
    assert not repeats("drill bit holder", ["desk cable clip", "bench cable clip"])
    assert not repeats("cable label", ["desk cable clip"])
    assert not repeats("shelf bracket spacer", ["desk cable clip", "bench cable clip"])
    settings, luna = live(settings), Luna()
    if only_repeats:
        luna.changes["niches"] = lambda context: {
            "findings": [
                {
                    "niche": "desk cable clip",
                    "customer": "Makers",
                    "need": "Unknown",
                    "opportunity": "One small part",
                    "category": "utility_3d",
                    "evidence_ids": [],
                    "score": None,
                    "confidence": "low",
                    "unknowns": [],
                }
            ]
        }
    wid = start(factory, settings)
    with factory.begin() as s:
        root = s.get(Workflow, wid)
        s.add(
            Workflow(
                **{
                    column.key: getattr(root, column.key)
                    for column in Workflow.__table__.columns
                    if column.key not in {"id", "brief", "status", "idempotency_key", "created_at"}
                },
                id=uuid.uuid4(),
                brief={**root.brief, "selected_niche": "small cable clip"},
                status="completed",
                idempotency_key="an earlier campaign",
            )
        )
    _, stages = run(factory, settings, wid, luna, ticks=70)
    seen = dict(luna.seen)
    second = "-2" if only_repeats else ""
    assert ("niches-2" in stages) is only_repeats
    for stage in ("niches", "niches" + second, "research" + second):
        # The register belongs to the host: the researcher never reads what was made before.
        assert "small cable clip" not in json.dumps(seen[stage])
        assert not seen[stage].get("agent_memory") and not seen[stage].get("shared_experience")
    with factory() as s:
        brief = s.get(Workflow, wid).brief
        assert "cable clip breaks" not in [item["niche"] for item in brief["candidates"]]
        dropped = "desk cable clip" if only_repeats else "cable clip breaks"
        assert dropped in brief["rejected_niches"]


@pytest.mark.parametrize("always", [False, True])
def test_a_niche_nobody_would_pay_for_gives_way_to_the_next_ones(
    factory, settings, free_sources, always
):
    from app.process import worth_paying

    settings = live(settings)

    def free_is_enough(context):
        rows = findings(context)
        return {"findings": rows, "selected_niche": rows[0]["niche"]}

    def findings(context):
        return [
            {
                "niche": item["niche"],
                "customer": "Makers",
                "need": "Unknown",
                "opportunity": "One small part",
                "category": "utility_3d",
                "evidence_ids": [],
                "score": None,
                "confidence": "low",
                "unknowns": [],
                "purchase": {
                    "buyer": "Makers",
                    "occasion": "A tidy bench",
                    "price_usd": 3,
                    "free_alternative": "Hundreds of free files",
                    "reason_to_pay": "Only a slightly nicer look",
                    "against_free": "same_or_worse",
                },
            }
            for item in context["coordination"]["candidates"]
        ]

    keys = ["research", "research-2", "research-3"] if always else ["research"]
    wid, luna = start(factory, settings), Luna(**dict.fromkeys(keys, free_is_enough))
    _, stages = run(factory, settings, wid, luna, ticks=300)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert stages[:3] == ["niches", "research", "niches-2"], report(s, workflow)
        assert "drawer divider sizes" in workflow.brief["rejected_niches"]
        assert worth_paying([{"purchase": {"against_free": "slightly_better"}}])
        # The owner wants to see a product: after three sets the last choice is made anyway.
        assert workflow.status == "completed", report(s, workflow)
        assert ("research-3" in stages) is always and "product" in stages


@pytest.mark.parametrize(
    ("title", "excerpt", "expected"),
    [
        ("Looking for a specific drill bit holder", "It reduces chatter", True),
        ("How do I store my drills?", "The bits roll off the bench", True),
        ("Apple Designer Talks About Steve Jobs", "The cable has no strain relief", False),
        ("Drilling core for gold", "word " * 40 + "a bit of luck", False),
        ("sportst", "Sports Terminal for Linux", False),
    ],
)
def test_only_sources_about_the_niche_count(title, excerpt, expected):
    from types import SimpleNamespace

    from app.niche_search import on_topic

    source = SimpleNamespace(title=title, excerpt=excerpt, provenance={"adapter": "hn"})
    assert on_topic(source, "drill bit holder") is expected
    source.provenance = {"owner_import": True}
    assert on_topic(source, "drill bit holder")


def test_a_closed_cavity_is_not_a_second_piece():
    import trimesh

    from app.design_validation import solid_pieces

    cavity = trimesh.creation.box((4, 4, 4))
    cavity.invert()
    hollow = trimesh.util.concatenate([trimesh.creation.box((10, 10, 10)), cavity])
    assert solid_pieces(hollow)[0] == 1


@pytest.mark.parametrize("decision", ["proceed", "reject"])
def test_after_three_corrections_the_campaign_ends_with_the_last_version(
    factory, settings, free_sources, decision
):
    settings = live(settings)
    issue = {"severity": "major", "description": "The scale is not explained"}
    answers = {
        key: lambda context: faulty(context, issue)
        for key in ("quality", "quality-r1", "quality-r2", "quality-r3")
    }
    answers["acceptance-r3"] = lambda _: {"recommendation": decision, "reasons": ["No scale"]}
    wid, luna = start(factory, settings, steps=30), Luna(**answers)
    _, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert (workflow.status, workflow.error_code) == ("completed", None), report(s, workflow)
        assert stages[-3:] == ["acceptance-r3", *LESSON] and "quality-r3" in stages
        assert "product-r4" not in stages
        # The faults are not hidden: they stay with the result, and publication stays closed.
        assert workflow.brief["open_issues"][0] == issue["description"]
        shown = state(s, workflow, settings)["blockers"]
        assert issue["description"] in shown[0]["solution"]
        last = s.scalar(select(Artifact).order_by(Artifact.created_at.desc()).limit(1))
        with pytest.raises(DomainError, match="product_quality_required"):
            acceptance_digest(s, last)


def test_owner_niches_and_recipe_skip_the_steps_they_replace(factory, settings, free_sources):
    settings = live(settings)
    wid = start(
        factory, settings, niches=[NICHE, "drawer divider sizes"], generation={"formats": ["html"]}
    )
    luna = Luna(product=lambda _: {"generation": None})
    _, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert sorted(stages) == sorted(set(FULL) - {"niches", "order", "questions", *LOOKS})
        assert workflow.brief["selected_niche"] == "drawer divider sizes"


def test_learning_reviews_the_finished_campaign_and_waits_for_the_owner(
    factory, settings, free_sources
):
    settings, luna = live(settings), Luna(learning_review=lambda _: {"recommendation": "proceed"})
    wid = start(factory, settings)
    run(factory, settings, wid, luna)
    seen = dict(luna.seen)
    offered = seen["learning"]["learning_analysis"]["campaign_reviews"]
    assert [item["workflow_id"] for item in offered] == [str(wid)]
    assert offered[0]["terminal_status"] == "completed"
    checked = seen["learning_review"]["learning"]
    assert checked["lessons"] and checked["campaign_report"]["workflow_id"] == str(wid)
    for _ in range(2):
        capture_terminal_campaigns(factory)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert "closing" not in workflow.brief
        rows = s.scalars(select(SharedExperience)).all()
        reports = [row for row in rows if row.content.get("campaign_review")]
        assert len(reports) == 1  # The host's later capture does not repeat the same ending.
        assert reports[0].content["campaign_review"]["analysis_status"] == "reviewed"
        lessons = [row for row in rows if "lesson_index" in row.content]
        assert lessons and not any(row.content["owner_approved"] for row in lessons)
        # Agents of the next campaign get a lesson only after the owner's approval.
        text = lessons[0].content["summary"]
        assert text not in str(experiences(s, agent_id="manager", limit=50))
        lessons[0].content = {
            **lessons[0].content,
            "owner_approved": True,
            "review_verdict": "approve",
        }
        s.flush()
        assert text in str(experiences(s, agent_id="manager", limit=2))
        s.rollback()


@pytest.mark.parametrize("stage", ["learning", "learning_review"])
def test_a_failed_lesson_never_changes_the_campaign_result(factory, settings, free_sources, stage):
    settings, luna = live(settings), Luna()
    wid = start(factory, settings)

    def respond(claim):
        if claim.snapshot["stage"] == stage:
            return "{}", "completed"
        return luna(claim)

    requests = []
    for _ in range(120):
        step(factory, settings, respond, requests)
        with factory() as s:
            if s.get(Workflow, wid).status != "running":
                break
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert (workflow.status, workflow.error_code) == ("completed", None), report(s, workflow)
        assert "closing" not in workflow.brief and s.scalar(select(Artifact)).qa["passed"]


def test_a_failed_campaign_is_also_reviewed_by_learning(factory, settings, free_sources):
    settings, luna = live(settings), Luna()
    wid = start(factory, settings)
    requests, stages = [], []

    def respond(claim):
        stages.append(claim.snapshot["stage"])
        return ("{}", "completed") if stages[-1] == "finance" else luna(claim)

    for _ in range(120):
        step(factory, settings, respond, requests)
        with factory() as s:
            if s.get(Workflow, wid).status != "running":
                break
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "failed" and workflow.error_code.startswith("task_failed:")
        assert stages[-2:] == LESSON, report(s, workflow)


def test_strategy_review_fits_current_limits_on_luna(factory, settings):
    settings = live(settings)
    with factory.begin() as s:
        seed(s)
        # An earlier failed campaign waits for Learning, exactly as in the real database.
        past = create_workflow(
            s,
            WorkflowCreate(
                title="Earlier failed campaign",
                niches=["earlier niche"],
                provider="openai",
                max_cost_usd=Decimal("0.1"),
                start_paused=True,
            ),
            "earlier-failed",
        )
        past.status, past.error_code = "failed", "product_revision_limit"
    capture_terminal_campaigns(factory)
    wid = start(factory, settings, purpose="strategy")
    luna = Luna()
    _, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        assert stages == ["performance", "learning", "learning_review"]


@pytest.mark.parametrize("fault", ["cut", "contract", "rule"])
def test_bad_or_cut_answer_is_repaired_once_then_stops(factory, settings, free_sources, fault):
    settings, requests, luna = live(settings), [], Luna()
    wid = start(factory, settings, niches=[NICHE, "drawer divider sizes"])

    def broken(claim):
        text, _ = luna(claim)
        if claim.snapshot["stage"] in LESSON:
            return text, "completed"
        if fault == "cut":
            return text[:200], "incomplete"
        value = json.loads(text)
        if fault == "contract":
            value["findings"][0]["confidence"] = "certain"
        else:
            value["selected_niche"] = "a niche nobody compared"
        return json.dumps(value), "completed"

    for _ in range(40):
        step(factory, settings, broken, requests)
    assert len(requests) == 2 + len(LESSON)  # The failure itself is reviewed, never retried.
    feedback = json.loads(requests[1]["input"][0]["content"][0]["text"])["coordination"][
        "recovery_feedback"
    ]
    if fault == "cut":
        assert feedback["error_code"] == "openai_incomplete"
        assert "shorter complete answer" in feedback["instruction"]
    elif fault == "contract":
        assert feedback["error_code"] == "invalid_structured_output"
    else:
        # A strict provider could not return it at all; the host still checks it.
        assert feedback["error_code"] == "selected_niche_unknown"
        assert "coordination.candidates" in feedback["instruction"]
    refresh_costs(factory)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "failed"
        # All paid attempts count towards the campaign limit and nothing stays reserved.
        spent = s.scalar(select(func.sum(CostEntry.amount)))
        campaign = s.scalar(select(BudgetAccount).where(BudgetAccount.key.like("campaign:%")))
        assert workflow.spent_usd == campaign.spent_usd == spent > 0 and campaign.held_usd == 0
        assert campaign.limit_usd == Decimal("0.25")
        assert s.scalar(select(func.count()).select_from(CostEntry)) == 4
        assert not s.scalar(select(BudgetReservation).where(BudgetReservation.status == "held"))


def test_a_repaired_assessment_keeps_its_frozen_evidence(factory, settings, free_sources):
    settings, requests, luna, seen = live(settings), [], Luna(), []

    def respond(claim):
        text, status = luna(claim)
        if claim.snapshot["stage"] == "reviewer":
            seen.append(json.loads(claim.payload["text"]))
            if len(seen) == 1:
                return text[:100], "incomplete"
        return text, status

    wid = start(factory, settings)
    for _ in range(60):
        step(factory, settings, respond, requests)
        if len(seen) == 2:
            break
    first, second = seen
    assert second["coordination"].pop("recovery_feedback")["error_code"] == "openai_incomplete"
    first["coordination"].pop("recovery_feedback", None)
    assert second == first
    with factory() as s:
        task = s.scalar(select(TeamTask).where(TeamTask.key == "reviewer"))
        assert s.get(Workflow, wid).status == "running"
        assert task.specification["recovery_attempts"] == 1


def test_repair_that_does_not_fit_the_budget_is_never_sent(factory, settings):
    settings, requests = live(settings), []
    # Enough for the first reservation; its real cost leaves too little for a second one.
    wid = start(factory, settings, cost="0.004")
    for _ in range(4):
        step(
            factory,
            settings,
            lambda claim: ("{", "incomplete"),
            requests,
            usage=(6000, 4096),
        )
    assert len(requests) == 1
    with factory() as s:
        w = s.get(Workflow, wid)
        assert w.status == "failed" and w.error_code == "no_affordable_route"
        assert s.scalar(select(func.count()).select_from(Job)) == 1


def bound(role, **coordination):
    context = {"sources": [], "coordination": coordination}
    return evidence_bound_schema(CONTRACTS[role].model_json_schema(), json.dumps(context))


def test_each_step_offers_only_its_own_fields():
    production = {"deliverables": ["stl", "xlsx"], "categories": ["utility_3d", "template"]}
    names = bound("market_research", kind="research", step="name_candidates", production=production)
    assert names["properties"]["selected_niche"] == {"type": "null"}
    category = names["$defs"]["Finding"]["properties"]["category"]
    assert category["enum"] == ["template", "utility_3d"]
    assert names["$defs"]["Finding"]["properties"]["purchase"] == {"type": "null"}
    compare = bound(
        "market_research",
        kind="research",
        step="compare_candidates",
        candidates=[{"niche": "one"}, {"niche": "two"}],
    )
    assert compare["properties"]["selected_niche"]["anyOf"][0]["enum"] == ["one", "two"]
    assert compare["$defs"]["Finding"]["properties"]["niche"]["enum"] == ["one", "two"]
    assert compare["$defs"]["Finding"]["properties"]["purchase"] == {"$ref": "#/$defs/PurchaseCase"}
    decision = bound("manager", kind="assessment", phase="initial_assessment")
    # Doubts have one place only, and an unreachable shape costs no tokens.
    assert decision["properties"]["blockers"]["maxItems"] == 0
    assert "maxItems" in decision["properties"]["risks"]
    assert "ProductSpec" not in decision["$defs"] and "HardBlocker" in decision["$defs"]
    order = bound(
        "manager",
        kind="planning",
        step="product_order",
        production=production,
        visual_review_available=False,
    )
    assert order["properties"]["product_order"] == {"$ref": "#/$defs/ProductSpec"}
    spec = order["$defs"]["ProductSpec"]["properties"]
    assert spec["design"] == {"type": "null"} and spec["design_brief"].keys() == {"$ref"}
    needs = order["$defs"]["ProductRequirements"]["properties"]
    assert needs["deliverables"]["items"]["enum"] == ["stl", "xlsx"]
    assert "visual" not in order["$defs"]["ProductCriterion"]["properties"]["verification"]["enum"]
    finance = bound("financial_analyst", kind="finance", owner_inputs={"currency": "EUR"})
    assert finance["$defs"]["AssumedEconomics"]["properties"]["currency"]["enum"] == ["EUR"]
    # Outside the process, for example in commerce, the former contract is unchanged.
    commerce = bound("manager")
    assert commerce["properties"]["blockers"].get("maxItems") != 0
    assert commerce["properties"]["product_order"] == {"type": "null"}


def test_every_repairable_error_has_a_concrete_hint():
    from app.response_repair import HINTS, instruction

    for code, hint in HINTS.items():
        assert len(hint) > 30 and code not in hint, code
        assert "widen scope" in instruction(code)


@pytest.mark.parametrize("change", ["physical", "visual", "adapter"])
def test_a_product_that_can_never_pass_is_rejected_before_it_is_paid_for(change):
    from app.errors import DomainError
    from app.product_engine import check_proposed_product
    from app.product_specs import ProductSpec

    check_proposed_product(ProductSpec.model_validate(PRODUCT), visual_review=False)
    value = json.loads(json.dumps(PRODUCT))
    if change == "adapter":
        value["design_brief"]["allowed_adapters"] = ["unknown_tool"]
    else:
        value["design_brief"]["criteria"][0]["verification"] = change
    code = (
        "product_requirements_unavailable"
        if change == "adapter"
        else ("product_criterion_unverifiable")
    )
    with pytest.raises(DomainError, match=code):
        check_proposed_product(ProductSpec.model_validate(value), visual_review=False)
