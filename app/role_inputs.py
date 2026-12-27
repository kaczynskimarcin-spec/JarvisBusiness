"""Published, typed input contracts for the nine business roles."""

from pydantic import Field

from app.agent_schemas import StrictModel
from app.product_specs import ProductSpec


class EvidenceInput(StrictModel):
    brief: dict = Field(default_factory=dict)
    sources: list[dict] = Field(default_factory=list, max_length=80)
    niches: list[str] = Field(default_factory=list, max_length=40)
    finance: dict = Field(default_factory=dict)
    market_intelligence: dict = Field(default_factory=dict)
    research_control: dict = Field(default_factory=dict)
    commerce_context: dict = Field(default_factory=dict)
    agent_memory: list[dict] = Field(default_factory=list, max_length=2)
    coordination: dict = Field(default_factory=dict)
    shared_experience: list[dict] = Field(default_factory=list, max_length=6)
    visual_context: dict = Field(default_factory=dict)


class ResearchInput(EvidenceInput):
    extraction: dict = Field(default_factory=dict)
    instruction: str = ""


class FinancialInput(EvidenceInput):
    research: dict = Field(default_factory=dict)


class ManagerInput(EvidenceInput):
    research: dict = Field(default_factory=dict)
    financial_analysis: dict = Field(default_factory=dict)
    learning: dict = Field(default_factory=dict)
    decisions: dict = Field(default_factory=dict)
    product: dict = Field(default_factory=dict)
    artifact_qa: dict = Field(default_factory=dict)
    quality: dict = Field(default_factory=dict)
    artifact_id: str | None = None


class ReviewerInput(ManagerInput):
    observed_performance: dict = Field(default_factory=dict)
    scope: str = ""
    instruction: str = ""


class CreatorInput(EvidenceInput):
    research: dict = Field(default_factory=dict)
    financial_analysis: dict = Field(default_factory=dict)
    decisions: dict = Field(default_factory=dict)
    generation: ProductSpec | None = None
    feedback: dict = Field(default_factory=dict)
    previous_product: dict = Field(default_factory=dict)
    parent_artifact_id: str | None = Field(default=None, max_length=36)
    version_note: str = Field(default="Generated product version", max_length=400)
    production_options: list[dict] = Field(default_factory=list, max_length=16)
    production_plan: dict = Field(default_factory=dict)


class QualityInput(EvidenceInput):
    research: dict = Field(default_factory=dict)
    financial_analysis: dict = Field(default_factory=dict)
    product: dict = Field(default_factory=dict)
    artifact_qa: dict = Field(default_factory=dict)
    artifact_id: str | None = None


class MarketingInput(EvidenceInput):
    research: dict = Field(default_factory=dict)
    financial_analysis: dict = Field(default_factory=dict)
    artifact_id: str | None = None
    artifact_qa: dict = Field(default_factory=dict)
    review: dict = Field(default_factory=dict)
    instruction: str = ""
    product: dict = Field(default_factory=dict)
    quality: dict = Field(default_factory=dict)


class PerformanceInput(StrictModel):
    brief: dict = Field(default_factory=dict)
    metrics: dict = Field(default_factory=dict)
    commerce_context: dict = Field(default_factory=dict)
    agent_memory: list[dict] = Field(default_factory=list, max_length=2)
    coordination: dict = Field(default_factory=dict)
    shared_experience: list[dict] = Field(default_factory=list, max_length=6)


class LearningInput(PerformanceInput):
    learning_analysis: dict = Field(default_factory=dict)
    history: dict = Field(default_factory=dict)
    history_limited: bool = True
    execution_measurements: list[dict] = Field(default_factory=list, max_length=40)
    execution_history: list[dict] = Field(default_factory=list, max_length=40)
    feedback: list = Field(default_factory=list, max_length=100)
    observed_performance: dict = Field(default_factory=dict)


INPUT_CONTRACTS = {
    "market_research": ResearchInput,
    "financial_analyst": FinancialInput,
    "manager": ManagerInput,
    "independent_reviewer": ReviewerInput,
    "product_creator": CreatorInput,
    "quality": QualityInput,
    "marketing": MarketingInput,
    "performance": PerformanceInput,
    "learning": LearningInput,
}
