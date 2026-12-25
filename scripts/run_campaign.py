"""Launch only after a separate one-time owner acceptance of the prepared 10 PLN plan."""

import argparse
import json
import os
import subprocess
from decimal import Decimal

from app.campaign import ROOT, digest
from app.local_client import LocalAPI


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--approved-limit-pln", type=Decimal, required=True)
    parser.add_argument("--approved-plan-sha256", required=True)
    parser.add_argument("--approval-ref", required=True)
    parser.add_argument("--plan-dir", default="artifacts/api-pilot-v1")
    args = parser.parse_args()
    report_dir = (ROOT / args.plan_dir).resolve()
    relative = report_dir.relative_to(ROOT).as_posix()
    plan = json.loads((report_dir / "plan.json").read_text())
    if args.approved_limit_pln != 10 or args.approved_plan_sha256 != digest(plan):
        raise SystemExit("Exactly 10 PLN and the owner-approved plan hash are required")
    values = LocalAPI().values
    if not values.get("JARVIS_OPENAI_API_KEY"):
        raise SystemExit("Local API key missing; use scripts/set-openai-key.ps1")
    env = dict(os.environ)
    env.update(
        JARVIS_OPENAI_API_KEY=values["JARVIS_OPENAI_API_KEY"],
        JARVIS_CAMPAIGN_USD_CAP=plan["quote"]["runtime_cap_usd"],
        JARVIS_USD_PLN_RATE=plan["quote"]["fx_rate"],
        JARVIS_FX_VALID_UNTIL=plan["quote"]["quote_expires_at"],
        JARVIS_CAMPAIGN_REPORT_DIR=relative,
    )
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            "compose.yaml",
            "-f",
            "compose.campaign.yaml",
            "--profile",
            "live-campaign",
            "run",
            "--rm",
            "--no-deps",
            "live-campaign",
            "python",
            "-m",
            "app.campaign_runner",
            "--approved-limit-pln",
            "10",
            "--approved-plan-sha256",
            args.approved_plan_sha256,
            "--approval-ref",
            args.approval_ref,
        ],
        cwd=ROOT,
        env=env,
    )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
