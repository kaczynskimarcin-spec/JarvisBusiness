"""Version bundled instructions via the existing API; never runs agents or grants tools."""

import argparse
import hashlib
import json
import urllib.request

from app.prompt_bundle import ROOT, bundled_prompt


def sync(request, *, activate=False, reason="", agent_ids=None):
    if activate and not reason.strip():
        raise ValueError("An explicit owner activation reason is required")
    agents = {row["id"]: row for row in request("GET", "agents")}
    report = []
    team = json.loads((ROOT / "config/team.json").read_text(encoding="utf-8"))
    for spec in team:
        if agent_ids and spec["id"] not in agent_ids:
            continue
        agent = agents[spec["id"]]
        content = bundled_prompt(spec)
        digest = hashlib.sha256(content.encode()).hexdigest()
        versions = request("GET", f"agents/{agent['id']}/prompts")
        target = next((p for p in versions if p["content_hash"] == digest), None)
        if target is None:
            target = request(
                "POST",
                f"agents/{agent['id']}/prompts",
                {
                    "content": content,
                    "change_note": (
                        "Versioned role bundle: accepted strategy and implemented tool contracts"
                    ),
                },
            )
        active = str(agent["active_prompt_id"]) == str(target["id"])
        if activate and not active:
            approval = request(
                "POST",
                f"agents/{agent['id']}/prompts/{target['id']}/activation",
                {"expires_in_seconds": 3600},
            )
            request(
                "POST",
                f"approvals/{approval['id']}/decision",
                {"decision": "approve", "reason": reason},
            )
            active = True
        report.append({"agent_id": agent["id"], "version": target["version"], "active": active})
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--activate", action="store_true")
    parser.add_argument("--activation-reason", default="")
    parser.add_argument("--agents", nargs="+", default=None)
    args = parser.parse_args()
    values = dict(
        line.split("=", 1)
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.startswith("#")
    )
    headers = {
        "Authorization": "Bearer " + values["JARVIS_API_TOKEN"],
        "X-Owner-Token": values["JARVIS_OWNER_TOKEN"],
        "Content-Type": "application/json",
    }
    # Fixed local endpoint and no proxy/redirect forwarding of owner credentials.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def request(method, path, body=None):
        req = urllib.request.Request(
            "http://127.0.0.1:8100/v1/" + path,
            data=json.dumps(body).encode() if body is not None else None,
            headers=headers,
            method=method,
        )
        with opener.open(req, timeout=10) as response:
            return json.load(response)

    print(
        json.dumps(
            sync(
                request,
                activate=args.activate,
                reason=args.activation_reason,
                agent_ids=args.agents,
            )
        )
    )


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"status": "failed", "error_type": type(error).__name__}))
        raise SystemExit(1) from None
