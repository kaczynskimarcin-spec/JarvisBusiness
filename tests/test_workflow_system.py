"""All-nine-role graph and commerce feedback, entirely isolated and explicitly simulated."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select

from app.agent_schemas import Decision
from app.approvals import decide
from app.bootstrap import seed
from app.commerce_contracts import CommerceCoordination, OfferCreate, PricingInput
from app.commerce_coordination import advance_commerce, start_coordination
from app.commerce_engine import create_offer
from app.commerce_feedback import advance_feedback, start
from app.errors import DomainError
from app.execution import dispatch
from app.mock_agents import execute
from app.models import (
    SHARED_MEMORY_KINDS,
    Approval,
    Artifact,
    CostEntry,
    Job,
    SharedExperience,
    SourceObservation,
    TeamTask,
    Workflow,
)
from app.product_engine import prepare_product
from app.quality_gate import quality_passed
from app.queue import claim_job, finish_job
from app.team_memory import remember
from app.workflow_schemas import WorkflowCreate
from app.workflows import advance_workflows, create_workflow


def test_adaptive_objective_allows_learning_preface_without_a_fixed_niche_or_product(factory):
    from app.collaboration import add_tasks, build_context
    from app.role_inputs import ManagerInput

    with factory.begin() as s:
        seed(s)
        w = create_workflow(
            s,
            WorkflowCreate(
                title="Autonomous objective fixture",
                objective="Find unmet digital product needs",
                start_paused=True,
                max_steps=20,
            ),
            "adaptive-objective-fixture",
        )
        w.brief = {**w.brief, "max_products": 1}
        s.flush()
        learning = add_tasks(
            s,
            w,
            [
                {
                    "key": "past-learning",
                    "agent_id": "learning",
                    "kind": "learning",
                    "goal": "Analyze the previous campaign before planning",
                }
            ],
            phase="initial_learning",
        )[0]
        review = add_tasks(
            s,
            w,
            [
                {
                    "key": "past-review",
                    "agent_id": "independent-reviewer",
                    "kind": "reconciliation",
                    "goal": "Independently review campaign lessons",
                    "depends_on": [learning.key],
                }
            ],
            phase="learning_review",
        )[0]
        plan = add_tasks(
            s,
            w,
            [
                {
                    "key": "plan",
                    "agent_id": "manager",
                    "kind": "planning",
                    "goal": "Choose hypotheses and delegate from actual evidence",
                    "depends_on": [learning.key, review.key],
                }
            ],
            phase="planning",
        )[0]
        context = build_context(s, w, plan)
        context["learning"] = {"lessons": [], "limitations": ["Synthetic previous result"]}
        ManagerInput.model_validate(context)
        assert w.status == "paused" and w.brief["niches"] == []
        assert w.brief["generation"] is None and not w.brief.get("stage_policy")
        add_tasks(
            s,
            w,
            [
                {
                    "key": "product-one",
                    "agent_id": "product-creator",
                    "kind": "creation",
                    "goal": "Create a selected evidence based product",
                }
            ],
        )
        with pytest.raises(DomainError, match="campaign_product_limit"):
            add_tasks(
                s,
                w,
                [
                    {
                        "key": "product-two",
                        "agent_id": "product-creator",
                        "kind": "creation",
                        "goal": "Create another unapproved product",
                    }
                ],
            )
        assert add_tasks(
            s,
            w,
            [
                {
                    "key": "product-fix",
                    "agent_id": "product-creator",
                    "kind": "creation",
                    "goal": "Correct the existing product only",
                }
            ],
            phase="revision",
        )


@pytest.mark.parametrize(
    "model,tokens,valid",
    [
        ("gpt-6-luna", 1000, True),
        ("other-model", 1000, False),
        ("gpt-6-luna", 65537, False),
    ],
)
def test_experiment_route_is_pinned_before_dispatch(monkeypatch, model, tokens, valid):
    from types import SimpleNamespace

    from app import campaign_policy

    root = SimpleNamespace(
        state={
            "execution": {
                "provider": "openai",
                "max_cost_usd": "0.43",
                "max_job_cost_usd": "0.0215",
                "max_jobs": 20,
            },
            "experiment_plan": {
                "model": "gpt-6-luna",
                "max_input_tokens": 65536,
                "max_output_tokens": 16384,
            },
        }
    )
    job = SimpleNamespace(
        execution_snapshot={
            "campaign": {"id": "fixture"},
            "route": {
                "provider": "openai",
                "model": model,
                "input_upper_bound": tokens,
                "max_output_tokens": 4096,
            },
        }
    )
    monkeypatch.setattr(campaign_policy, "portfolio", lambda *args: root)
    monkeypatch.setattr(campaign_policy, "check_scope", lambda *args: None)
    if valid:
        campaign_policy.validate_job(None, job)
    else:
        with pytest.raises(DomainError, match="campaign_quoted_route_required"):
            campaign_policy.validate_job(None, job)


@pytest.mark.parametrize("recommendation", ["research_more", "reject"])
@pytest.mark.parametrize("autonomous", [False, True])
def test_p0_agreement_is_not_a_conflict_to_win(factory, settings, recommendation, autonomous):
    from app.collaboration import add_tasks, handle_conflict
    from app.workflow_controls import resume_guard

    with factory.begin() as s:
        seed(s)
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="P0 decision semantics",
                niches=["isolated hypothesis"],
                orchestration="adaptive" if autonomous else "legacy",
                autonomous=autonomous,
            ),
            "p0-agreement",
        )
        workflow.status = "running"
        s.flush()
        assert workflow.brief["orchestration"] == "adaptive"
        pair = add_tasks(
            s,
            workflow,
            [
                {
                    "key": key,
                    "agent_id": agent,
                    "kind": "assessment",
                    "goal": "Independently assess the same evidence",
                }
                for key, agent in (("manager", "manager"), ("reviewer", "independent-reviewer"))
            ],
        )
        for task in pair:
            job = Job(
                idempotency_key="p0:" + task.key,
                request_hash="0" * 64,
                kind="agent.execute",
                agent_id=task.agent_id,
                payload={"text": "{}"},
                execution_snapshot={},
                timeout_seconds=1,
                status="succeeded",
                result={"recommendation": recommendation, "blockers": ["No demand evidence"]},
            )
            s.add(job)
            s.flush()
            task.job_id, task.status, task.accepted = job.id, "succeeded", False
        handle_conflict(s, workflow, pair)
        assert workflow.status == (
            "paused" if recommendation == "research_more" and not autonomous else "stopped"
        )
        assert s.scalar(select(func.count()).select_from(Approval)) == 0
        assert len(s.scalars(select(TeamTask)).all()) == 2
        if recommendation == "research_more":
            with pytest.raises(DomainError, match="new_evidence_required"):
                resume_guard(s, workflow)
            s.add(
                SourceObservation(
                    fingerprint="a" * 64,
                    niche="isolated hypothesis",
                    url="https://example.org/new-independent-evidence",
                    title="New bounded evidence",
                    excerpt="Isolated synthetic fixture",
                    evidence_type="public_discussion",
                    reliability="unverified",
                    provenance={},
                    expires_at=datetime.now(UTC) + timedelta(days=1),
                )
            )
            s.flush()
            resume_guard(s, workflow)
            workflow.status = "running"
            handle_conflict(s, workflow, pair)
            assert len(s.scalars(select(TeamTask)).all()) == 3


def test_p0_router_exposes_reason_without_payload(factory, settings):
    from app.agent_schemas import AgentJobCreate
    from app.execution import enqueue_agent

    with factory.begin() as s:
        seed(s)
        with pytest.raises(DomainError, match="no_affordable_route") as failure:
            enqueue_agent(
                s,
                AgentJobCreate(
                    agent_id="manager",
                    text='{"brief":{"goal":"' + "x" * 20000 + '"}}',
                    max_input_tokens=4096,
                ),
                "p0-routing-diagnostic",
                settings,
            )
        assert failure.value.routing_diagnostics["rejections"]["input_limit"] > 0
        assert "xxx" not in str(failure.value.routing_diagnostics)


def test_disabled_api_admission_can_prepare_without_dispatching_or_approving(factory):
    from app.collaboration import escalate
    from app.workflow_controls import controller_ready

    with factory.begin() as s:
        seed(s)
        w = create_workflow(
            s,
            WorkflowCreate(title="Admission recovery", objective="Research useful digital needs"),
            "disabled-api-admission",
        )
        escalate(s, w, "paid_execution_disabled")
        assert w.status == "failed" and w.gate_approval_id is None
        assert controller_ready(s, w)
        assert s.scalar(select(func.count()).select_from(Job)) == 0
        assert s.scalar(select(func.count()).select_from(Approval)) == 0
        w.status = "paused"
        assert not controller_ready(s, w)
        w.status, w.error_code = "stopped", "team_rejected"
        assert not controller_ready(s, w)


def test_campaign_scope_authorizes_jobs_without_per_job_approval_and_detects_tampering(
    factory, settings
):
    import json
    from decimal import Decimal

    from app.campaign_policy import CampaignExecution
    from app.collaboration import admit, create_internal
    from app.execution import validate_execution
    from app.models import Agent, BudgetAccount, ModelRoute
    from app.workflow_controls import resume_guard

    assert CampaignExecution().model_dump(mode="json") == {
        "provider": "mock",
        "max_cost_usd": "0",
        "max_job_cost_usd": "0",
        "max_jobs": 240,
        "manual_spend_rates_usd": {"USD": "1"},
    }
    # The runtime cap also bounds admission: a zero cap correctly refuses any paid route.
    prepared = settings.model_copy(update={"mode": "APPROVAL_REQUIRED", "api_budget": Decimal(1)})
    with factory.begin() as s:
        seed(s)
        for agent in s.scalars(select(Agent)):
            agent.task_limit_usd = Decimal(1)
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "openai")):
            route.enabled = route.id.endswith(".test.openai.3")
        for account in s.scalars(select(BudgetAccount)):
            account.limit_usd = Decimal(1)
        w = create_workflow(
            s,
            WorkflowCreate(
                title="Scoped autonomous fixture",
                objective="Research useful digital product needs",
                autonomous=True,
                provider="openai",
                max_cost_usd="0.43",
                max_steps=20,
            ),
            "autonomous-paid-fixture",
        )
        with pytest.raises(DomainError, match="campaign_owner_approval_required"):
            resume_guard(s, w)
        grant = s.scalar(select(Approval).where(Approval.kind == "campaign_execution"))
        assert grant.payload["autonomy"]["max_recovery_attempts_per_task"] == 1
        decide(s, grant.id, Decision(decision="approve", reason="Isolated authorization test only"))
        w.status = "running"
        task = create_internal(
            s, w, "manager", "planning", "Plan authorized research", phase="planning"
        )
        admit(s, w, task, prepared)
        job = s.get(Job, task.job_id)
        assert job.status == "queued" and job.approval_id is None
        assert job.execution_snapshot["campaign_autonomy"]
        validate_execution(s, job, prepared)
        assert s.scalar(select(func.count()).select_from(Approval)) == 1
        original = job.payload
        job.payload = {"text": json.dumps({"brief": {"objective": "Changed after admission"}})}
        with pytest.raises(DomainError, match="campaign_job_integrity_changed"):
            validate_execution(s, job, prepared)
        job.payload = original
        grant.status = "rejected"
        with pytest.raises(DomainError, match="campaign_owner_approval_required"):
            validate_execution(s, job, prepared)


def test_autonomy_requires_new_scope_without_extending_old_grant_or_budget(factory):
    from copy import deepcopy

    from app.campaign_policy import check_scope, portfolio, request_activation
    from app.research_contracts import PortfolioCreate
    from app.research_engine import create_portfolio
    from app.workflows import prepare_autonomy

    with factory.begin() as s:
        seed(s)
        root = create_portfolio(
            s,
            PortfolioCreate(
                title="Existing bounded campaign",
                objective="Research useful digital product needs",
                execution={
                    "provider": "openai",
                    "max_cost_usd": "0.43",
                    "max_job_cost_usd": "0.0215",
                    "max_jobs": 20,
                },
            ),
            "existing-campaign",
        )
        old_grant = request_activation(s, root)
        decide(s, old_grant.id, Decision(decision="approve", reason="Old narrower test grant"))
        original_payload, original_deadline = deepcopy(old_grant.payload), root.deadline
        w = create_workflow(
            s,
            WorkflowCreate(
                title="Existing bounded workflow",
                objective="Research useful digital product needs",
                provider="openai",
                max_cost_usd="0.43",
                max_steps=20,
                start_paused=True,
            ),
            "existing-workflow",
        )
        w.brief = {**w.brief, "research_portfolio_id": str(root.id)}
        root.state = {**root.state, "analysis_workflows": [{"workflow_id": str(w.id)}]}
        prepare_autonomy(s, w)
        assert w.status == "paused"
        assert old_grant.status == "approved" and old_grant.payload == original_payload
        assert root.deadline == original_deadline
        with pytest.raises(DomainError, match="campaign_owner_approval_required"):
            check_scope(s, portfolio(s, root.id))
        fresh = request_activation(s, root)
        assert fresh.id != old_grant.id and fresh.status == "pending"
        assert fresh.payload["execution"]["max_cost_usd"] == "0.43"
        assert fresh.payload["execution"]["max_jobs"] == 20
        assert s.scalar(select(func.count()).select_from(Job)) == 0


@pytest.mark.parametrize("uncertain", [False, True])
def test_autonomous_recovery_is_bounded_and_never_retries_uncertain_cost(
    factory, settings, uncertain
):
    from app.collaboration import admit, create_internal

    with factory.begin() as s:
        seed(s)
        w = create_workflow(
            s,
            WorkflowCreate(
                title="Bounded recovery fixture",
                objective="Analyze needs with controlled recovery",
                autonomous=True,
            ),
            "autonomous-recovery-fixture",
        )
        w.status = "running"
        task = create_internal(
            s, w, "manager", "planning", "Plan a bounded experiment", phase="planning"
        )
        admit(s, w, task, settings)
        wid, tid = w.id, task.id
    first = claim_job(factory, "recovery-fixture", settings=settings)
    assert first
    finish_job(
        factory, first, {"status": "failed", "error_code": "invalid_structured_output", "usage": {}}
    )
    if uncertain:
        with factory.begin() as s:
            s.scalar(select(CostEntry).where(CostEntry.run_id == first.run_id)).amount = None
    else:
        from app.workflow_controls import state

        with factory.begin() as s:
            w = s.get(Workflow, wid)
            w.status = "paused"
            controls = state(s, w, settings)
            assert "resume" in {a["action"] for a in controls["actions"]}
            assert "retry" not in {a["action"] for a in controls["actions"]}
            assert controls["blockers"] == []
            w.status = "running"
    advance_workflows(factory, settings)
    with factory() as s:
        w, task = s.get(Workflow, wid), s.get(TeamTask, tid)
        assert s.scalar(select(func.count()).select_from(Approval)) == 0
        if uncertain:
            assert w.status == "failed" and task.job_id == first.job_id
            assert s.scalar(select(func.count()).select_from(Job)) == 1
            return
        assert w.status == "running" and task.job_id != first.job_id
        assert task.specification["recovery_attempts"] == 1
        assert s.get(Job, task.job_id).status == "queued"
    second = claim_job(factory, "recovery-fixture", settings=settings)
    assert second
    finish_job(
        factory,
        second,
        {"status": "failed", "error_code": "invalid_structured_output", "usage": {}},
    )
    advance_workflows(factory, settings)
    with factory() as s:
        assert s.get(Workflow, wid).status == "failed"
        assert s.scalar(select(func.count()).select_from(Job)) == 2
        assert s.scalar(select(func.count()).select_from(Approval)) == 0
        from app.workflow_controls import retry_guard

        with pytest.raises(DomainError, match="workflow_recovery_limit"):
            retry_guard(s, s.get(Workflow, wid), s.get(Job, second.job_id), automatic=True)


def test_shared_memory_kinds_match_database_and_unknown_kind_does_not_poison_transaction(factory):
    with factory.begin() as s:
        with pytest.raises(DomainError, match="unsupported_memory_kind"):
            remember(
                s, "unknown-kind", "unknown", {"summary": "Synthetic fixture"}, simulation=True
            )
        for kind in SHARED_MEMORY_KINDS:
            remember(
                s, "kind:" + kind, kind, {"summary": "Synthetic schema fixture"}, simulation=True
            )
        assert s.scalar(select(func.count()).select_from(SharedExperience)) == len(
            SHARED_MEMORY_KINDS
        )


@pytest.mark.parametrize("severity", ["critical", "major", "minor"])
def test_quality_gate_requires_file_evidence_and_respects_blocking_issues(severity):
    result = {"verdict": "pass", "issues": [{"severity": severity}]}
    assert not quality_passed(result)
    result["file_checks"] = {"passed": True}
    assert quality_passed(result) is (severity == "minor")


@pytest.mark.parametrize("autonomous", [False, True])
def test_adaptive_nine_roles_then_commerce_performance_learning_review(
    factory, settings, autonomous
):
    with factory.begin() as s:
        seed(s)
        # Exercise the actual default Mock input limit, including Learning context fitting.
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Local simulated system verification",
                autonomous=autonomous,
                niches=["local fixture"],
                max_steps=20,
                generation={"formats": ["html"]},
            ),
            "system-e2e",
        )
        workflow.status = "running"
        wid = workflow.id
    observed = set()
    for _ in range(40):
        advance_workflows(factory, settings)
        with factory.begin() as s:
            w = s.get(Workflow, wid)
            assert w.status not in {"failed", "stopped", "paused"}, (
                w.error_code,
                w.brief.get("execution_blocker"),
                [(task.agent_id, task.status) for task in s.scalars(select(TeamTask))],
            )
            if w.status == "waiting_approval":
                assert not autonomous, "Autonomous Mock must not request intermediate approvals"
                gate = s.get(Approval, w.gate_approval_id)
                assert gate.kind == "workflow_product", (gate.kind, w.error_code)
                decide(
                    s,
                    gate.id,
                    Decision(decision="approve", reason="Isolated synthetic technical test only"),
                )
            if w.status == "completed":
                break
        claim = claim_job(factory, "system-offline", settings=settings)
        if not claim:
            continue
        observed.add(claim.snapshot["role"])
        dispatch(factory, claim, settings)
        outcome = execute(claim.snapshot, claim.payload["text"])
        if claim.snapshot["role"] in {"manager", "independent_reviewer"}:
            # Fixture decision only; no evidence of real demand or business viability.
            outcome["result"].update(recommendation="proceed", blockers=[])
        if claim.snapshot.get("team_phase") == "planning":
            outcome["result"]["collaboration"]["tasks"].append(
                {
                    "key": "learning-review",
                    "agent_id": "independent-reviewer",
                    "kind": "reconciliation",
                    "goal": "Challenge synthetic lessons independently",
                    "depends_on": ["lessons"],
                }
            )
        assert finish_job(
            factory, claim, prepare_product(outcome, claim.snapshot, claim.payload["text"])
        )
    with factory.begin() as s:
        w = s.get(Workflow, wid)
        assert w.status == "completed", w.error_code
        assert len(observed) == 9
        pair = s.scalars(
            select(TeamTask).where(
                TeamTask.workflow_id == wid, TeamTask.phase == "initial_assessment"
            )
        ).all()
        assert len(pair) == 2
        assert s.get(Job, pair[0].job_id).payload == s.get(Job, pair[1].job_id).payload
        artifact = s.scalar(select(Artifact).where(Artifact.workflow_id == wid))
        assert artifact.qa["passed"] and artifact.manifest["simulation"]
        offer = create_offer(
            s,
            OfferCreate(
                artifact_id=artifact.id,
                category="document",
                title="Local simulated document",
                customer="Local test fixture",
                use_case="Validate technical integration only",
                license_text="Local synthetic fixture; no publication authorized",
                rights_note="Original synthetic test content, no external assets",
                ai_disclosure="Mock fixture",
                pricing=PricingInput(candidate_prices=[9]),
            ),
            "system-offer",
        )
        offer_id = offer.id
        start_coordination(s, offer, CommerceCoordination(), settings)
    for _ in range(8):
        advance_commerce(factory, settings)
        claim = claim_job(factory, "commerce-offline", settings=settings)
        if claim:
            dispatch(factory, claim, settings)
            assert finish_job(factory, claim, execute(claim.snapshot, claim.payload["text"]))
    with factory.begin() as s:
        from app.models import CommerceOffer

        offer = s.get(CommerceOffer, offer_id)
        assert offer.coordination["phase"] == "rejected"  # Missing evidence remains a blocker.
        jobs = {k: s.get(Job, uuid.UUID(v)) for k, v in offer.coordination["jobs"].items()}
        assert jobs["manager"].payload == jobs["reviewer"].payload
        now = datetime.now(UTC)
        s.add(
            SourceObservation(
                id=uuid.uuid4(),
                fingerprint="f" * 64,
                niche="local fixture",
                url="https://example.org/synthetic-fixture",
                title="Synthetic sales fixture, never a business observation",
                excerpt="Isolated test data only",
                evidence_type="owner_sales",
                reliability="unverified",
                provenance={
                    "simulation": True,
                    "commerce_outcome": {
                        "schema": "v1",
                        "offer_id": str(offer_id),
                        "currency": "USD",
                        "period_start": (now - timedelta(days=2)).isoformat(),
                        "period_end": (now - timedelta(days=1)).isoformat(),
                        "sales": 1,
                        "views": 10,
                        "revenue": "9",
                        "refunds": "0",
                        "fees": "1",
                        "other_cost": "0",
                    },
                },
                expires_at=now + timedelta(days=1),
            )
        )
        s.flush()
        feedback = start(s, offer, CommerceCoordination(), settings)
        feedback_id = uuid.UUID(feedback["feedback_id"])
        assert start(s, offer, CommerceCoordination(), settings)["feedback_id"] == str(feedback_id)
    for _ in range(6):
        advance_feedback(factory, settings)
        claim = claim_job(factory, "feedback-offline", settings=settings)
        if claim:
            dispatch(factory, claim, settings)
            assert finish_job(factory, claim, execute(claim.snapshot, claim.payload["text"]))
    with factory() as s:
        row = s.get(SharedExperience, feedback_id)
        assert row.simulation and row.content["phase"] == "reviewed", row.content.get("reason")
        assert set(row.content["jobs"]) == {"performance", "learning", "independent-reviewer"}
        assert row.content["owner_action_required"] and not row.content["causal_uplift"]
        assert s.scalar(select(func.sum(CostEntry.amount))) == 0
