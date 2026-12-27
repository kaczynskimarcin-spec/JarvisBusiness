"""Offline regression cases for the temporary, non-escalating integration profile."""

import copy

import pytest

from app.capabilities import load_config
from app.errors import DomainError
from app.routing_baseline import enforce_routing_model, profile_order, routing_policy


def test_test_profile_forces_one_model_for_every_role_and_phase():
    policy = routing_policy()
    assert policy["active_profile"] == "test"
    for role in load_config("team.json"):
        for phase in ("standalone", "planning", "initial_assessment", "reconciliation"):
            for complexity in (1, 2, 3):
                assert profile_order(
                    policy,
                    role["role"],
                    complexity,
                    phase,
                ) == (["economy"], "economy")


def test_only_the_creator_thinks_first_in_the_test_profile():
    policy = routing_policy()
    assert policy["role_reasoning_effort"] == {"product_creator": "high"}
    assert policy["baseline"]["reasoning_effort"]["economy"] == "none"


def test_dispatch_blocks_expensive_snapshots_but_preserves_mock():
    enforce_routing_model({"provider": "mock", "model": "mock-v1"})
    enforce_routing_model({"provider": "openai", "model": "gpt-6-luna"})
    with pytest.raises(DomainError, match="test_routing_model_forbidden"):
        enforce_routing_model({"provider": "openai", "model": "gpt-6.3-astra"})


def test_test_assignment_does_not_mutate_balanced_baseline():
    original = load_config("routing_policy.json")
    baseline = copy.deepcopy(original["baseline"])
    routing_policy()
    assert load_config("routing_policy.json")["baseline"] == baseline
    original["active_profile"] = "balanced"
    assert profile_order(original, "independent_reviewer", 3, "standalone") == (
        ["decision"],
        "decision",
    )
