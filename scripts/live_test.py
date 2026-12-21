"""Prepare a reviewable live-test plan. This command never dispatches or authorizes API calls."""

import json
from decimal import ROUND_DOWN, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    catalog = json.loads((ROOT / "config/models.json").read_text())
    rate = Decimal(catalog["fx"]["usd_pln"])
    cap = (Decimal("10") / (rate * Decimal("1.10"))).quantize(
        Decimal("0.00000001"), rounding=ROUND_DOWN
    )
    plan = {
        "status": "awaiting_explicit_one_time_owner_approval",
        "maximum_pln": "10.00",
        "pilot_plan_pln": "500.00",
        "conservative_usd_cap": str(cap),
        "fx_buffer": "10%",
        "fx": catalog["fx"],
        "model": catalog["models"]["economy"]["id"],
        "scope": "One extraction on public/synthetic data; 256 output tokens; no SDK retries",
        "limits": "One job, one attempt, 30 seconds; uncertain billing retains the reservation",
        "requirements": [
            "explicit owner approval of this 10 PLN plan",
            "OpenAI API key configured locally",
            "verify account model access without generation",
            "fresh pricing and FX",
            "approved job and atomic system/agent/job reservations",
            "isolated live-enabled worker",
        ],
        "requests_executed": 0,
    }
    path = ROOT / "artifacts/live-test-plan.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(plan, indent=2))
    print(json.dumps(plan, indent=2))


if __name__ == "__main__":
    main()
