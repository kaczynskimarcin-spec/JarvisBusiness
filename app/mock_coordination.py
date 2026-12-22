"""Offline coordination fixture; never evidence of autonomous real business execution."""


def proposal(context):
    coordination = context.get("coordination", {})
    phase = coordination.get("phase")
    if phase == "supervision":
        return {"tasks": [], "messages": [], "complete": True}
    if phase != "planning":
        return None
    agents = {item["role"]: item["id"] for item in coordination.get("available_agents", [])}
    purpose = context.get("brief", {}).get("purpose", "experiment")

    def task(key, role, kind, goal, depends_on=()):
        return {
            "key": key,
            "agent_id": agents[role],
            "kind": kind,
            "goal": goal,
            "depends_on": list(depends_on),
            "complexity": 1,
            "acceptance_criteria": ["Keep Mock results explicit; cite only supplied evidence"],
        }

    if purpose == "strategy":
        tasks = [
            task(
                "observations",
                "performance",
                "performance",
                "Summarize supplied observed business metrics",
            ),
            task(
                "lessons",
                "learning",
                "learning",
                "Propose improvements grounded in supplied history",
                ["observations"],
            ),
            task(
                "challenge",
                "independent_reviewer",
                "reconciliation",
                "Independently challenge the proposed improvements",
                ["lessons"],
            ),
        ]
    else:
        tasks = [
            task(
                "evidence",
                "market_research",
                "research",
                "Analyze supplied niche evidence and identify missing observations",
            ),
            task(
                "economics",
                "financial_analyst",
                "finance",
                "Assess deterministic economics and missing costs",
                ["evidence"],
            ),
            task(
                "assessment",
                "manager",
                "assessment",
                "Independently assess the shared business evidence",
                ["evidence", "economics"],
            ),
        ]
        if purpose == "experiment":
            tasks.extend(
                [
                    task(
                        "prototype",
                        "product_creator",
                        "creation",
                        "Prepare an original bounded digital product",
                        ["assessment"],
                    ),
                    task(
                        "inspection",
                        "quality",
                        "quality",
                        "Validate the stored product and report actionable defects",
                        ["prototype"],
                    ),
                    task(
                        "listing",
                        "marketing",
                        "marketing",
                        "Prepare unpublished marketing drafts with verified claims",
                        ["prototype", "inspection"],
                    ),
                    task(
                        "outcomes",
                        "performance",
                        "performance",
                        "Analyze supplied actual performance without inventing sales",
                        ["listing"],
                    ),
                    task(
                        "lessons",
                        "learning",
                        "learning",
                        "Derive improvement proposals from campaign outcomes",
                        ["outcomes"],
                    ),
                ]
            )
    return {"tasks": tasks, "messages": [], "complete": False}
