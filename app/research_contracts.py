"""Bounded host research contracts; evidence is not an instruction or a sales claim."""

import re
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_validator

from app.agent_schemas import StrictModel
from app.campaign_policy import CampaignExecution
from app.finance_contracts import ResearchEconomics
from app.product_specs import ProductSpec

Category = Literal["utility_3d", "template", "document", "graphic", "automation", "photography"]


class ResearchSeed(StrictModel):
    query: str = Field(min_length=3, max_length=128)
    category: Category = "utility_3d"


class ResearchTargets(StrictModel):
    discovery: int = Field(ge=1, le=100)
    deep_analysis: int = Field(ge=1, le=10)
    products: int = Field(ge=0, le=3)

    @model_validator(mode="after")
    def bounded_funnel(self):
        if not self.products <= self.deep_analysis <= self.discovery:
            raise ValueError("Targets must form a narrowing funnel")
        return self


class PortfolioCreate(StrictModel):
    targets: ResearchTargets | None = None
    title: str = Field(min_length=3, max_length=128)
    seeds: list[ResearchSeed] = Field(default_factory=list, max_length=10)
    objective: str = Field(default="", max_length=1000)
    categories: list[Category] = Field(
        default_factory=lambda: [
            "utility_3d",
            "template",
            "document",
            "graphic",
            "automation",
            "photography",
        ],
        min_length=1,
        max_length=6,
    )
    adapters: list[str] = Field(
        default_factory=lambda: [
            "hn",
            "hn.comments",
            "stackexchange.3dprinting",
            "github.issues",
            "github.repositories",
            "hn.trend.current",
            "hn.trend.previous",
            "owner_import",
        ],
        min_length=1,
        max_length=10,
    )
    max_requests: int = Field(default=60, ge=1, le=120)
    deadline_hours: int = Field(default=48, ge=1, le=168)
    execution: CampaignExecution = Field(default_factory=CampaignExecution)
    economics: dict[str, ResearchEconomics] = Field(default_factory=dict, max_length=100)

    @model_validator(mode="after")
    def economic_keys(self):
        if not self.seeds and len(self.objective.strip()) < 10:
            raise ValueError("Provide a research objective or optional exploration seeds")
        if any(not re.fullmatch(r"[0-9a-f]{24}", key) for key in self.economics):
            raise ValueError("Economic profiles must be keyed by candidate_id")
        return self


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
