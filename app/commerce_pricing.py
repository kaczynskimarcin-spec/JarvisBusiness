"""Native-currency proposals over the existing deterministic finance calculator."""

from decimal import ROUND_CEILING, Decimal

from app.tools import calculate_finance


def price_platform(pricing, platform, now):
    profile = next((p for p in pricing.fee_profiles if p.platform == platform), None)
    if not profile or profile.checked_at > now or profile.valid_until <= now:
        return {
            "status": "verified_fee_profile_required",
            "selected_price": None,
            "currency": pricing.currency,
            "options": [],
            "finance": {"status": "insufficient_data"},
        }
    options = []
    for price in sorted(set(pricing.candidate_prices)):
        values = {
            "currency": pricing.currency,
            "price": str(price),
            "fee_fraction": str(profile.total_sale_fraction),
            "fixed_fee": str(profile.fixed_sale_fee),
            **{
                name: str(getattr(pricing, name)) if getattr(pricing, name) is not None else None
                for name in (
                    "variable_cost",
                    "marketing_per_unit",
                    "refund_fraction",
                    "tax_per_unit",
                    "hours",
                    "hourly_rate",
                )
            },
            "fixed_cost": str(
                pricing.fixed_cost + profile.upfront_fee + profile.allocated_subscription_cost
            )
            if pricing.fixed_cost is not None
            else None,
        }
        finance = calculate_finance(values)
        margin_fraction = (
            Decimal(finance["unit_margin"]) / price if finance.get("unit_margin") else None
        )
        meets = (
            finance["status"] == "positive_margin"
            and margin_fraction is not None
            and margin_fraction >= pricing.target_margin_fraction
        )
        options.append({"price": str(price), "meets_target": meets, "finance": finance})
    eligible = [option for option in options if option["meets_target"]]
    chosen = eligible[0] if eligible else None
    floor = None
    if pricing.refund_fraction is not None:
        denominator = (
            1
            - profile.total_sale_fraction
            - pricing.refund_fraction
            - pricing.target_margin_fraction
        )
        variable = (pricing.variable_cost, pricing.marketing_per_unit, pricing.tax_per_unit)
        if denominator > 0 and all(value is not None for value in variable):
            floor = str(
                ((sum(variable, profile.fixed_sale_fee)) / denominator).quantize(
                    Decimal("0.01"),
                    rounding=ROUND_CEILING,
                )
            )
    return {
        "status": "proposal" if chosen else "no_supported_price",
        "selected_price": chosen["price"] if chosen else None,
        "currency": pricing.currency,
        "minimum_target_price": floor,
        "finance": chosen["finance"] if chosen else {"status": "insufficient_or_nonviable"},
        "options": options,
        "fee_profile": profile.model_dump(mode="json"),
        "demand_validation": "not_established_by_price_calculation",
        "assumption": "Gross-price fees/refund allowance; all costs supplied in one currency",
    }
