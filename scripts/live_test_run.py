"""Explicit one-time launch wrapper. Requires a separate approval; never called by tests."""

import argparse
import json
import os
import subprocess
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--approved-limit-pln", type=Decimal, required=True)
    parser.add_argument("--approval-ref", required=True)
    args = parser.parse_args()
    if args.approved_limit_pln != 10:
        raise SystemExit("This prepared probe accepts exactly a 10 PLN approval")
    values = dict(
        line.split("=", 1)
        for line in (ROOT / ".env").read_text().splitlines()
        if "=" in line and not line.startswith("#")
    )
    if not values.get("JARVIS_OPENAI_API_KEY"):
        raise SystemExit(
            "Set JARVIS_OPENAI_API_KEY in the ignored local .env; never paste it into chat"
        )
    catalog = json.loads((ROOT / "config/models.json").read_text())
    env = dict(os.environ)
    env["JARVIS_USD_PLN_RATE"] = catalog["fx"]["usd_pln"]
    env["JARVIS_FX_VALID_UNTIL"] = catalog["price_valid_until"]
    env["JARVIS_LIVE_TEST_USD_CAP"] = str(
        (Decimal(10) / (Decimal(env["JARVIS_USD_PLN_RATE"]) * Decimal("1.10"))).quantize(
            Decimal("0.00000001"), rounding=ROUND_DOWN
        )
    )
    result = subprocess.run(
        [
            "docker",
            "compose",
            "-f",
            "compose.yaml",
            "-f",
            "compose.live.yaml",
            "--profile",
            "live-test",
            "run",
            "--rm",
            "--no-deps",
            "live-test",
            "python",
            "-m",
            "app.live_probe",
            "--approved-limit-pln",
            "10",
            "--approval-ref",
            args.approval_ref,
        ],
        cwd=ROOT,
        env=env,
    )
    raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
