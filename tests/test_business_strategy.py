import json

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import func, select

from app.agent_schemas import AgentJobCreate, Decision, PromptCreate
from app.approvals import decide
from app.bootstrap import seed
from app.execution import enqueue_agent
from app.main import create_app
from app.mock_agents import execute
from app.models import Agent, BudgetAccount, Job, ModelRoute, PromptVersion, Workflow
from app.product_engine import prepare_product
from app.prompt_bundle import ROOT, bundled_prompt
from app.queue import claim_job, finish_job
from app.workflow_schemas import WorkflowCreate
from app.workflows import advance_workflows, create_workflow
from scripts.sync_agent_prompts import sync


def test_accepted_strategy_is_bound_to_all_roles_without_granting_3d_tools():
    team = json.loads((ROOT / "config/team.json").read_text(encoding="utf-8"))
    strategy = json.loads((ROOT / "config/business_strategy.json").read_text(encoding="utf-8"))
    assert strategy["funnel"]["discovery_niches"] == 100
    assert strategy["funnel"]["deep_analysis_niches"] == 10
    assert strategy["funnel"]["polished_products"] == 3
    for spec in team:
        content = bundled_prompt(spec)
        PromptCreate(content=content, change_note="strategy validation")
        assert "global; customer-facing language: en" in content
        assert "100 candidate niches -> 10 deep analyses -> 3 polished products" in content
        assert spec["strategy_focus"] in content
        assert not {"Blender", "OpenSCAD", "CadQuery"} & set(spec["tools"])


@pytest.mark.integration
def test_strategy_sync_is_versioned_idempotent_and_preserves_runtime_policy(
    factory, pg_engine, settings, monkeypatch
):
    owner_settings = settings.model_copy(
        update={"owner_token": SecretStr("strategy-owner-" + "x" * 32)}
    )
    with factory.begin() as s:
        with monkeypatch.context() as patch:
            patch.setattr("app.bootstrap.bundled_prompt", lambda spec: "Installed v1")
            seed(s)
        old_ids = {agent.id: agent.active_prompt_id for agent in s.scalars(select(Agent))}
        queued, _ = enqueue_agent(
            s, AgentJobCreate(agent_id="manager", text="{}"), "previous-job", settings
        )
        queued_id = queued.id
        before_policy = {
            agent.id: (agent.policy_revision, agent.allowed_tools, agent.task_limit_usd)
            for agent in s.scalars(select(Agent))
        }
    with TestClient(create_app(owner_settings, pg_engine)) as client:

        def request(method, path, body=None):
            response = client.request(
                method,
                "/v1/" + path,
                json=body,
                headers={
                    "Authorization": "Bearer " + settings.api_token.get_secret_value(),
                    "X-Owner-Token": owner_settings.owner_token.get_secret_value(),
                },
            )
            assert response.status_code < 300, response.text
            return response.json()

        prepared = sync(request)
        assert len(prepared) == 9 and all(not row["active"] for row in prepared)
        sync(request)
        with factory() as s:
            assert s.scalar(select(func.count()).select_from(PromptVersion)) == 18
            assert {
                agent.id: agent.active_prompt_id for agent in s.scalars(select(Agent))
            } == old_ids
        assert all(row["active"] for row in sync(request, activate=True, reason="Owner strategy"))
        assert all(row["active"] for row in sync(request, activate=True, reason="Repeat approval"))
    with factory() as s:
        assert s.scalar(select(func.count()).select_from(PromptVersion)) == 18
        assert s.scalar(select(func.count()).select_from(Job)) == 1
        assert s.get(Job, queued_id).execution_snapshot["prompt_id"] == str(old_ids["manager"])
        assert all(account.limit_usd == 0 for account in s.scalars(select(BudgetAccount)))
        assert all(
            not route.enabled
            for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "openai"))
        )
        assert {
            agent.id: (agent.policy_revision, agent.allowed_tools, agent.task_limit_usd)
            for agent in s.scalars(select(Agent))
        } == before_policy
        for agent in s.scalars(select(Agent)):
            assert agent.active_prompt_id != old_ids[agent.id]
            assert s.get(PromptVersion, old_ids[agent.id]).content == "Installed v1"


@pytest.mark.integration
def test_strategy_prompts_fit_existing_routes_after_repeated_workflows(factory, settings):
    with factory.begin() as s:
        seed(s)
        for route in s.scalars(select(ModelRoute).where(ModelRoute.provider == "mock")):
            route.max_input_tokens = 65536
    for iteration in range(3):
        with factory.begin() as s:
            workflow = create_workflow(
                s,
                WorkflowCreate(
                    title="Acceptance: original workbook",
                    niches=["photography workflows", "freelancer worksheets"],
                    orchestration="legacy",
                ),
                f"strategy-history-{iteration}",
            )
            workflow_id = workflow.id
        for _ in range(25):
            advance_workflows(factory, settings)
            while claim := claim_job(factory, "strategy-history-worker", settings=settings):
                assert finish_job(
                    factory,
                    claim,
                    prepare_product(
                        execute(claim.snapshot, claim.payload["text"]),
                        claim.snapshot,
                        claim.payload["text"],
                    ),
                )
            with factory.begin() as s:
                workflow = s.get(Workflow, workflow_id)
                assert workflow.status != "failed", workflow.error_code
                if workflow.status == "waiting_approval":
                    decide(
                        s,
                        workflow.gate_approval_id,
                        Decision(decision="approve", reason="Offline mock regression only"),
                    )
                if workflow.status == "completed":
                    break
        assert workflow.status == "completed"
