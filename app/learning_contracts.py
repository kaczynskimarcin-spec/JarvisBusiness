"""Bounded observations and owner-defined evaluation criteria; no executable expressions."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, HttpUrl, model_validator

from app.agent_schemas import Money, Slug, StrictModel


class ImprovementMetric(StrictModel):
    name: Literal[
        "quality_score",
        "cost_usd",
        "elapsed_seconds",
        "conversion",
        "profit_per_sale",
        "tool_success_rate",
    ]
    direction: Literal["increase", "decrease"]
    baseline: Decimal | None = Field(default=None, allow_inf_nan=False)
    target: Decimal = Field(allow_inf_nan=False)
    minimum_samples: int = Field(ge=1, le=10000)
    measurement: str = Field(min_length=10, max_length=400)


class ProposedSetting(StrictModel):
    key: Slug
    value: str = Field(min_length=1, max_length=600)


class ImprovementPlan(StrictModel):
    """A reviewable experiment specification, never a configuration patch to execute."""

    version: Literal[1] = 1
    scope: Literal["instructions", "strategy", "process", "routing", "tools"]
    target: Slug
    baseline_version: str = Field(min_length=1, max_length=128)
    settings: list[ProposedSetting] = Field(min_length=1, max_length=6)
    metrics: list[ImprovementMetric] = Field(min_length=1, max_length=6)
    evaluation_plan: list[str] = Field(min_length=1, max_length=6)
    rollback_plan: str = Field(min_length=20, max_length=800)
    max_cost_ratio: float = Field(default=1, ge=1, le=2, allow_inf_nan=False)
    max_latency_ratio: float = Field(default=1, ge=1, le=5, allow_inf_nan=False)

    @model_validator(mode="after")
    def bounded_change(self):
        allowed = {
            "instructions": {"instruction_candidate"},
            "strategy": {
                "priority_products",
                "target_market",
                "niche_selection",
                "platform_selection",
                "portfolio_selection",
            },
            "process": {
                "task_order",
                "acceptance_criteria",
                "handoff_contract",
                "feedback_policy",
                "max_revision_rounds",
                "max_conflict_rounds",
            },
            "routing": {
                "quality_weight",
                "cost_weight",
                "reliability_weight",
                "minimum_complexity",
                "preferred_model_profile",
                "required_competencies",
            },
            "tools": {
                "preferred_tools",
                "preferred_formats",
                "recipe_template",
                "evidence_requirements",
            },
        }
        keys = [item.key for item in self.settings]
        if set(keys) - allowed[self.scope] or len(set(keys)) != len(keys):
            raise ValueError("Setting outside the improvement scope")
        if any(not step or len(step) > 400 for step in self.evaluation_plan):
            raise ValueError("Bounded evaluation steps required")
        for metric in self.metrics:
            if metric.name in {"conversion", "tool_success_rate"} and (
                not 0 <= metric.target <= 1
                or (metric.baseline is not None and not 0 <= metric.baseline <= 1)
            ):
                raise ValueError("Rate outside zero to one")
            if metric.name in {"quality_score", "cost_usd", "elapsed_seconds"} and (
                metric.target < 0 or (metric.baseline is not None and metric.baseline < 0)
            ):
                raise ValueError("Nonnegative measurement required")
            if metric.baseline is not None and (
                (metric.direction == "increase" and metric.target <= metric.baseline)
                or (metric.direction == "decrease" and metric.target >= metric.baseline)
            ):
                raise ValueError("Target must improve the declared baseline")
        return self


class Lesson(StrictModel):
    conclusion: str = Field(min_length=10, max_length=600)
    recommendation: str = Field(min_length=10, max_length=600)
    source_job_ids: list[str] = Field(min_length=1, max_length=6)
    scope: Literal["instructions", "process", "strategy", "routing", "tools"] = "process"
    proposal_index: int | None = Field(default=None, ge=0, le=2)
    change: ImprovementPlan | None = None
    target_agents: list[str] = Field(default_factory=list, max_length=9)

    @model_validator(mode="after")
    def valid_sources(self):
        for value in self.source_job_ids:
            uuid.UUID(value)
        if len(set(self.source_job_ids)) != len(self.source_job_ids):
            raise ValueError("Duplicate lesson source")
        if len(set(self.target_agents)) != len(self.target_agents):
            raise ValueError("Duplicate lesson recipient")
        if self.change and self.change.scope != self.scope:
            raise ValueError("Improvement scope differs from lesson")
        if self.scope in {"instructions", "routing", "tools"} and self.change is None:
            raise ValueError("A measurable improvement plan is required")
        return self


class CampaignReflection(StrictModel):
    report_id: str = Field(max_length=36)
    source_job_ids: list[str] = Field(default_factory=list, max_length=6)
    root_causes: list[str] = Field(default_factory=list, max_length=4)
    ineffective_strategies: list[str] = Field(default_factory=list, max_length=4)
    missed_opportunities: list[str] = Field(default_factory=list, max_length=4)
    recommendations: list[str] = Field(min_length=1, max_length=4)
    uncertainties: list[str] = Field(min_length=1, max_length=4)

    @model_validator(mode="after")
    def bounded(self):
        uuid.UUID(self.report_id)
        for value in self.source_job_ids:
            uuid.UUID(value)
        for values in (
            self.root_causes,
            self.ineffective_strategies,
            self.missed_opportunities,
            self.recommendations,
            self.uncertainties,
        ):
            if any(not value or len(value) > 400 for value in values):
                raise ValueError("Campaign reflection must be bounded")
        return self


class ResultCheck(StrictModel):
    field: str = Field(
        pattern=r"^[a-z][a-z0-9_]*(\.(?:[a-z][a-z0-9_]*|[0-9]{1,3})){0,5}$", max_length=120
    )
    operator: Literal["equals", "contains", "gte", "lte", "nonempty"]
    value: str | float | bool | None = Field(default=None)

    @model_validator(mode="after")
    def bounded(self):
        import math

        if isinstance(self.value, str) and len(self.value) > 400:
            raise ValueError("Check value too long")
        if isinstance(self.value, float) and not math.isfinite(self.value):
            raise ValueError("Finite check value required")
        if self.operator in {"gte", "lte"} and (
            not isinstance(self.value, (float, int)) or isinstance(self.value, bool)
        ):
            raise ValueError("Numeric comparison required")
        return self


class BusinessOutcome(StrictModel):
    commerce_source_id: uuid.UUID | None = None
    experiment: Slug
    variant: Literal["baseline", "candidate"]
    job_id: uuid.UUID
    product: str = Field(min_length=1, max_length=128)
    platform: str = Field(min_length=1, max_length=80)
    period_start: datetime
    period_end: datetime
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    views: int | None = Field(default=None, ge=0, le=1_000_000_000)
    sales: int = Field(ge=0, le=1_000_000_000)
    revenue: Money
    cost: Money
    refunds: Money
    source_url: HttpUrl
    provenance_note: str = Field(min_length=20, max_length=1000)

    @model_validator(mode="after")
    def observed_period(self):
        if not self.period_start.tzinfo or not self.period_end.tzinfo:
            raise ValueError("Timezone required")
        self.period_start = self.period_start.astimezone(UTC)
        self.period_end = self.period_end.astimezone(UTC)
        if (
            self.period_end <= self.period_start
            or self.views is not None
            and self.sales > self.views
        ):
            raise ValueError("Invalid period or counts")
        if self.refunds > self.revenue:
            raise ValueError("Refunds exceed revenue")
        if self.source_url.username or self.source_url.password or len(str(self.source_url)) > 2048:
            raise ValueError("Invalid source URL")
        return self


class LessonActivation(StrictModel):
    expires_in_seconds: int = Field(default=3600, ge=1, le=86400)


class LessonWithdrawal(StrictModel):
    reason: str = Field(min_length=10, max_length=1000)


class RollbackRequest(StrictModel):
    activation_id: uuid.UUID
    expires_in_seconds: int = Field(default=3600, ge=1, le=86400)
