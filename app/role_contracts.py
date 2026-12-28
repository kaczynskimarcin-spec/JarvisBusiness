from typing import Literal

from pydantic import Field

from app.agent_schemas import AgentOutput, StrictModel
from app.learning_contracts import CampaignReflection, Lesson
from app.product_specs import ProductSpec
from app.research_contracts import Category


class PurchaseCase(StrictModel):
    """Why somebody would buy this; a judgement on stated grounds, never observed demand."""

    buyer: str = Field(min_length=3, max_length=200)
    occasion: str = Field(min_length=3, max_length=200)
    price_usd: float = Field(gt=0, le=1000, allow_inf_nan=False)
    free_alternative: str = Field(min_length=3, max_length=250)
    reason_to_pay: str = Field(min_length=10, max_length=350)
    against_free: Literal["clearly_better", "slightly_better", "same_or_worse"]


class Finding(StrictModel):
    niche: str
    customer: str
    need: str
    opportunity: str
    category: Category | None = None
    evidence_ids: list[str]
    score: float | None = Field(ge=0, le=5)
    confidence: Literal["low", "medium", "high"]
    unknowns: list[str]
    # Filled in only when the niches are compared.
    purchase: PurchaseCase | None = None


class ResearchOutput(StrictModel):
    findings: list[Finding]
    limitations: list[str]
    # Market Research compares the candidates and names the best supported one.
    selected_niche: str | None = None


class AssumedEconomics(StrictModel):
    """A labelled scenario for the host calculator; never an observed price or cost."""

    currency: Literal["PLN", "USD", "EUR", "GBP"]
    price: float = Field(ge=0, le=100000, allow_inf_nan=False)
    fee_fraction: float = Field(ge=0, le=1, allow_inf_nan=False)
    fixed_fee: float = Field(ge=0, le=100000, allow_inf_nan=False)
    variable_cost: float = Field(ge=0, le=100000, allow_inf_nan=False)
    marketing_per_unit: float = Field(ge=0, le=100000, allow_inf_nan=False)
    refund_fraction: float = Field(ge=0, le=1, allow_inf_nan=False)
    tax_per_unit: float = Field(ge=0, le=100000, allow_inf_nan=False)
    fixed_cost: float = Field(ge=0, le=100000, allow_inf_nan=False)
    hours: float = Field(ge=0, le=1000, allow_inf_nan=False)
    hourly_rate: float = Field(ge=0, le=10000, allow_inf_nan=False)
    rationale: str = Field(min_length=10, max_length=800)


class FinancialOutput(StrictModel):
    interpretation: str
    risks: list[str]
    decision: Literal["viable", "conditional", "not_viable", "insufficient_data"]
    assumed_economics: AssumedEconomics | None = None


class HardBlocker(StrictModel):
    """The only reasons that may stop a private prototype."""

    reason: Literal["need", "rights", "safety", "feasibility"]
    explanation: str = Field(min_length=10, max_length=600)


class DecisionOutput(StrictModel):
    recommendation: Literal["proceed", "research_more", "reject"]
    reasons: list[str]
    evidence_ids: list[str]
    confidence: Literal["low", "medium", "high"]
    blockers: list[str]
    risks: list[str] = Field(default_factory=list, max_length=10)
    hard_blockers: list[HardBlocker] = Field(default_factory=list, max_length=4)
    # Only the Manager's order step fills this in; the host checks it before production.
    product_order: ProductSpec | None = None
    # Also only from the order step: where the Creator can see well-made real objects.
    reference_queries: list[str] = Field(default_factory=list, max_length=2)
    # Only from the customer's look at a finished version: 1 to 10 against paid things.
    appeal: int | None = Field(default=None, ge=1, le=10)


def endorses(result):
    """A full endorsement, as publication and the portfolio shortlist require it."""
    return (
        result.get("recommendation") == "proceed"
        and not result.get("blockers")
        and not result.get("hard_blockers")
    )


class ProductSection(StrictModel):
    heading: str
    body: str


class ProductOutput(StrictModel):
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


class QualityOutput(StrictModel):
    verdict: Literal["pass", "fail"]
    issues: list[Issue]
    checks: list[str]
    limitations: list[str]
    visual_checks: list[VisualCheck] = Field(default_factory=list, max_length=8)
    requirement_reviews: list[RequirementReview] = Field(default_factory=list, max_length=12)


class MarketingOutput(StrictModel):
    title: str
    description: str
    keywords: list[str]
    channels: list[str]
    claims_to_verify: list[str]


class PerformanceOutput(StrictModel):
    data_status: Literal["observed", "no_data"]
    interpretation: str
    next_experiments: list[str]
    uncertainties: list[str]


class LearningOutput(StrictModel):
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
