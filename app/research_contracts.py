"""Bounded host research contracts; evidence is not an instruction or a sales claim."""

from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.agent_schemas import StrictModel
from app.product_specs import ProductSpec

Category = Literal["utility_3d", "template", "document", "graphic", "automation", "photography"]


class ResearchSeed(StrictModel):
    query: str = Field(min_length=3, max_length=128)
    category: Category = "utility_3d"


class PortfolioCreate(StrictModel):
    title: str = Field(min_length=3, max_length=128)
    seeds: list[ResearchSeed] = Field(min_length=1, max_length=10)
    adapters: list[str] = Field(
        default_factory=lambda: ["hn", "stackexchange.3dprinting", "owner_import"],
        min_length=1,
        max_length=5,
    )
    max_requests: int = Field(default=60, ge=1, le=120)
    deadline_hours: int = Field(default=48, ge=1, le=168)


class PortfolioAdvance(StrictModel):
    max_requests: int = Field(default=1, ge=1, le=3)


class ResearchProductRequest(StrictModel):
    candidate_id: str = Field(pattern=r"^[0-9a-f]{24}$")
    generation: ProductSpec
    recipe_fit_confirmed: Literal[True]


class MarketSignal(StrictModel):
    """Owner-attested structured observations, not independently verified transactions."""

    kind: Literal["need", "competitor", "willingness_to_pay", "trend", "sale"]
    quote: str = Field(min_length=1, max_length=500)
    polarity: Literal["positive", "negative", "unknown"] = "unknown"
    entity: str | None = Field(default=None, min_length=1, max_length=128)
    features: list[str] = Field(default_factory=list, max_length=6)
    gaps: list[str] = Field(default_factory=list, max_length=6)
    asking_price: Decimal | None = Field(default=None, ge=0, le=1000000, allow_inf_nan=False)
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    metric: str | None = Field(default=None, min_length=1, max_length=64)
    value: Decimal | None = Field(default=None, ge=0, le=1000000000, allow_inf_nan=False)
    unit: str | None = Field(default=None, min_length=1, max_length=32)
    scope: str | None = Field(default=None, min_length=1, max_length=128)
    period_start: datetime | None = None
    period_end: datetime | None = None

    @model_validator(mode="after")
    def comparable_period(self):
        if self.asking_price is not None and (self.kind != "competitor" or not self.currency):
            raise ValueError("An asking price requires a competitor observation and currency")
        if any(not value.strip() or len(value) > 160 for value in self.features + self.gaps):
            raise ValueError("Feature and gap descriptions must be at most 160 characters")
        if self.kind == "trend":
            if any(
                value is None
                for value in (
                    self.metric,
                    self.value,
                    self.unit,
                    self.scope,
                    self.period_start,
                    self.period_end,
                )
            ):
                raise ValueError("Trend observations require a metric, scope, unit and period")
            if (
                self.period_start.tzinfo is None
                or self.period_end.tzinfo is None
                or self.period_start >= self.period_end
            ):
                raise ValueError("Trend periods must be ordered and include timezone")
        return self
