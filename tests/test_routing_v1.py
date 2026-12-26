import json
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.agent_schemas import AgentJobCreate
from app.bootstrap import seed
from app.campaign import ROOT, load_campaign, quote_campaign
from app.capabilities import load_config
from app.execution import enqueue_agent
from app.models import Agent, ModelRoute
from app.routing_baseline import profile_order


@pytest.mark.parametrize("phase", ["initial_assessment", "reconciliation", "standalone"])
def test_critical_manager_cannot_be_downgraded_by_learning(phase):
    order, primary = profile_order(
        {**load_config("routing_policy.json"), "active_profile": "balanced"},
        "manager",
        2,
        phase,
        {"preferred_model_profile": "analysis"},
    )
    assert order == ["decision"]
    assert primary == "decision"


def test_routine_manager_and_complex_marketing_use_analysis():
    policy = load_config("routing_policy.json")
    policy["active_profile"] = "balanced"
    assert profile_order(policy, "manager", 2, "planning", {})[0][0] == "analysis"
    assert profile_order(policy, "marketing", 2, "work", {})[0][0] == "analysis"
    assert profile_order(policy, "independent_reviewer", 3, "work", {})[0] == ["decision"]


def test_six_call_plan_fits_buffered_ten_pln():
    campaign, candidates = load_campaign(ROOT / "config/campaigns/api-pilot-v1.json")
    quote = quote_campaign(campaign, load_config("models.json"))
    assert len(candidates) == 5
    assert quote["maximum_model_requests"] == 6
    assert Decimal(quote["buffered_upper_pln"]) <= 10
    assert campaign["targets"]["products"] == 0


def test_all_nine_roles_admit_without_dispatch_and_reserve_actual_input(factory, settings):
    prepared = settings.model_copy(update={"mode": "APPROVAL_REQUIRED"})
    with factory.begin() as session:
        seed(session)
        for route in session.scalars(select(ModelRoute).where(ModelRoute.provider == "openai")):
            route.enabled = True
        for index, agent in enumerate(session.scalars(select(Agent).order_by(Agent.id))):
            agent.task_limit_usd = Decimal(5)
            agent.max_output_tokens = 16384
            job, created = enqueue_agent(
                session,
                AgentJobCreate(
                    agent_id=agent.id,
                    provider="openai",
                    text=json.dumps({"brief": {"scope": "readiness"}}),
                    max_cost_usd=Decimal(5),
                    max_input_tokens=65536,
                    max_output_tokens=4096,
                    max_attempts=1,
                ),
                f"routing-v1-admission-{index}",
                prepared,
            )
            assert created and job.status == "waiting_approval" and job.attempts == 0
            route = job.execution_snapshot["route"]
            assert 0 < route["input_upper_bound"] < route["max_input_tokens"]
            expected = (
                Decimal(route["input_upper_bound"])
                * Decimal(route["input_per_million"])
                * Decimal("1.25")
                + Decimal(route["max_output_tokens"]) * Decimal(route["output_per_million"])
            ) / 1000000
            assert Decimal(route["reservation_usd"]) >= expected
            assert Decimal(route["reservation_usd"]) - expected < Decimal("0.00000001")
