"""Shared native-currency assumptions; no implicit zero costs or FX conversion."""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.agent_schemas import Money, StrictModel


class EconomicsInput(StrictModel):
    currency: Literal["PLN", "USD", "EUR", "GBP"] = "PLN"
    price: Money | None = None
    fee_fraction: Decimal | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    fixed_fee: Money | None = None
    variable_cost: Money | None = None
    marketing_per_unit: Money | None = None
    refund_fraction: Decimal | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    tax_per_unit: Money | None = None
    fixed_cost: Money | None = None
    hours: Money | None = None
    hourly_rate: Money | None = None


class FinancialBasis(StrictModel):
    field: Literal[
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
    status: Literal["assumption", "owner_observed"]
    note: str = Field(min_length=8, max_length=500)
    source_url: str | None = Field(default=None, max_length=2048)


class ResearchEconomics(StrictModel):
    inputs: EconomicsInput = Field(default_factory=EconomicsInput)
    basis: list[FinancialBasis] = Field(default_factory=list, max_length=11)
    observed_at: datetime
    valid_until: datetime

    @model_validator(mode="after")
    def provenance(self):
        if (
            not self.observed_at.tzinfo
            or not self.valid_until.tzinfo
            or self.valid_until <= self.observed_at
        ):
            raise ValueError(
                "Financial assumptions require an ordered timezone-aware validity period"
            )
        if self.valid_until - self.observed_at > timedelta(days=90):
            raise ValueError("Financial assumptions must be reviewed at least every 90 days")
        if len({item.field for item in self.basis}) != len(self.basis):
            raise ValueError("Duplicate financial provenance")
        for item in self.basis:
            if item.source_url:
                from app.research_sources import canonical_url

                canonical_url(item.source_url)  # Reference only, never fetched.
            if item.status == "owner_observed" and not item.source_url:
                raise ValueError("Observed figures require a source reference")
        return self
