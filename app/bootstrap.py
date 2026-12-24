import json
from datetime import datetime
from pathlib import Path

from alembic import command
from alembic.config import Config

from app.agent_schemas import AgentCreate, PromptCreate
from app.capabilities import load_config
from app.config import get_settings
from app.db import build_engine, session_factory
from app.models import Agent, ModelRoute, Schedule
from app.prompt_bundle import bundled_prompt
from app.registry import audit, create_agent, create_prompt

ROOT = Path(__file__).resolve().parents[1]


def seed(session):
    models = json.loads((ROOT / "config/models.json").read_text())
    team = json.loads((ROOT / "config/team.json").read_text())
    for spec in team:
        agent = session.get(Agent, spec["id"])
        if agent is None:
            agent = create_agent(
                session,
                AgentCreate(
                    id=spec["id"],
                    name=spec["name"],
                    role=spec["role"],
                    permissions=["ai:invoke", "tools:invoke"],
                    allowed_tools=spec["tools"],
                    allowed_providers=["mock", "openai"],
                    max_output_tokens=4096,
                ),
            )
            prompt = create_prompt(
                session,
                agent.id,
                PromptCreate(
                    content=bundled_prompt(spec),
                    change_note="Owner-authorized installation of bundled initial role contract",
                ),
            )
            agent.active_prompt_id, agent.prompt_revision = prompt.id, 1
            audit(session, "prompt.initial_installation", prompt.id, details={"agent_id": agent.id})
        for complexity in (1, 2, 3):
            route_id = f"{agent.id}.mock.{complexity}"
            if session.get(ModelRoute, route_id) is None:
                session.add(
                    ModelRoute(
                        id=route_id,
                        role=agent.role,
                        provider="mock",
                        model="mock-v1",
                        complexity=complexity,
                        input_per_million=0,
                        cached_input_per_million=0,
                        output_per_million=0,
                        max_input_tokens=16384,
                        max_output_tokens=4096,
                        enabled=True,
                        price_valid_until=datetime.fromisoformat(models["price_valid_until"]),
                    )
                )
            route_id = f"{agent.id}.openai.{complexity}"
            if session.get(ModelRoute, route_id) is None:
                tier = (
                    "economy"
                    if agent.role == "market_research" and complexity == 1
                    else spec["model"]
                )
                model = models["models"][tier]
                session.add(
                    ModelRoute(
                        id=route_id,
                        role=agent.role,
                        provider="openai",
                        model=model["id"],
                        complexity=complexity,
                        input_per_million=model["input"],
                        cached_input_per_million=model["cached"],
                        output_per_million=model["output"],
                        max_input_tokens=16384,
                        max_output_tokens=4096,
                        enabled=False,
                        price_valid_until=datetime.fromisoformat(models["price_valid_until"]),
                    )
                )
    # Register alternatives as disabled candidates; never change existing routes or authority.
    policy = load_config("routing_policy.json")
    roles = load_config("capabilities.json")["roles"]
    for spec in team:
        for alias, profile in policy["model_profiles"].items():
            if not set(roles.get(spec["role"], [])[:1]) <= set(profile["competencies"]):
                continue
            model = models["models"].get(alias)
            route_id = f"{spec['id']}.candidate.{alias}"
            if model and session.get(ModelRoute, route_id) is None:
                session.add(
                    ModelRoute(
                        id=route_id,
                        role=spec["role"],
                        provider="openai",
                        model=model["id"],
                        complexity=profile["max_complexity"],
                        input_per_million=model["input"],
                        cached_input_per_million=model["cached"],
                        output_per_million=model["output"],
                        max_input_tokens=16384,
                        max_output_tokens=4096,
                        enabled=False,
                        price_valid_until=datetime.fromisoformat(models["price_valid_until"]),
                    )
                )
    for slug, name, cron, interval in [
        ("daily-incremental", "Daily incremental research", "0 8 * * *", 86400),
        ("weekly-discovery", "Weekly broad discovery", "0 9 * * 1", 604800),
        ("monthly-strategy", "Monthly strategy analysis", "0 10 1 * *", 2419200),
    ]:
        if not session.get(Schedule, slug):
            session.add(
                Schedule(
                    id=slug,
                    name=name,
                    cron=cron,
                    min_interval_seconds=interval,
                    enabled=False,
                    template={
                        "title": name,
                        "niches": ["digital workbooks", "photography templates"],
                        "provider": "mock",
                        "max_cost_usd": "0",
                        "research_mode": "public_hn",
                        "purpose": "strategy" if slug == "monthly-strategy" else "research",
                    },
                )
            )
        existing_schedule = session.get(Schedule, slug)
        if (
            existing_schedule
            and not existing_schedule.enabled
            and not existing_schedule.approval_id
        ):
            existing_schedule.template = {
                **existing_schedule.template,
                "research_mode": "public_hn",
                "purpose": "strategy" if slug == "monthly-strategy" else "research",
            }
    session.flush()


def main():
    command.upgrade(Config("alembic.ini"), "head")
    engine = build_engine(get_settings())
    try:
        with session_factory(engine).begin() as session:
            seed(session)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
