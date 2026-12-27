"""Owner-approved preferences; never enables a route, provider, tool or budget."""


def routing_policy():
    """Apply the owner's temporary test assignment without altering the v1 baseline."""
    from app.capabilities import load_config
    from app.errors import DomainError

    policy = load_config("routing_policy.json")
    mode = policy.get("active_profile", "balanced")
    if mode == "balanced":
        return policy
    if mode != "test" or policy["test_profile"].get("allow_escalation") is not False:
        raise DomainError("invalid_routing_profile", 403)
    alias = policy["test_profile"]["model_profile"]
    if alias not in load_config("models.json")["models"]:
        raise DomainError("unknown_test_model", 403)
    # This is explicit integration-test admission, not a claim of equivalent quality.
    # Agent/tool competencies and all execution permissions are still checked separately.
    policy["model_profiles"][alias] = {
        **policy["model_profiles"][alias],
        "max_complexity": 3,
        "quality_prior": "0.50",
        "competencies": sorted(
            {
                item
                for profile in policy["model_profiles"].values()
                for item in profile["competencies"]
            }
        ),
    }
    policy["baseline"]["reasoning_effort"][alias] = "none"
    # Designing a solid needs some thought even from the smallest model; the cost cap is unchanged.
    policy["role_reasoning_effort"] = policy["test_profile"].get("role_reasoning_effort", {})
    return policy


def enforce_routing_model(route):
    """Also block older or manually admitted expensive snapshots at dispatch."""
    from app.capabilities import load_config
    from app.errors import DomainError

    policy = routing_policy()
    if policy.get("active_profile") == "test" and route["provider"] != "mock":
        alias = policy["test_profile"]["model_profile"]
        expected = load_config("models.json")["models"][alias]["id"]
        if route["provider"] != "openai" or route["model"] != expected:
            raise DomainError("test_routing_model_forbidden", 403)


def profile_order(policy, role, complexity, phase):
    if policy.get("active_profile") == "test":
        alias = policy["test_profile"]["model_profile"]
        return [alias], alias  # Learning and critical-phase rules cannot escalate TEST.
    rule = policy.get("baseline", {}).get("roles", {}).get(role)
    if not rule:
        return [], None
    primary = rule.get("phases", {}).get(phase, rule["default"])
    if complexity == 1:
        primary = rule.get("simple", primary)
    else:
        primary = rule.get("complex", primary)
    critical = phase in rule.get("critical_phases", []) or (
        role == "manager" and (complexity == 3 or phase not in rule.get("phases", {}))
    )
    if critical:
        primary = "decision"
    eligible = [
        name
        for name in (["decision"] if critical else rule["allowed"])
        if policy["model_profiles"][name]["max_complexity"] >= complexity
    ]
    ordered = [name for name in [primary, *eligible] if name in eligible]
    return list(dict.fromkeys(ordered)), primary
