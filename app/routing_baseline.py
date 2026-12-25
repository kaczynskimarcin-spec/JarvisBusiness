"""Owner-approved preferences; never enables a route, provider, tool or budget."""


def profile_order(policy, role, complexity, phase, patch):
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
    elif patch.get("preferred_model_profile") in rule["allowed"]:
        primary = patch["preferred_model_profile"]
    eligible = [
        name
        for name in (["decision"] if critical else rule["allowed"])
        if policy["model_profiles"][name]["max_complexity"] >= complexity
    ]
    ordered = [name for name in [primary, *eligible] if name in eligible]
    return list(dict.fromkeys(ordered)), primary
