"""Commerce inputs never carry credentials, arbitrary endpoints or executable content."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal

from pydantic import Field, HttpUrl, model_validator

from app.agent_schemas import Money, StrictModel


class FeeProfile(StrictModel):
    platform: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,31}$")
    currency: Literal["USD", "EUR", "PLN", "GBP"]
    total_sale_fraction: Decimal = Field(ge=0, lt=1, allow_inf_nan=False)
    fixed_sale_fee: Money
    upfront_fee: Money
    allocated_subscription_cost: Money
    scope: str = Field(min_length=10, max_length=300)
    source_urls: list[HttpUrl] = Field(min_length=1, max_length=5)
    checked_at: datetime
    valid_until: datetime
    includes_processor_ads_and_regulatory_fees: Literal[True]

    @model_validator(mode="after")
    def bounded_verification(self):
        if (
            self.checked_at.tzinfo is None
            or self.valid_until.tzinfo is None
            or not 0 < (self.valid_until - self.checked_at).total_seconds() <= 2678400
        ):
            raise ValueError("Fee verification requires a timezone and validity up to 31 days")
        for url in self.source_urls:
            if url.scheme != "https" or url.username or url.password or len(str(url)) > 2048:
                raise ValueError("Fee references must be credential-free HTTPS URLs")
        return self


class PricingInput(StrictModel):
    currency: Literal["USD", "EUR", "PLN", "GBP"] = "USD"
    candidate_prices: list[Money] = Field(min_length=1, max_length=12)
    variable_cost: Money | None = None
    marketing_per_unit: Money | None = None
    refund_fraction: Decimal | None = Field(default=None, ge=0, le=1, allow_inf_nan=False)
    tax_per_unit: Money | None = None
    fixed_cost: Money | None = None
    hours: Money | None = None
    hourly_rate: Money | None = None
    target_margin_fraction: Decimal = Field(default=Decimal("0.30"), ge=0, lt=1)
    fee_profiles: list[FeeProfile] = Field(default_factory=list, max_length=3)

    @model_validator(mode="after")
    def unique_profiles(self):
        if len({profile.platform for profile in self.fee_profiles}) != len(self.fee_profiles):
            raise ValueError("Only one applicable fee profile per platform")
        if any(profile.currency != self.currency for profile in self.fee_profiles):
            raise ValueError("Fee profiles and prices must use the same currency; no implicit FX")
        if any(
            price <= 0 or price != price.quantize(Decimal("0.01"))
            for price in self.candidate_prices
        ):
            raise ValueError("Candidate prices must be positive with at most two decimal places")
        return self


class OfferCreate(StrictModel):
    artifact_id: uuid.UUID
    previous_offer_id: uuid.UUID | None = None
    category: Literal["utility_3d", "template", "document", "graphic", "automation", "photography"]
    language: Literal["en"] = "en"
    platforms: list[str] = Field(
        default_factory=lambda: ["etsy", "gumroad", "payhip"], min_length=1, max_length=3
    )
    title: str = Field(min_length=3, max_length=140)
    customer: str = Field(min_length=3, max_length=200)
    use_case: str = Field(min_length=10, max_length=1000)
    license_text: str = Field(min_length=20, max_length=4000)
    rights_note: str = Field(min_length=20, max_length=1000)
    ai_disclosure: str = Field(min_length=3, max_length=500)
    keywords: list[str] = Field(default_factory=list, max_length=13)
    evidence_ids: list[uuid.UUID] = Field(default_factory=list, max_length=12)
    pricing: PricingInput

    @model_validator(mode="after")
    def bounded_keywords(self):
        if any(not value.strip() or len(value) > 20 for value in self.keywords):
            raise ValueError("Keywords must be nonempty and at most 20 characters")
        return self


class CommerceCoordination(StrictModel):
    provider: Literal["mock", "openai"] = "mock"
    max_cost_usd_per_job: Money = Decimal("0")


class PublicationRequest(StrictModel):
    action: Literal["publish", "update", "withdraw"] = "publish"
    target_publication_id: uuid.UUID | None = None
    account_reference: str = Field(min_length=3, max_length=80)
    maximum_manual_spend: Money
    terms_and_rights_reviewed: Literal[True]
    expires_in_seconds: int = Field(default=3600, ge=1, le=86400)

    @model_validator(mode="after")
    def existing_target(self):
        if self.action != "publish" and self.target_publication_id is None:
            raise ValueError("Update and withdrawal require an existing publication")
        if self.action == "publish" and self.target_publication_id is not None:
            raise ValueError("Use update for a previously reported publication")
        return self


class PublicationReceipt(StrictModel):
    external_product_id: str = Field(min_length=1, max_length=128)
    url: HttpUrl
    actual_manual_spend: Money
    executed_at: datetime
    note: str = Field(min_length=20, max_length=1000)

    @model_validator(mode="after")
    def dated_action(self):
        if self.executed_at.tzinfo is None:
            raise ValueError("Manual action time must include timezone")
        self.executed_at = self.executed_at.astimezone(UTC)
        if (
            self.url.scheme != "https"
            or self.url.username
            or self.url.password
            or len(str(self.url)) > 2048
        ):
            raise ValueError("Publication receipt must use a credential-free HTTPS URL")
        return self


class ManualSpendReconciliation(StrictModel):
    outcome: Literal["not_executed", "failed_action"]
    actual_manual_spend: Money
    provenance_note: str = Field(min_length=20, max_length=1000)

    @model_validator(mode="after")
    def no_spend_without_action(self):
        if self.outcome == "not_executed" and self.actual_manual_spend:
            raise ValueError("An unexecuted action has zero actual spend")
        return self


class SalesImport(StrictModel):
    publication_id: uuid.UUID
    report_reference: str = Field(min_length=1, max_length=128)
    period_start: datetime
    period_end: datetime
    currency: Literal["USD", "EUR", "PLN", "GBP"]
    sales: int = Field(ge=0, le=1000000000)
    views: int | None = Field(default=None, ge=0, le=1000000000)
    revenue: Money
    fees: Money
    refunds: Money
    other_cost: Money
    source_url: HttpUrl
    provenance_note: str = Field(min_length=20, max_length=1000)

    @model_validator(mode="after")
    def observed_period(self):
        if (
            self.period_start.tzinfo is None
            or self.period_end.tzinfo is None
            or self.period_start >= self.period_end
        ):
            raise ValueError("Sales periods must be ordered and include timezone")
        self.period_start = self.period_start.astimezone(UTC)
        self.period_end = self.period_end.astimezone(UTC)
        if self.views is not None and self.sales > self.views:
            raise ValueError("Sales cannot exceed the declared comparable view count")
        if (
            self.source_url.scheme != "https"
            or self.source_url.username
            or self.source_url.password
            or len(str(self.source_url)) > 2048
        ):
            raise ValueError("Report source must be a credential-free HTTPS URL")
        return self
