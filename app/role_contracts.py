from typing import Literal

from pydantic import Field

from app.agent_schemas import AgentOutput, StrictModel
from app.collaboration_contracts import CollaborationOutput
from app.learning_contracts import CampaignReflection, Lesson
from app.product_specs import ProductSpec


class CollaborativeOutput(StrictModel):
    collaboration: CollaborationOutput | None = None


class Finding(StrictModel):
    niche: str
    customer: str
    need: str
    opportunity: str
    evidence_ids: list[str]
    score: float | None = Field(ge=0, le=5)
    confidence: Literal["low", "medium", "high"]
    unknowns: list[str]


class ResearchOutput(CollaborativeOutput):
    findings: list[Finding]
    limitations: list[str]


class FinancialOutput(CollaborativeOutput):
    interpretation: str
    risks: list[str]
    decision: Literal["viable", "conditional", "not_viable", "insufficient_data"]


class DecisionOutput(CollaborativeOutput):
    recommendation: Literal["proceed", "research_more", "reject"]
    reasons: list[str]
    evidence_ids: list[str]
    confidence: Literal["low", "medium", "high"]
    blockers: list[str]


class ProductSection(StrictModel):
    heading: str
    body: str


class ProductOutput(CollaborativeOutput):
    title: str
    description: str
    sections: list[ProductSection] = Field(min_length=2, max_length=30)
    usage_instructions: str
    provenance_notes: list[str]
    generation: ProductSpec | None = None


class Issue(StrictModel):
    severity: Literal["critical", "major", "minor"]
    description: str


class VisualCheck(StrictModel):
    criterion_id: str = Field(max_length=32)
    verdict: Literal["pass", "fail", "unverifiable"]
    evidence_file_ids: list[str] = Field(min_length=1, max_length=2)
    note: str = Field(min_length=5, max_length=400)


class RequirementReview(StrictModel):
    criterion_id: str = Field(max_length=32)
    verdict: Literal["pass", "fail", "unverifiable"]
    evidence_refs: list[str] = Field(default_factory=list, max_length=6)
    explanation: str = Field(min_length=10, max_length=400)
    correction: str = Field(default="", max_length=400)


class QualityOutput(CollaborativeOutput):
    verdict: Literal["pass", "fail"]
    issues: list[Issue]
    checks: list[str]
    limitations: list[str]
    visual_checks: list[VisualCheck] = Field(default_factory=list, max_length=8)
    requirement_reviews: list[RequirementReview] = Field(default_factory=list, max_length=12)


class MarketingOutput(CollaborativeOutput):
    title: str
    description: str
    keywords: list[str]
    channels: list[str]
    claims_to_verify: list[str]


class PerformanceOutput(CollaborativeOutput):
    data_status: Literal["observed", "no_data"]
    interpretation: str
    next_experiments: list[str]
    uncertainties: list[str]


class Improvement(StrictModel):
    agent_id: str
    hypothesis: str
    proposed_instruction: str
    evaluation_cases: list[str] = Field(min_length=20, max_length=30)
    expected_benefit: str
    risks: list[str]


class LearningOutput(CollaborativeOutput):
    proposals: list[Improvement] = Field(max_length=3)
    evidence_summary: str
    limitations: list[str]
    lessons: list[Lesson] = Field(default_factory=list, max_length=4)
    campaign_reviews: list[CampaignReflection] = Field(default_factory=list, max_length=3)


CONTRACTS = {
    "market_research": ResearchOutput,
    "financial_analyst": FinancialOutput,
    "manager": DecisionOutput,
    "independent_reviewer": DecisionOutput,
    "product_creator": ProductOutput,
    "quality": QualityOutput,
    "marketing": MarketingOutput,
    "performance": PerformanceOutput,
    "learning": LearningOutput,
}


def output_contract(role):
    return CONTRACTS.get(role, AgentOutput)
