"""Lessons and campaign reflections: bounded text with supplied sources, nothing executable."""

import uuid
from typing import Literal

from pydantic import Field, model_validator

from app.agent_schemas import StrictModel


class Lesson(StrictModel):
    conclusion: str = Field(min_length=10, max_length=600)
    recommendation: str = Field(min_length=10, max_length=600)
    source_job_ids: list[str] = Field(min_length=1, max_length=6)
    scope: Literal["process", "strategy"] = "process"
    target_agents: list[str] = Field(default_factory=list, max_length=9)

    @model_validator(mode="after")
    def valid_sources(self):
        for value in self.source_job_ids:
            uuid.UUID(value)
        if len(set(self.source_job_ids)) != len(self.source_job_ids):
            raise ValueError("Duplicate lesson source")
        if len(set(self.target_agents)) != len(self.target_agents):
            raise ValueError("Duplicate lesson recipient")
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


class LessonActivation(StrictModel):
    expires_in_seconds: int = Field(default=3600, ge=1, le=86400)


class LessonWithdrawal(StrictModel):
    reason: str = Field(min_length=10, max_length=1000)
