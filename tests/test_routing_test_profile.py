"""Offline regression cases for the temporary, non-escalating integration profile."""

import copy

import pytest

from app.capabilities import load_config
from app.errors import DomainError
from app.routing_baseline import (
    enforce_routing_model,
    profile_order,
    reasoning_effort,
    routing_policy,
)

OWN = {
    "product_creator": "decision",
    "manager": "visual",
    "market_research": "visual",
    "quality": "visual",
}


def test_the_test_profile_allows_only_the_shared_and_the_roles_own_model():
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
                ) == (
                    ([OWN[role["role"]], "economy"], OWN[role["role"]])
                    if role["role"] in OWN
                    else (["economy"], "economy")
                )


def test_only_the_creator_thinks_first_in_the_test_profile():
    policy = routing_policy()
    assert policy["role_reasoning_effort"] == {"product_creator": "high"}
    assert policy["baseline"]["reasoning_effort"]["economy"] == "none"
    # The shared model keeps its own setting when it takes over.
    assert reasoning_effort(policy, "product_creator", "decision") == "medium"
    assert reasoning_effort(policy, "product_creator", "economy") == "high"
    assert reasoning_effort(policy, "quality", "visual") == "none"
    assert reasoning_effort(policy, "manager", "economy") == "none"
    assert reasoning_effort(policy, "manager", None) is None  # A Mock route has no profile.


def test_dispatch_blocks_expensive_snapshots_but_preserves_mock():
    enforce_routing_model({"provider": "mock", "model": "mock-v1"}, "manager")
    enforce_routing_model({"provider": "openai", "model": "gpt-6-luna"}, "manager")
    enforce_routing_model({"provider": "openai", "model": "gpt-6.3-astra"}, "product_creator")
    for role, model in [("product_creator", "gpt-6.2-sol"), ("manager", "gpt-6.3-astra")]:
        with pytest.raises(DomainError, match="test_routing_model_forbidden"):
            enforce_routing_model({"provider": "openai", "model": model}, role)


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
