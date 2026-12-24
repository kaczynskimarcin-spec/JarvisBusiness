"""Versioned discovery metadata; existing agent policies remain the authority."""

import hashlib
import json
from pathlib import Path

from app.errors import DomainError

CONFIG = Path(__file__).resolve().parents[1] / "config"
CORE_TOOLS = {
    "financial_analyst": "finance.calculate",
    "product_creator": "product.build",
    "quality": "quality.validate",
    "performance": "performance.calculate",
    "learning": "learning.propose",
}
AUTOMATIC_PHASES = {"host_context", "after_model", "finalize"}
HOST_TOOLS = {
    "finance.calculate",
    "research.sources",
    "product.build",
    "quality.validate",
    "performance.calculate",
    "memory.read",
    "learning.propose",
}


def load_config(name):
    # Names are supplied by host code, never by model or request input.
    return json.loads((CONFIG / name).read_text(encoding="utf-8"))


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def task_capabilities():
    tasks = {kind: set(roles) for kind, roles in load_config("capabilities.json")["tasks"].items()}
    tasks["communication"] = set().union(*tasks.values())
    return tasks


def tool_names():
    return {
        name
        for name, spec in load_config("capabilities.json")["tools"].items()
        if spec["execution"] != "planned"
    }


def describe_agent(agent):
    catalog = load_config("capabilities.json")
    tools = []
    for name in sorted(agent.allowed_tools):
        spec = catalog["tools"].get(name)
        if not spec:
            continue
        role_allowed = "*" in spec["roles"] or agent.role in spec["roles"]
        tools.append(
            {
                "name": name,
                **spec,
                "selectable": agent.enabled
                and role_allowed
                and name in HOST_TOOLS
                and "tools:invoke" in agent.permissions
                and spec["execution"] in AUTOMATIC_PHASES,
                "availability": "runtime_dependencies_not_probed"
                if name == "product.build"
                else "host_adapter_registered"
                if name in HOST_TOOLS
                else spec.get("status", "explicit_input"),
            }
        )
    return {
        "id": agent.id,
        "role": agent.role,
        "competencies": catalog["roles"].get(agent.role, []),
        "task_kinds": [kind for kind, roles in task_capabilities().items() if agent.role in roles],
        "tools": tools,
        "registry_version": catalog["version"],
        "production_policy": catalog.get("production")
        if agent.role in {"product_creator", "quality"}
        else None,
    }


def select_tools(agent, choices=None, *, task_kind=None):
    available = {item["name"]: item for item in describe_agent(agent)["tools"]}
    chosen = set(choices or ())
    if task_kind == "communication" and chosen - {"memory.read"}:
        raise DomainError("communication_tools_are_read_only", 403)
    core = CORE_TOOLS.get(agent.role)
    if core and task_kind != "communication":
        chosen.add(core)
    if choices is None and available.get("memory.read", {}).get("selectable"):
        chosen.add("memory.read")
    if (
        task_kind != "communication"
        and agent.role == "market_research"
        and available.get("research.sources", {}).get("selectable")
    ):
        chosen.add("research.sources")
    if any(not available.get(name, {}).get("selectable") for name in chosen):
        raise DomainError("tool_unavailable_or_forbidden", 403)
    return sorted(chosen)


def validate_competencies(agent, required):
    known = load_config("capabilities.json")["roles"].get(agent.role, [])
    if set(required) - set(known):
        raise DomainError("agent_competency_mismatch", 403)


def execution_profile(agent, choices=None, *, task_kind=None):
    catalog = load_config("capabilities.json")
    return {
        "registry_version": catalog["version"],
        "registry_hash": fingerprint(catalog),
        "selected_tools": select_tools(agent, choices, task_kind=task_kind),
        "task_kind": task_kind,
        "competencies": catalog["roles"].get(agent.role, []),
    }
