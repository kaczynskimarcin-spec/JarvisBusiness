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
    own = [item["model"] for item in policy["test_profile"].get("role_models", {}).values()]
    if not {alias, *own} <= set(load_config("models.json")["models"]):
        raise DomainError("unknown_test_model", 403)
    # This is explicit integration-test admission, not a claim of equivalent quality.
    # Agent/tool competencies and all execution permissions are still checked separately.
    every = {
        item for profile in policy["model_profiles"].values() for item in profile["competencies"]
    }
    for name in {alias, *own}:
        policy["model_profiles"][name] = {
            **policy["model_profiles"][name],
            "max_complexity": 3,
            "quality_prior": "0.50",
            "competencies": sorted(every),
        }
    policy["baseline"]["reasoning_effort"][alias] = "none"
    # Designing a solid needs some thought even from the smallest model; the cost cap is unchanged.
    policy["role_reasoning_effort"] = policy["test_profile"].get("role_reasoning_effort", {})
    return policy


def reasoning_effort(policy, role, alias):
    """A role's own model brings its own setting; the shared model keeps the role's one."""
    own = policy.get("test_profile", {}).get("role_models", {}).get(role, {})
    if policy.get("active_profile") == "test" and own and own["model"] == alias:
        return own["reasoning_effort"]
    return policy.get("role_reasoning_effort", {}).get(role) or policy.get("baseline", {}).get(
        "reasoning_effort", {}
    ).get(alias)


def enforce_routing_model(route, role):
    """Also block older or manually admitted expensive snapshots at dispatch."""
    from app.capabilities import load_config
    from app.errors import DomainError

    policy = routing_policy()
    if policy.get("active_profile") == "test" and route["provider"] != "mock":
        catalog = load_config("models.json")["models"]
        expected = {catalog[alias]["id"] for alias in profile_order(policy, role, 1, None)[0]}
        if route["provider"] != "openai" or route["model"] not in expected:
            raise DomainError("test_routing_model_forbidden", 403)


def profile_order(policy, role, complexity, phase):
    if policy.get("active_profile") == "test":
        alias = policy["test_profile"]["model_profile"]
        # The owner turns a role's own model on and off with its route; without that route, or
        # when its money does not suffice, the shared model works. Nothing else can escalate TEST.
        own = policy["test_profile"].get("role_models", {}).get(role, {}).get("model")
        return ([own, alias], own) if own else ([alias], alias)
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
