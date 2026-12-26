from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.agent_schemas import Money, StrictModel
from app.finance_contracts import EconomicsInput
from app.product_specs import ProductSpec
from app.research_contracts import MarketSignal


class WorkflowCreate(StrictModel):
    autonomous: bool = False
    start_paused: bool = False
    change_version_id: UUID | None = None
    change_variant: Literal["baseline", "candidate"] = "candidate"
    title: str = Field(min_length=3, max_length=128)
    niches: list[str] = Field(default_factory=list, max_length=10)
    objective: str = Field(default="", max_length=1000)
    economics: EconomicsInput = Field(default_factory=EconomicsInput)
    provider: Literal["mock", "openai"] = "mock"
    max_cost_usd: Money = Decimal("0")
    max_steps: int = Field(default=16, ge=12, le=20)
    deadline_hours: int = Field(default=24, ge=1, le=48)
    performance: list[dict] = Field(default_factory=list, max_length=1000)
    feedback: list[str] = Field(default_factory=list, max_length=30)
    research_mode: Literal["cached", "public_hn"] = "cached"
    purpose: Literal["experiment", "research", "strategy"] = "experiment"
    generation: ProductSpec | None = None
    orchestration: Literal["adaptive", "legacy"] = "adaptive"
    max_conflict_rounds: int = Field(default=3, ge=1, le=3)
    max_revision_rounds: int = Field(default=2, ge=0, le=3)
    max_delegation_depth: int = Field(default=3, ge=1, le=4)

    @model_validator(mode="after")
    def research_scope(self):
        if self.autonomous and self.orchestration != "adaptive":
            raise ValueError("Autonomous campaigns use the adaptive workflow")
        if not self.niches and len(self.objective.strip()) < 10:
            raise ValueError("Provide a research objective or optional niches")
        return self


class Control(StrictModel):
    action: Literal["pause", "resume", "stop"]


class ResearchRequest(StrictModel):
    niches: list[str] = Field(min_length=1, max_length=10)


class EvidenceImport(StrictModel):
    niche: str = Field(min_length=1, max_length=128)
    url: str = Field(max_length=2048)
    title: str = Field(min_length=1, max_length=512)
    excerpt: str = Field(min_length=1, max_length=8192)
    evidence_type: Literal["owner_sales", "owner_feedback", "official_report", "public_discussion"]
    provenance_note: str = Field(min_length=1, max_length=1000)
    market_signals: list[MarketSignal] = Field(default_factory=list, max_length=12)

    @model_validator(mode="after")
    def sale_provenance(self):
        from app.research import normalize

        if (
            any(signal.kind == "sale" for signal in self.market_signals)
            and self.evidence_type != "owner_sales"
        ):
            raise ValueError(
                "Sale claims require owner_sales attribution; discussions are not sales"
            )
        excerpt = normalize(self.title + " " + self.excerpt)
        if any(
            not normalize(signal.quote) or normalize(signal.quote) not in excerpt
            for signal in self.market_signals
        ):
            raise ValueError("Signal quotes must occur in the supplied title or excerpt")
        return self
