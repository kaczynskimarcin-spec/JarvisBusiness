from decimal import ROUND_CEILING, Decimal
from html import escape

from app.errors import DomainError

TOOL_NAMES = {
    "text.echo",
    "text.length",
    "finance.calculate",
    "research.search",
    "research.sources",
    "product.build",
    "quality.validate",
    "performance.calculate",
    "memory.read",
    "learning.propose",
    "images.generate",
    "images.edit",
}


def validate_tools(agent, invocations):
    if invocations and "tools:invoke" not in agent.permissions:
        raise DomainError("tool_permission_denied", 403)
    for call in invocations:
        if call.name not in TOOL_NAMES or call.name not in agent.allowed_tools:
            raise DomainError("tool_forbidden", 403)
        if call.name not in {"text.echo", "text.length"}:
            raise DomainError("tool_requires_typed_workflow_input", 422)


def simple_tools(calls):
    return [
        {
            "name": call["name"],
            "result": call["text"] if call["name"] == "text.echo" else len(call["text"]),
        }
        for call in calls
    ]


def calculate_finance(values):
    required = [
        "price",
        "fee_fraction",
        "fixed_fee",
        "variable_cost",
        "marketing_per_unit",
        "refund_fraction",
        "tax_per_unit",
        "fixed_cost",
        "hours",
        "hourly_rate",
    ]
    missing = [key for key in required if values.get(key) is None]
    if missing:
        return {
            "status": "insufficient_data",
            "missing": missing,
            "unit_margin": None,
            "break_even_units": None,
            "currency": values.get("currency", "PLN"),
        }
    data = {key: Decimal(str(values[key])) for key in required}
    if any(not value.is_finite() or value < 0 for value in data.values()):
        raise DomainError("invalid_financial_input", 422)
    if data["fee_fraction"] > 1 or data["refund_fraction"] > 1:
        raise DomainError("invalid_fraction", 422)
    margin = (
        data["price"] * (1 - data["refund_fraction"] - data["fee_fraction"])
        - data["fixed_fee"]
        - data["variable_cost"]
        - data["marketing_per_unit"]
        - data["tax_per_unit"]
    )
    fixed = data["fixed_cost"] + data["hours"] * data["hourly_rate"]
    return {
        "status": "positive_margin" if margin > 0 else "nonpositive_margin",
        "unit_margin": str(margin),
        "total_fixed_cost": str(fixed),
        "break_even_units": int((fixed / margin).to_integral_value(rounding=ROUND_CEILING))
        if margin > 0
        else None,
        "currency": values.get("currency", "PLN"),
        "inputs": values,
        "assumption": "Fees apply to gross price; refunds reduce revenue; owner-supplied tax cost.",
    }


def performance_metrics(records):
    if not records:
        return {"status": "no_data", "conversion": None, "revenue": None, "profit": None}
    keys = ("views", "sales", "revenue", "cost", "refunds")
    missing = sorted({key for row in records for key in keys if row.get(key) is None})
    if missing:
        return {
            "status": "insufficient_data",
            "missing": missing,
            "conversion": None,
            "revenue": None,
            "profit": None,
        }
    totals = {key: sum(Decimal(str(row[key])) for row in records) for key in keys}
    if any(not value.is_finite() or value < 0 for value in totals.values()):
        raise DomainError("invalid_performance_data", 422)
    return {
        "status": "observed",
        **{key: str(value) for key, value in totals.items()},
        "conversion": str(totals["sales"] / totals["views"]) if totals["views"] else None,
        "profit": str(totals["revenue"] - totals["cost"] - totals["refunds"]),
    }


def build_product(product):
    sections = "".join(
        f"<section><h2>{escape(s['heading'])}</h2><p>{escape(s['body'])}</p></section>"
        for s in product["sections"]
    )
    content = (
        "<!doctype html><html lang='pl'><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        "<title>" + escape(product["title"]) + "</title>"
        "<style>body{font:18px system-ui;max-width:900px;margin:40px auto;"
        "padding:24px;line-height:1.6}"
        "section{border-bottom:1px solid #ddd;padding:16px 0}@media print{body{margin:0}}</style>"
        "<h1>"
        + escape(product["title"])
        + "</h1><p>"
        + escape(product["description"])
        + "</p>"
        + sections
        + "<footer>"
        + escape(product["usage_instructions"])
        + "</footer></html>"
    )
    qa = {
        "utf8": True,
        "sections": len(product["sections"]),
        "no_scripts": "<script" not in content.lower(),
        "no_remote_assets": "src=" not in content.lower(),
        "size_bytes": len(content.encode()),
    }
    qa["passed"] = (
        qa["sections"] >= 2
        and qa["no_scripts"]
        and qa["no_remote_assets"]
        and qa["size_bytes"] < 1000000
    )
    return content, qa
