import json
from decimal import Decimal

from sqlalchemy import func, select

from app.budget import money
from app.errors import DomainError
from app.models import ModelRoute


def choose_route(session, agent, request, prompt, output_schema):
    routes = session.scalars(
        select(ModelRoute).where(
            ModelRoute.enabled.is_(True),
            ModelRoute.role.in_([agent.role, "*"]),
            ModelRoute.provider == request.provider,
            ModelRoute.complexity == request.complexity,
        )
    ).all()
    now = session.scalar(select(func.now()))
    candidates = []
    for route in routes:
        if request.provider != "mock" and route.price_valid_until <= now:
            continue
        output_limit = min(
            request.max_output_tokens, agent.max_output_tokens, route.max_output_tokens
        )
        # Conservative UTF-8 byte upper bound plus protocol/schema overhead, no truncation.
        size = (
            len(
                json.dumps(
                    {
                        "instructions": prompt.content,
                        "input": request.text,
                        "schema": output_schema,
                    },
                    ensure_ascii=False,
                ).encode()
            )
            + 2048
        )
        if size > route.max_input_tokens:
            continue
        upper = money(
            (
                route.max_input_tokens * route.input_per_million * Decimal("1.25")
                + output_limit * route.output_per_million
            )
            / Decimal(1000000)
        )
        if upper > min(agent.task_limit_usd, request.max_cost_usd):
            continue
        candidates.append(
            (route.role != agent.role, upper, route.priority, route.id, route, output_limit)
        )
    if not candidates:
        raise DomainError("no_affordable_route")
    _, estimate, _, _, route, output_limit = min(candidates, key=lambda row: row[:4])
    from pathlib import Path

    catalog = json.loads((Path(__file__).resolve().parents[1] / "config/models.json").read_text())
    metadata = next((item for item in catalog["models"].values() if item["id"] == route.model), {})
    return {
        "id": route.id,
        "provider": route.provider,
        "model": route.model,
        "input_per_million": str(route.input_per_million),
        "cached_input_per_million": str(route.cached_input_per_million),
        "output_per_million": str(route.output_per_million),
        "cache_write_30m_per_million": str(route.input_per_million * Decimal("1.25")),
        "cache_write_12h_per_million": str(route.input_per_million * Decimal("2.5")),
        "prompt_cache_options": metadata.get("prompt_cache_options"),
        "max_input_tokens": route.max_input_tokens,
        "max_output_tokens": output_limit,
        "price_valid_until": route.price_valid_until.isoformat(),
        "reservation_usd": str(estimate),
        "reasoning_effort": metadata.get("reasoning_effort"),
    }
