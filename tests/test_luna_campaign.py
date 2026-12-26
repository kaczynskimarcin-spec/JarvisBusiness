"""The paid Luna path with a fake OpenAI transport: strict schema, one repair, hard budget."""

import json
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import httpx2
import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app.agent_schemas import Decision, evidence_bound_schema
from app.approvals import decide
from app.bootstrap import seed
from app.capabilities import load_config
from app.execution import dispatch
from app.learning_analysis import capture_terminal_campaigns
from app.mock_agents import execute
from app.models import (
    Agent,
    Approval,
    Artifact,
    BudgetAccount,
    BudgetReservation,
    CostEntry,
    Job,
    ModelRoute,
    ResearchPortfolio,
    SourceObservation,
    TeamTask,
    Workflow,
)
from app.openai_provider import OpenAIProvider
from app.product_engine import prepare_product
from app.product_response import response_contract
from app.queue import claim_job, finish_job
from app.research_contracts import EvidenceResearchPlan
from app.response_binding import lesson_sources
from app.role_contracts import CONTRACTS
from app.workflow_controls import resume_guard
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
    "product-creator": ("0.24576", 8192),
    "quality": ("0.1024", 4096),
}
RECORDED = json.loads(
    (Path(__file__).parent / "fixtures/luna_planning_answers.json").read_text(encoding="utf-8")
)
NICHE = "repairable cable management clips"


def question(**values):
    return {
        "hypothesis_key": None,
        "category": "utility_3d",
        "gap": "need",
        "query": "cable clip breaks",
        "adapter": "hn",
        "rationale": "Look for reported problems",
        "acceptance_criterion": "Two attributed reports",
        **values,
    }


def plan(**values):
    return {
        "direction": "continue",
        "reason": "Collect evidence before any choice",
        "hypotheses": [],
        "questions": [question()],
        **values,
    }


AGENTS = [
    {"id": "manager", "task_kinds": ["planning", "assessment"], "competencies": ["analysis"]},
    {
        "id": "product-creator",
        "task_kinds": ["creation"],
        "competencies": ["creation"],
        "selectable_tools": ["product.build"],
    },
    {"id": "financial-analyst", "task_kinds": ["finance"], "competencies": ["finance"]},
]


def bound(context, role="manager"):
    return evidence_bound_schema(CONTRACTS[role].model_json_schema(), json.dumps(context))


def test_schema_states_the_rules_that_rejected_the_old_luna_plans():
    context = {
        "sources": [],
        "market_intelligence": {"opportunities": [{"id": "a" * 24}]},
        "research_control": {
            "collection_authorized": True,
            "authorized_adapters": {"hn": {}, "github.issues": {}},
        },
        "coordination": {"kind": "planning", "phase": "planning", "available_agents": AGENTS},
    }
    defs = bound(context)["$defs"]
    fields = defs["EvidenceQuestion"]["properties"]
    assert fields["hypothesis_key"] == {"type": "null"}
    assert "null" not in json.dumps(fields["category"])
    assert fields["adapter"]["enum"] == ["github.issues", "hn"]
    # Only the opportunities supplied in this request, or none.
    candidate = defs["GroundedHypothesis"]["properties"]["candidate_id"]
    assert candidate["anyOf"][0]["enum"] == ["a" * 24]
    tasks = {
        item["properties"]["agent_id"]["enum"][0]: item["properties"]
        for item in defs["TaskProposal"]["anyOf"]
    }
    assert tasks["financial-analyst"]["kind"]["enum"] == ["finance"]
    assert tasks["financial-analyst"]["generation"] == {"type": "null"}
    assert tasks["financial-analyst"]["tool_choices"] == {"type": "null"}
    assert tasks["product-creator"]["generation"] != {"type": "null"}
    message = defs["MessageProposal"]["properties"]
    assert message["recipient"]["enum"][-1] == "owner" and message["reply_to"] == {"type": "null"}
    context["sources"] = [{"id": str(uuid.uuid4())}]
    question = bound(context)["$defs"]["EvidenceQuestion"]["properties"]
    assert question["hypothesis_key"] != {"type": "null"}


def test_schema_follows_phase_purpose_depth_and_available_checks():
    context = {
        "brief": {"purpose": "experiment"},
        "research_control": {"collection_authorized": True},
        "coordination": {
            "kind": "assessment",
            "phase": "initial_assessment",
            "available_agents": AGENTS,
            "visual_review_available": False,
        },
    }
    assessment = bound(context)
    offered = assessment["$defs"]["TaskProposal"]["anyOf"]
    assert [item["properties"]["kind"]["enum"] for item in offered] == [["finance"]]
    assert "ProductSpec" not in assessment["$defs"]  # Unreachable shapes cost no tokens.
    context["coordination"].update(kind="planning", phase="planning")
    planning = bound(context)["$defs"]
    assert "visual" not in planning["ProductCriterion"]["properties"]["verification"]["enum"]
    assert planning["AcceptanceChecks"]["properties"]["visual_criteria"]["maxItems"] == 0
    context["brief"]["purpose"] = "research"
    assert "ProductSpec" not in bound(context)["$defs"]
    context["coordination"]["remaining_depth"] = 0
    output = bound(context)["$defs"]["CollaborationOutput"]["properties"]
    assert output["tasks"]["maxItems"] == 0
    # A role that may not plan research is not offered a research plan.
    context["coordination"]["kind"] = "marketing"
    output = bound(context, "marketing")["$defs"]["CollaborationOutput"]["properties"]
    assert output["research_plan"] == {"type": "null"}


def test_every_repairable_error_has_a_concrete_hint():
    from app.response_repair import HINTS, instruction

    for code, hint in HINTS.items():
        assert len(hint) > 30 and code not in hint, code
        assert "widen scope" in instruction(code)


def test_research_plan_is_narrowed_but_never_widened():
    unknown = EvidenceResearchPlan.model_validate(plan(questions=[question(hypothesis_key="x")]))
    assert unknown.questions[0].hypothesis_key is None
    assert EvidenceResearchPlan.model_validate(plan(direction="stop")).questions == []
    with pytest.raises(ValueError, match="unique hypotheses"):
        EvidenceResearchPlan.model_validate(
            plan(questions=[question(hypothesis_key="x", category=None)])
        )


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


def start(factory, settings, *, cost="0.25", recorded=None, earlier=0):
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
        rows = recorded["sources"] if recorded else [{}, {}]
        for index, row in enumerate(rows):
            s.add(
                SourceObservation(
                    id=uuid.UUID(row["id"]) if row else uuid.uuid4(),
                    fingerprint=f"{index:064x}",
                    niche=recorded["niche"] if recorded else NICHE,
                    url=row.get("url", f"https://example.org/{index}"),
                    title=row.get("title", "Synthetic cable clip report"),
                    excerpt=row.get("excerpt", "Synthetic fixture: the clip broke"),
                    evidence_type="public_discussion",
                    reliability="unverified",
                    provenance={"owner_import": True},
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Offline Luna path",
                objective="Verify the paid path without any network",
                niches=[recorded["niche"] if recorded else NICHE],
                provider="openai",
                max_cost_usd=Decimal(cost),
                max_steps=16,
                autonomous=True,
                start_paused=True,
                # The real campaign has no owner recipe: the team proposes the product itself.
                generation=None if recorded else {"formats": ["html"]},
            ),
            "offline-luna",
        )
        wid = workflow.id
    advance_workflows(factory, settings)
    if earlier:
        capture_terminal_campaigns(factory)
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
            claim.snapshot, claim.payload["text"], "offline"
        )
    finish_job(factory, claim, prepare_product(outcome, claim.snapshot, claim.payload["text"]))
    return claim


def answer(claim, research=None):
    result = execute(claim.snapshot, claim.payload["text"])["result"]
    allowed = CONTRACTS[claim.snapshot["role"]].model_fields
    result = {key: value for key, value in result.items() if key in allowed}
    if claim.snapshot["role"] in {"manager", "independent_reviewer"}:
        result.update(recommendation="proceed", blockers=[])
    if research and claim.snapshot["team_phase"] == "planning":
        result["collaboration"]["research_plan"] = research
    return json.dumps(result), "completed"


def test_all_nine_roles_fit_current_limits_on_luna(factory, settings):
    settings, requests, roles = live(settings), [], set()
    wid = start(factory, settings)
    for _ in range(40):
        claim = step(factory, settings, answer, requests)
        if claim:
            roles.add(claim.snapshot["role"])
        with factory() as s:
            w = s.get(Workflow, wid)
            assert w.status in {"running", "completed"}, (
                w.error_code,
                w.brief.get("execution_blocker"),
                [(j.agent_id, j.error_code) for j in s.scalars(select(Job))],
            )
            if w.status == "completed":
                break
    assert w.status == "completed" and len(roles) == 9
    for request in requests:
        assert request["model"] == "gpt-6-luna"
        assert request["text"]["format"]["type"] == "json_schema"
        assert request["text"]["format"]["strict"] is True
    with factory() as s:
        assert s.scalar(select(func.sum(CostEntry.amount))) <= Decimal("0.25")
        assert not s.scalar(select(Approval).where(Approval.status == "pending"))


@pytest.mark.parametrize("fault", ["cut", "contract", "graph"])
def test_bad_or_cut_response_is_repaired_once_then_stops(factory, settings, fault):
    settings, requests = live(settings), []
    wid = start(factory, settings)

    def broken(claim):
        text, _ = answer(claim)
        if fault == "cut":
            return text[:200], "incomplete"
        value = json.loads(text)
        if fault == "contract":
            value["collaboration"]["complete"] = True
        else:
            value["collaboration"]["tasks"][0]["depends_on"] = ["missing"]
        return json.dumps(value), "completed"

    for _ in range(6):
        step(factory, settings, broken, requests)
    assert len(requests) == 2
    feedback = json.loads(requests[1]["input"][0]["content"][0]["text"])["coordination"][
        "recovery_feedback"
    ]
    if fault == "cut":
        assert feedback["error_code"] == "openai_incomplete"
        assert "shorter complete answer" in feedback["instruction"]
    elif fault == "contract":
        errors = feedback["provider_diagnostics"]["validation_errors"]
        assert errors[0]["rule"] == "Completion cannot add new tasks"
    else:
        assert feedback["error_code"] == "task_dependency_not_found"
        assert "coordination.task_keys" in feedback["instruction"]
    refresh_costs(factory)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "failed"
        # The shown cost includes the last call before the failure.
        assert workflow.spent_usd == s.scalar(select(func.sum(CostEntry.amount)))
        # Both paid attempts count towards the campaign limit and nothing stays reserved.
        spent = s.scalar(select(func.sum(CostEntry.amount)))
        campaign = s.scalar(select(BudgetAccount).where(BudgetAccount.key.like("campaign:%")))
        assert campaign.spent_usd == spent > 0 and campaign.held_usd == 0
        assert campaign.limit_usd == Decimal("0.25")
        assert s.scalar(select(func.count()).select_from(CostEntry)) == 2
        assert not s.scalar(select(BudgetReservation).where(BudgetReservation.status == "held"))


def test_repaired_graph_continues(factory, settings):
    settings, requests = live(settings), []
    wid = start(factory, settings)

    def respond(claim):
        text, status = answer(claim, plan(questions=[question(adapter="hn", category="document")]))
        if len(requests) == 1:
            value = json.loads(text)
            value["collaboration"]["tasks"][0]["depends_on"] = ["missing"]
            text = json.dumps(value)
        return text, status

    step(factory, settings, respond, requests)
    step(factory, settings, respond, requests)
    with factory.begin() as s:
        w = s.get(Workflow, wid)
        task = s.scalar(select(TeamTask).where(TeamTask.phase == "planning"))
        assert w.status == "running" and task.specification["recovery_attempts"] == 1


def test_repair_that_does_not_fit_the_budget_is_never_sent(factory, settings):
    settings, requests = live(settings), []
    # Enough for the first reservation; its real cost leaves too little for a second one.
    wid = start(factory, settings, cost="0.009")
    for _ in range(4):
        step(
            factory,
            settings,
            lambda claim: ("{", "incomplete"),
            requests,
            usage=(20000, 4096),
        )
    assert len(requests) == 1
    with factory() as s:
        w = s.get(Workflow, wid)
        assert w.status == "failed" and w.error_code == "no_affordable_route"
        assert s.scalar(select(func.count()).select_from(Job)) == 1


def test_invalid_follow_up_of_an_initial_assessment_is_repaired_on_frozen_evidence(
    factory, settings
):
    settings, requests, seen = live(settings), [], []

    def respond(claim):
        text, status = answer(claim)
        if claim.snapshot["role"] == "independent_reviewer" and not seen:
            seen.append(claim.payload["text"])
            value = json.loads(text)
            value["collaboration"] = {
                "tasks": [
                    {
                        "key": "early",
                        "agent_id": "product-creator",
                        "kind": "creation",
                        "goal": "Create before the decision",
                    }
                ]
            }
            text = json.dumps(value)
        elif claim.snapshot["role"] == "independent_reviewer":
            seen.append(claim.payload["text"])
        return text, status

    wid = start(factory, settings)
    for _ in range(12):
        step(factory, settings, respond, requests)
        if len(seen) == 2:
            break
    first, second = (json.loads(item) for item in seen)
    assert second["coordination"].pop("recovery_feedback")["error_code"] == (
        "initial_reanalysis_only"
    )
    assert second["sources"] == first["sources"]
    with factory() as s:
        assert s.get(Workflow, wid).status == "running"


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
PRODUCT = {
    "selection": "auto",
    "requirements": {"category": "utility_3d", "deliverables": ["stl"]},
    "template": "declarative-product-v1",
    "design_brief": BRIEF,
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
}


def task(key, agent, kind, goal, depends_on=(), **values):
    return {
        "key": key,
        "agent_id": agent,
        "kind": kind,
        "goal": goal,
        "depends_on": list(depends_on),
        **values,
    }


class Luna:
    """Recorded real planning answers, then contract-complete answers in the same style."""

    def __init__(self, first, *, proceed=True):
        self.first, self.proceed, self.supervisions = first, proceed, 0

    def __call__(self, claim):
        context = json.loads(claim.payload["text"])
        phase, role = claim.snapshot["team_phase"], claim.snapshot["role"]
        if phase == "planning":
            return json.dumps(self.first), "completed"
        value = json.loads(answer(claim)[0])
        value["collaboration"] = {"tasks": [], "messages": [], "complete": False}
        if role in {"manager", "independent_reviewer"} and not self.proceed:
            value.update(recommendation="research_more", blockers=["No verified demand"])
        if role == "market_research":
            # Cite what the host has just offered, as the real answers did.
            offered = context["market_intelligence"]["opportunities"][-1]
            value["collaboration"]["research_plan"] = plan(
                hypotheses=[
                    {
                        "key": "fit",
                        "candidate_id": offered["id"],
                        "statement": "Makers need a quick clearance check",
                        "category": "utility_3d",
                        "customer_segment": "Makers of mating parts",
                        "evidence_ids": [context["sources"][0]["id"]],
                        "falsification_criterion": "Free slicer tests already solve it",
                    }
                ],
                questions=[question(hypothesis_key="fit", query="clearance gauge price")],
            )
        if phase == "supervision":
            self.supervisions += 1
            if self.supervisions == 1:
                value["collaboration"]["tasks"] = [
                    task(
                        "gauge",
                        "product-creator",
                        "creation",
                        "Prepare one small gauge",
                        generation=PRODUCT,
                    ),
                    task("check", "quality", "quality", "Check the stored gauge", ["gauge"]),
                    task(
                        "listing",
                        "marketing",
                        "marketing",
                        "Draft an unpublished listing",
                        ["gauge", "check"],
                    ),
                    task(
                        "outcomes",
                        "performance",
                        "performance",
                        "Summarize observed results only",
                        ["listing"],
                    ),
                    task("lessons", "learning", "learning", "Propose lessons", ["outcomes"]),
                    task(
                        "lesson-review",
                        "independent-reviewer",
                        "reconciliation",
                        "Challenge the proposed lessons",
                        ["lessons"],
                    ),
                ]
            else:
                value["collaboration"]["complete"] = True
        if role == "product_creator":
            value["generation"] = {"design": DESIGN}
        if role == "learning":
            targets = context["learning_analysis"]["improvement_targets"]
            assert context["learning_analysis"]["campaign_reviews"]
            cited = sorted(lesson_sources(context["learning_analysis"]))[0]
            value["lessons"] = [
                {
                    "conclusion": "Rejected plans cost a call without new evidence",
                    "recommendation": "Check supplied identifiers before planning",
                    "source_job_ids": [cited],
                    "scope": "process",
                    "target_agents": ["manager"],
                    "change": {
                        "scope": "process",
                        "target": "manager",
                        "baseline_version": targets["process"],
                        "settings": [{"key": "handoff_contract", "value": "List supplied ids"}],
                        "metrics": [
                            {
                                "name": "cost_usd",
                                "direction": "decrease",
                                "target": 1,
                                "minimum_samples": 5,
                                "measurement": "Known cost per accepted plan",
                            }
                        ],
                        "evaluation_plan": ["Compare paired planning tasks"],
                        "rollback_plan": "Restore the previous handoff contract version",
                    },
                }
            ]
        contract = response_contract(role, claim.payload["text"])
        return contract.model_validate(value).model_dump_json(), "completed"


@pytest.fixture
def free_sources(monkeypatch):
    """Collection is real host code; only the public network read is replaced."""
    from app import research_engine

    found = []

    def collect(session, adapter, query):
        row = SourceObservation(
            fingerprint=uuid.uuid4().hex * 2,
            niche=query,
            url=f"https://example.org/found/{len(found)}",
            title="Clearance gauge for printed parts",
            excerpt="A free clearance gauge exists; the fit still fails on my printer",
            evidence_type="public_discussion",
            reliability="unverified",
            provenance={"adapter": adapter},
            expires_at=datetime.now(UTC) + timedelta(days=1),
        )
        session.add(row)
        session.flush()
        found.append((adapter, query))
        return {"status": "ok", "sources": [row], "network_request": True}

    monkeypatch.setattr(research_engine, "collect_sources", collect)
    return found


def run(factory, settings, wid, luna, *, ticks=120):
    requests, stages = [], []
    for _ in range(ticks):
        claim = step(factory, settings, luna, requests, usage=(9600, 1800), strict=True)
        if claim:
            stages.append((claim.snapshot["role"], claim.snapshot["team_phase"]))
        with factory() as s:
            if s.get(Workflow, wid).status != "running":
                break
    refresh_costs(factory)
    return requests, stages


def report(session, workflow):
    return (
        workflow.error_code,
        workflow.brief.get("execution_blocker"),
        [(j.agent_id, j.status, j.error_code) for j in session.scalars(select(Job))],
    )


@pytest.mark.parametrize("index", [0, 1])
def test_recorded_luna_answers_lead_to_a_complete_campaign(factory, settings, free_sources, index):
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
        past.status, past.error_code = "failed", "research_candidate_not_found"
    wid = start(factory, settings, recorded=RECORDED, earlier=1)
    with factory() as s:
        root = s.scalar(select(ResearchPortfolio))
        assert root.state["candidates"] == []
    luna = Luna(RECORDED["answers"][index])
    requests, stages = run(factory, settings, wid, luna)
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "completed", report(s, workflow)
        # The first recorded plan asked for no financial analysis; every other role worked.
        assert set(CONTRACTS) - {role for role, _ in stages} <= (
            {"financial_analyst"} if index == 0 else set()
        )
        assert free_sources, "the accepted plan must reach free collection"
        # One idea stays one candidate, although the answers renamed it twice.
        root = s.scalar(select(ResearchPortfolio))
        ideas = [c for c in root.state["candidates"] if c.get("previous_statements")]
        assert [c["id"] for c in ideas] == ["613fc0c5ea7e81516dacfad2"]
        artifact = s.scalar(select(Artifact))
        assert artifact.qa["passed"] and "stl" in str(artifact.manifest["generation"])
        spent = s.scalar(select(func.sum(CostEntry.amount)))
        assert workflow.spent_usd == spent <= Decimal("0.25")
        assert len(requests) == s.scalar(select(func.count()).select_from(CostEntry)) <= 16
        assert not any(j.error_code for j in s.scalars(select(Job)))


def test_recorded_answers_can_also_end_honestly_without_a_product(factory, settings, free_sources):
    settings = live(settings)
    wid = start(factory, settings, recorded=RECORDED)
    run(factory, settings, wid, Luna(RECORDED["answers"][1], proceed=False))
    with factory() as s:
        workflow = s.get(Workflow, wid)
        assert workflow.status == "stopped", report(s, workflow)
        assert s.scalar(select(func.count()).select_from(Artifact)) == 0
        assert not any(j.error_code for j in s.scalars(select(Job)))


def test_an_unknown_candidate_is_still_rejected_with_a_concrete_hint(factory, settings):
    settings, requests = live(settings), []
    wid = start(factory, settings, recorded=RECORDED)
    broken = json.loads(json.dumps(RECORDED["answers"][0]))
    hypothesis = broken["collaboration"]["research_plan"]["hypotheses"][0]
    hypothesis["candidate_id"] = "0" * 24
    for _ in range(4):
        step(factory, settings, lambda claim: (json.dumps(broken), "completed"), requests)
    assert len(requests) == 2
    assert violations(requests[0])(broken)  # A strict provider could not return it at all.
    text = json.loads(requests[1]["input"][0]["content"][0]["text"])
    assert (
        "market_intelligence.opportunities"
        in (text["coordination"]["recovery_feedback"]["instruction"])
    )
    with factory() as s:
        assert s.get(Workflow, wid).error_code == "research_candidate_not_found"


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
