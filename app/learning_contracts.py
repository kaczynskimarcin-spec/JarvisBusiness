"""Bounded observations and owner-defined evaluation criteria; no executable expressions."""

import uuid
from datetime import UTC, datetime
from typing import Literal

from pydantic import Field, HttpUrl, model_validator

from app.agent_schemas import Money, Slug, StrictModel


class Lesson(StrictModel):
    conclusion: str = Field(min_length=10, max_length=600)
    recommendation: str = Field(min_length=10, max_length=600)
    source_job_ids: list[str] = Field(min_length=1, max_length=6)
    scope: Literal["process", "strategy"] = "process"
    proposal_index: int | None = Field(default=None, ge=0, le=2)

    @model_validator(mode="after")
    def valid_sources(self):
        for value in self.source_job_ids:
            uuid.UUID(value)
        if len(set(self.source_job_ids)) != len(self.source_job_ids):
            raise ValueError("Duplicate lesson source")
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
    experiment: Slug
    variant: Literal["baseline", "candidate"]
    job_id: uuid.UUID
    product: str = Field(min_length=1, max_length=128)
    platform: str = Field(min_length=1, max_length=80)
    period_start: datetime
    period_end: datetime
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    views: int = Field(ge=0, le=1_000_000_000)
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
        if self.period_end <= self.period_start or self.sales > self.views:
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
