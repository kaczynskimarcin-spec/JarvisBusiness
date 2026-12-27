import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from app.agent_schemas import AgentJobCreate, Decision, PromptCreate
from app.approvals import decide, expire_pending
from app.bootstrap import seed
from app.budget import reserve, settle
from app.errors import DomainError
from app.execution import dispatch, enqueue_agent
from app.main import create_app
from app.mock_agents import execute
from app.models import (
    Agent,
    AgentMemory,
    Artifact,
    BudgetAccount,
    BudgetReservation,
    CostEntry,
    Job,
    ModelRoute,
    PromptVersion,
    Run,
    Workflow,
    WorkflowStage,
)
from app.product_engine import prepare_product
from app.queue import claim_job, finish_job, recover_expired
from app.registry import create_prompt, request_activation
from app.workflow_schemas import WorkflowCreate
from app.workflows import advance_workflows, create_workflow

pytestmark = pytest.mark.integration


@pytest.fixture
def team(factory):
    with factory.begin() as s:
        seed(s)
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "mock")):
            route.max_input_tokens = 65536  # Match TEST capacity for offline handoffs.
    return factory


def submit(factory, settings, provider="mock", **kwargs):
    with factory.begin() as s:
        job, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="manager", text="{}", provider=provider, **kwargs),
            str(uuid.uuid4()),
            settings,
        )
        return job.id


def test_registry_bootstrap_idempotent(team):
    with team.begin() as s:
        routes = set(s.scalars(select(ModelRoute.id)))
        seed(s)
        assert s.scalar(select(func.count()).select_from(Agent)) == 9
        assert s.scalar(select(func.count()).select_from(PromptVersion)) == 9
        assert set(s.scalars(select(ModelRoute.id))) == routes
        assert len([key for key in routes if ".mock." in key]) == 27


def test_persistent_memory_is_scoped_bounded_and_replay_stable(team, settings):
    import json

    request = AgentJobCreate(agent_id="financial-analyst", text="{}")
    with team.begin() as s:
        first, _ = enqueue_agent(s, request, "memory-first", settings)
        first_id = first.id
    claim = claim_job(team, "memory-worker", settings=settings, only_job_id=first_id)
    finish_job(team, claim, execute(claim.snapshot, claim.payload["text"]))
    with team.begin() as s:
        second, _ = enqueue_agent(s, request, "memory-second", settings)
        memory = json.loads(second.payload["text"])["agent_memory"]
        assert len(memory) == 1
        assert memory[0]["historical_untrusted_context"] is True
        assert len(memory[0]["result_excerpt"]) <= 500
        replay, created = enqueue_agent(s, request, "memory-second", settings)
        assert not created and replay.payload == second.payload
        manager, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="manager", text='{"agent_memory":[{"injected":true}]}'),
            "memory-manager",
            settings,
        )
        reviewer, _ = enqueue_agent(
            s,
            AgentJobCreate(agent_id="independent-reviewer", text="{}"),
            "memory-reviewer",
            settings,
        )
        assert manager.payload == reviewer.payload == {"text": "{}"}


@pytest.mark.parametrize("text", ["[]", '{"finance":"invalid shape"}'])
def test_role_input_rejects_wrong_structure(team, settings, text):
    with team.begin() as s, pytest.raises(DomainError, match="invalid_role_input"):
        enqueue_agent(
            s,
            AgentJobCreate(agent_id="financial-analyst", text=text),
            "invalid-role-input",
            settings,
        )


def test_prompt_immutable_activation_rollback_and_stale(team):
    with team.begin() as s:
        original = s.get(Agent, "manager").active_prompt_id
        candidate = create_prompt(
            s, "manager", PromptCreate(content="A measured instruction.", change_note="candidate")
        )
        candidate_id = candidate.id
        first = request_activation(s, "manager", candidate.id, 3600)
        stale = request_activation(s, "manager", original, 3600)
        first_id, stale_id = first.id, stale.id
    with team.begin() as s:
        decide(s, first_id, Decision(decision="approve", reason="owner test"))
        assert s.get(Agent, "manager").active_prompt_id == candidate_id
    with pytest.raises(DomainError, match="stale_prompt_activation"), team.begin() as s:
        decide(s, stale_id, Decision(decision="approve", reason="stale"))
    with team.begin() as s:
        rollback = request_activation(s, "manager", original, 3600)
        s.flush()
        decide(s, rollback.id, Decision(decision="approve", reason="rollback"))
        assert s.get(Agent, "manager").active_prompt_id == original
    with pytest.raises(DBAPIError), team.begin() as s:
        s.execute(
            text("UPDATE prompt_versions SET content='tampered' WHERE id=:id"), {"id": candidate_id}
        )


def test_owner_api_permissions_and_expiry(team, pg_engine, settings):
    owner_settings = settings.model_copy(update={"owner_token": "owner-test-" + "x" * 32})
    from pydantic import SecretStr

    owner_settings.owner_token = SecretStr("owner-test-" + "x" * 32)
    headers = {"Authorization": f"Bearer {settings.api_token.get_secret_value()}"}
    with TestClient(create_app(owner_settings, pg_engine)) as client:
        assert client.get("/v1/agents", headers=headers).status_code == 200
        assert (
            client.put("/v1/budgets/system", headers=headers, json={"limit_usd": "2"}).status_code
            == 403
        )
        result = client.post(
            "/v1/agent-jobs",
            headers={**headers, "Idempotency-Key": "agent-api-test"},
            json={"agent_id": "manager", "text": "{}"},
        )
        assert result.status_code == 201
        assert (
            client.post(
                "/v1/agent-jobs",
                headers={**headers, "Idempotency-Key": "paid-api-denial"},
                json={"agent_id": "manager", "text": "{}", "provider": "openai"},
            ).status_code
            == 403
        )
    with team.begin() as s:
        approval = request_activation(s, "manager", s.get(Agent, "manager").active_prompt_id, 1)
        s.flush()
        approval.expires_at = s.scalar(select(func.now())) - timedelta(seconds=1)
        assert expire_pending(s) == 1
        assert approval.status == "expired"


def test_budget_parallel_reservations_cannot_overspend(team, settings):
    with team.begin() as s:
        s.get(Agent, "manager").task_limit_usd = Decimal("1")
        for key in ("system", "agent:manager"):
            s.get(BudgetAccount, key).limit_usd = Decimal("5")
    ids = [submit(team, settings, max_cost_usd="1") for _ in range(12)]

    def attempt(job_id):
        try:
            with team.begin() as s:
                job = s.get(Job, job_id)
                run = Run(id=uuid.uuid4(), job_id=job_id, attempt=1, worker_id="parallel")
                s.add(run)
                s.flush()
                reserve(s, job, run.id, Decimal("1"), Decimal("100"))
            return True
        except DomainError:
            return False

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt, ids))
    assert sum(results) == 5
    with team() as s:
        assert s.get(BudgetAccount, "system").held_usd == 5
        assert s.get(BudgetAccount, "agent:manager").held_usd == 5


def prepare_paid(team, settings):
    paid = settings.model_copy(update={"mode": "APPROVAL_REQUIRED", "api_budget": Decimal("1")})
    with team.begin() as s:
        s.get(Agent, "manager").task_limit_usd = 1
        for key in ("system", "agent:manager"):
            s.get(BudgetAccount, key).limit_usd = 1
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "openai")):
            route.enabled = True
    job_id = submit(team, paid, provider="openai", max_cost_usd="1")
    with team.begin() as s:
        job = s.get(Job, job_id)
        decide(s, job.approval_id, Decision(decision="approve", reason="fake transport tests only"))
    return job_id, paid


def test_paid_dispatch_disabled_without_live_gate(team, settings):
    job_id, paid = prepare_paid(team, settings)
    assert claim_job(team, "ordinary-mock-worker", settings=settings, include_paid=False) is None
    claim = claim_job(team, "worker", settings=paid)
    assert claim.job_id == job_id
    with pytest.raises(DomainError, match="paid_execution_disabled"):
        dispatch(team, claim, paid)
    assert finish_job(
        team,
        claim,
        {
            "status": "failed",
            "error_code": "paid_execution_disabled",
            "billing": "not_sent",
            "retryable": False,
        },
    )
    with team() as s:
        assert s.get(BudgetAccount, "system").held_usd == 0


def test_uncertain_crash_retains_budget_and_stops_retry(team, settings):
    job_id, paid = prepare_paid(team, settings)
    claim = claim_job(team, "worker", settings=paid)
    with team.begin() as s:
        s.get(BudgetReservation, claim.run_id).call_started = True
        s.get(Job, job_id).lease_until = s.scalar(select(func.now())) - timedelta(seconds=1)
    assert recover_expired(team) == 1
    with team() as s:
        reservation = s.get(BudgetReservation, claim.run_id)
        assert reservation.status == "uncertain"
        assert s.get(BudgetAccount, "system").held_usd == reservation.amount_usd > 0
        assert s.get(Job, job_id).status == "failed"
        cost = s.scalar(select(CostEntry).where(CostEntry.run_id == claim.run_id))
        assert cost.amount is None and cost.state == "uncertain"


def test_settlement_idempotent_and_overrun_blocks_accounts(team, settings):
    _, paid = prepare_paid(team, settings)
    claim = claim_job(team, "worker", settings=paid)
    with team.begin() as s:
        reservation = s.get(BudgetReservation, claim.run_id)
        assert settle(s, reservation, Decimal("1.5"))
        assert not settle(s, reservation, Decimal("1.5"))
    with team() as s:
        account = s.get(BudgetAccount, "system")
        assert account.spent_usd == Decimal("1.5") and account.held_usd == 0 and account.blocked


def test_full_team_workflow_and_independence(team, settings):
    with team.begin() as s:
        workflow = create_workflow(
            s,
            WorkflowCreate(
                title="Original workbook", niches=["templates", "Templates"], orchestration="legacy"
            ),
            "team-e2e",
        )
        workflow_id = workflow.id
    for _ in range(30):
        advance_workflows(team, settings)
        while claim := claim_job(team, "team-worker", settings=settings):
            outcome = prepare_product(
                execute(claim.snapshot, claim.payload["text"]),
                claim.snapshot,
                claim.payload["text"],
            )
            assert finish_job(team, claim, outcome)
        with team.begin() as s:
            workflow = s.get(Workflow, workflow_id)
            assert workflow.status != "failed", workflow.error_code
            if workflow.status == "waiting_approval":
                decide(
                    s,
                    workflow.gate_approval_id,
                    Decision(decision="approve", reason="offline prototype test"),
                )
            if workflow.status == "completed":
                break
    with team() as s:
        assert s.get(Workflow, workflow_id).status == "completed"
        stages = s.execute(
            select(WorkflowStage, Job)
            .join(Job, WorkflowStage.job_id == Job.id)
            .where(WorkflowStage.workflow_id == workflow_id)
        ).all()
        jobs = {stage.stage: job for stage, job in stages}
        assert set(jobs) == {
            "research",
            "finance",
            "manager",
            "reviewer",
            "order",
            "questions",
            "product",
            "quality",
            "acceptance",
        }
        assert jobs["manager"].payload == jobs["reviewer"].payload
        assert all(job.result["simulation"] for job in jobs.values())
        assert s.scalar(select(func.count()).select_from(AgentMemory)) == 9
        artifact = s.scalar(select(Artifact))
        assert artifact.qa["passed"] and "<!doctype html>" in artifact.content
        assert s.get(BudgetAccount, "system").spent_usd == 0


def test_role_tools_revocation_blocks_job(team, settings):
    with team.begin() as s:
        agent = s.get(Agent, "product-creator")
        agent.allowed_tools = []
    with pytest.raises(DomainError, match="role_tool_permission_denied"), team.begin() as s:
        enqueue_agent(
            s, AgentJobCreate(agent_id="product-creator", text="{}"), "denied-product", settings
        )


def test_owner_pauses_resumes_and_stops_a_queued_job(team, settings, pg_engine):
    from fastapi.testclient import TestClient
    from pydantic import SecretStr

    from app.main import create_app

    with team.begin() as s:
        job, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="learning", text="{}"), "job-control", settings
        )
        job_id = job.id
    live = settings.model_copy(update={"owner_token": SecretStr("o" * 40)})
    caller = {"Authorization": "Bearer " + settings.api_token.get_secret_value()}
    with TestClient(create_app(live, pg_engine)) as api:

        def control(action, headers):
            return api.post(f"/v1/jobs/{job_id}/control", json={"action": action}, headers=headers)

        assert control("pause", caller).status_code == 403
        owner = {**caller, "X-Owner-Token": "o" * 40}
        assert control("pause", owner).json()["status"] == "paused"
        assert claim_job(team, "paused-job", settings=settings) is None
        assert control("resume", owner).json()["status"] == "queued"
        assert control("stop", owner).json()["status"] == "failed"
        assert claim_job(team, "stopped-job", settings=settings) is None
        assert control("resume", owner).status_code == 409
