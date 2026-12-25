"""Explicit owner synchronization of routing limits and prompt bundles; no model execution."""

import argparse
import json

from app.capabilities import load_config
from app.local_client import LocalAPI
from scripts.sync_agent_prompts import sync


def synchronize(api, reason):
    state = api.request("GET", "system")
    if state["paid_calls_enabled"] or state["mode"] == "LIVE":
        raise ValueError("Synchronize only with paid execution disabled")
    policy = load_config("routing_policy.json")
    catalog = load_config("models.json")
    specs = {row["id"]: row for row in load_config("team.json")}
    for agent in api.request("GET", "agents"):
        if agent["id"] not in specs:
            continue
        output = policy["admission_limits"]["role_output_tokens"][agent["role"]]
        if agent["max_output_tokens"] != output:
            api.request(
                "PUT",
                "agents/" + agent["id"] + "/policy",
                {
                    "expected_revision": agent["policy_revision"],
                    **{
                        key: agent[key]
                        for key in (
                            "permissions",
                            "allowed_tools",
                            "allowed_providers",
                            "task_limit_usd",
                            "enabled",
                        )
                    },
                    "max_output_tokens": output,
                },
            )
    roles = {value["role"]: value for value in specs.values()}
    for route in api.request("GET", "routes"):
        if route["provider"] != "openai" or route["role"] not in roles:
            continue
        spec = roles[route["role"]]
        if ".candidate." in route["id"]:
            profile = route["id"].rsplit(".", 1)[-1]
        else:
            profile = (
                "economy"
                if spec["role"] == "market_research" and route["complexity"] == 1
                else spec["model"]
            )
        model = catalog["models"][profile]
        api.request(
            "PUT",
            "routes/" + route["id"],
            {
                "id": route["id"],
                "role": route["role"],
                "provider": "openai",
                "model": model["id"],
                "complexity": route["complexity"],
                "input_per_million": model["input"],
                "cached_input_per_million": model["cached"],
                "output_per_million": model["output"],
                "max_input_tokens": policy["admission_limits"]["paid_input_tokens"],
                "max_output_tokens": policy["admission_limits"]["role_output_tokens"][
                    route["role"]
                ],
                "priority": route["priority"],
                "enabled": False,
                "price_valid_until": catalog["price_valid_until"],
            },
        )
    return sync(api.request, activate=True, reason=reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-reason", required=True)
    args = parser.parse_args()
    if not args.owner_reason.strip():
        raise ValueError("Explicit owner synchronization authorization required")
    print(json.dumps({"synced": synchronize(LocalAPI(), args.owner_reason)}))


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        raise SystemExit(1) from None
