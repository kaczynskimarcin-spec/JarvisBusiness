"""Read DEV facts and optionally exercise local production tools; never dispatch model API."""

import argparse
import hashlib
import json

from sqlalchemy import select, text

from app.capabilities import load_config
from app.config import get_settings
from app.db import build_engine, session_factory
from app.models import Agent, ModelRoute, PromptVersion
from app.product_engine import build_files, production_options
from app.product_specs import ProductSpec
from app.prompt_bundle import bundled_prompt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tools", action="store_true")
    args = parser.parse_args()
    settings = get_settings()
    if settings.paid_calls_enabled or settings.api_budget or settings.mode == "LIVE":
        raise ValueError("Readiness requires disabled paid execution and zero budget")
    engine = build_engine(settings)
    with session_factory(engine)() as session:
        session.execute(text("SET TRANSACTION READ ONLY"))
        specs = {row["id"]: row for row in load_config("team.json")}
        for agent in session.scalars(select(Agent).where(Agent.id.in_(specs)).order_by(Agent.id)):
            prompt = session.get(PromptVersion, agent.active_prompt_id)
            digest = hashlib.sha256(bundled_prompt(specs[agent.id]).encode()).hexdigest()
            routes = session.scalars(
                select(ModelRoute).where(
                    ModelRoute.role == agent.role, ModelRoute.provider == "openai"
                )
            ).all()
            print(
                json.dumps(
                    {
                        "agent": agent.id,
                        "prompt_version": prompt.version,
                        "synchronized": prompt.content_hash == digest,
                        "output_limit": agent.max_output_tokens,
                        "routes_disabled": all(not row.enabled for row in routes),
                        "input_limits": sorted({row.max_input_tokens for row in routes}),
                        "budget_zero": not agent.task_limit_usd,
                    }
                ),
                flush=True,
            )
    engine.dispose()
    if args.tools:
        from app.mock_agents import execute

        product = execute({"role": "product_creator"}, "{}")["result"]
        for option in production_options():
            if not option["available"]:
                print(
                    json.dumps(
                        {
                            "tool": option["id"],
                            "status": "unavailable",
                            "missing": option["missing"],
                        }
                    ),
                    flush=True,
                )
                continue
            try:
                built = build_files(product, ProductSpec(formats=[option["id"]]))
                print(
                    json.dumps(
                        {
                            "tool": option["id"],
                            "passed": built["qa"]["passed"],
                            "files": len(built["files"]),
                            "scope": "real_local_file_checks_not_business_validation",
                        }
                    ),
                    flush=True,
                )
            except Exception as error:
                print(
                    json.dumps(
                        {
                            "tool": option["id"],
                            "status": "failed",
                            "error_type": type(error).__name__,
                        }
                    ),
                    flush=True,
                )


if __name__ == "__main__":
    main()
