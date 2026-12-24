"""Research gates reuse real adapter metadata and the deterministic finance calculator."""

from decimal import Decimal

from app.finance_contracts import ResearchEconomics


def economics_assessment(raw, now):
    from app.tools import calculate_finance

    profile = ResearchEconomics.model_validate(raw) if raw else None
    values = profile.inputs.model_dump(mode="json") if profile else {}
    calculation = calculate_finance(values)
    # Keep partial inputs/currency for Finance; missing values must remain visible.
    calculation["inputs"] = values
    missing_basis = [
        key
        for key, value in values.items()
        if key != "currency"
        and value is not None
        and key not in {item.field for item in profile.basis}
    ]
    fresh = bool(profile and profile.observed_at <= now < profile.valid_until)
    stress = None
    if calculation["status"] != "insufficient_data":
        stressed = {
            **values,
            "price": str(Decimal(values["price"]) * Decimal("0.8")),
            "refund_fraction": str(
                min(Decimal(1), Decimal(values["refund_fraction"]) + Decimal("0.05"))
            ),
        }
        for key in ("variable_cost", "marketing_per_unit", "tax_per_unit", "fixed_cost", "hours"):
            stressed[key] = str(Decimal(values[key]) * Decimal("1.2"))
        stress = calculate_finance(stressed)
    return {
        "status": "documented_scenario"
        if fresh and not missing_basis and stress
        else "insufficient_data",
        "base": calculation,
        "stress": stress,
        "stress_assumptions": (
            "Price -20%, refunds +5pp, variable/marketing/tax/fixed costs "
            "and hours +20%; not a forecast"
        ),
        "missing_basis": missing_basis,
        "fresh": fresh,
        "basis": [item.model_dump(mode="json") for item in profile.basis] if profile else [],
        "valid_until": profile.valid_until.isoformat() if profile else None,
        "viable_scenario": bool(
            fresh
            and not missing_basis
            and stress
            and calculation["status"] == "positive_margin"
            and stress["status"] == "positive_margin"
        ),
        "actual_financial_result": False,
        "limitations": [
            "No sales/conversion forecast",
            "Costs include declared support, maintenance and production "
            "in variable/fixed costs and hours",
            "No automatic tax advice or currency conversion",
        ],
    }


def production_fit(category, options=None):
    from app.product_engine import DEFAULT_DELIVERABLE, production_options

    options = production_options() if options is None else options
    deliverable = DEFAULT_DELIVERABLE.get(category)
    compatible = (
        [
            item
            for item in options
            if deliverable in item["deliverables"] and item["declarative_design"]
        ]
        if deliverable
        else []
    )
    available = [item["id"] for item in compatible if item["available"]]
    return {
        "status": "requires_product_specific_design_review" if available else "not_available",
        "available": bool(available),
        "adapters": available,
        "deliverable": deliverable,
        "missing": {item["id"]: item["missing"] for item in compatible if not item["available"]},
        "verification": "dependency_detection_only; product_fit_and_execution_not_verified",
        "limitations": (
            "Bounded CSG, arithmetic sheets, primitive SVG, text documents, "
            "literal inactive n8n; no photography or arbitrary connectors"
        ),
    }


def qualify(candidate, economics, now, options=None):
    finance = economics_assessment(economics, now)
    fit = production_fit(candidate["category"], options)
    blockers = []
    if not candidate["verification"]["corroborated"]:
        blockers.append("independent_current_need_evidence_required")
    if not candidate["payment_intent_signals"] and candidate["demand_status"] == "unverified":
        blockers.append("payment_evidence_required")
    if candidate["conflicting_payment_signals"]:
        blockers.append("resolve_conflicting_payment_signals")
    if not candidate["competition"]["observed_entities"]:
        blockers.append("competitor_and_substitute_review_required")
    if not finance["viable_scenario"]:
        blockers.append("documented_current_positive_economics_required")
    if not fit["available"]:
        blockers.append("production_capability_unavailable")
    candidate.update(
        economics=finance,
        production_fit=fit,
        product_blockers=blockers,
        product_eligible=not blockers,
    )
    if not fit["available"]:
        candidate["priority_score"] = round(candidate["priority_score"] * 0.25, 2)
    candidate["product_brief"]["production"] = fit
    return candidate
