import copy
import json
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

Money = Annotated[
    Decimal, Field(ge=0, le=1000000, max_digits=18, decimal_places=8, allow_inf_nan=False)
]
Slug = Annotated[str, Field(min_length=1, max_length=64, pattern=r"^[a-z][a-z0-9_.-]*$")]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


def structured_schema(schema):
    """One compact strict schema for provider dispatch and conservative admission sizing."""
    if isinstance(schema, list):
        return [structured_schema(value) for value in schema]
    if not isinstance(schema, dict):
        return schema
    result = {}
    for key, value in schema.items():
        if key in {"title", "default"}:
            continue
        if key in {"properties", "$defs", "definitions", "patternProperties"}:
            result[key] = {name: structured_schema(child) for name, child in value.items()}
        else:
            result[key] = structured_schema(value)
    if result.get("type") == "object":
        result["additionalProperties"] = False
        result["required"] = list(result.get("properties", {}))
    return result


def bind_proposals(defs, context, *, has_sources):
    """Express host cross-field rules in the schema, so a strict response cannot break them."""
    question = defs.get("EvidenceQuestion", {}).get("properties")
    if question:
        # A question names its own category; it may refer to a hypothesis only if one can exist.
        category = question["category"]
        question["category"] = next(
            (item for item in category.get("anyOf", []) if item.get("type") != "null"), category
        )
        if not has_sources:
            question["hypothesis_key"] = {"type": "null"}
        adapters = (context.get("research_control") or {}).get("authorized_adapters")
        if adapters:
            question["adapter"] = {"type": "string", "enum": sorted(adapters)}
    task = defs.get("TaskProposal", {}).get("properties")
    agents = (context.get("coordination") or {}).get("available_agents")
    if task and agents:
        names = sorted(item["id"] for item in agents)
        task["agent_id"] = {"type": "string", "enum": names}
        message = defs.get("MessageProposal", {}).get("properties")
        if message:
            message["recipient"] = {"type": "string", "enum": [*names, "owner"]}


def evidence_bound_schema(schema, text):
    """Constrain citations to this request's sources, including in nested findings."""
    try:
        context = json.loads(text)
    except (ValueError, TypeError):
        context = {}
    sources = context.get("sources", []) if isinstance(context, dict) else []
    ids = set()
    for source in sources if isinstance(sources, list) else []:
        value = source.get("id") if isinstance(source, dict) else None
        if not isinstance(value, str) or len(value) != 36:
            continue
        try:
            UUID(value)
        except ValueError:
            continue
        ids.add(value)
    if len(ids) > 128:
        from app.errors import DomainError

        raise DomainError("source_reference_limit", 422)
    result = copy.deepcopy(schema)
    if isinstance(context, dict):
        bind_proposals(result.get("$defs", {}), context, has_sources=bool(ids))

    def bind(node):
        if isinstance(node, dict):
            hypotheses = node.get("properties", {}).get("hypotheses")
            if not ids and isinstance(hypotheses, dict) and hypotheses.get("type") == "array":
                hypotheses["maxItems"] = 0
            refs = node.get("properties", {}).get("evidence_ids")
            if isinstance(refs, dict) and refs.get("type") == "array":
                refs["items"] = {"type": "string"}
                if ids:
                    refs["items"]["enum"] = sorted(ids)
                else:
                    refs.pop("minItems", None)
                    refs["maxItems"] = 0
            for value in node.values():
                bind(value)
        elif isinstance(node, list):
            for value in node:
                bind(value)

    bind(result)
    # Bind campaign reflections per report, not to the union of all historical jobs.
    # A report with no executed jobs must cite none; other reports cannot lend it evidence.
    reports = (
        context.get("learning_analysis", {}).get("campaign_reviews", [])
        if isinstance(context, dict)
        else []
    )
    reflection = result.get("$defs", {}).get("CampaignReflection")
    reviews = result.get("properties", {}).get("campaign_reviews")
    if isinstance(reflection, dict) and isinstance(reviews, dict):
        reviews["minItems"] = reviews["maxItems"] = len(reports)
        variants = []
        for report in reports:
            variant = copy.deepcopy(reflection)
            props = variant["properties"]
            props["report_id"]["enum"] = [report["report_id"]]
            job_ids = sorted({item["id"] for item in report.get("source_jobs", [])})
            if job_ids:
                props["source_job_ids"]["items"] = {"type": "string", "enum": job_ids}
            else:
                props["source_job_ids"]["maxItems"] = 0
            variants.append(variant)
        if variants:
            result["$defs"]["CampaignReflection"] = {"anyOf": variants}
    return result


class AgentCreate(StrictModel):
    id: Slug
    name: str = Field(min_length=1, max_length=128)
    role: Slug
    permissions: list[Literal["ai:invoke", "tools:invoke"]] = Field(
        default_factory=lambda: ["ai:invoke"], max_length=2
    )
    allowed_tools: list[str] = Field(default_factory=list, max_length=16)
    allowed_providers: list[Literal["mock", "openai", "ollama"]] = Field(
        default_factory=lambda: ["mock"], max_length=3
    )
    task_limit_usd: Money = Decimal("0")
    budget_limit_usd: Money = Decimal("0")
    max_output_tokens: int = Field(default=512, ge=64, le=16384)
    enabled: bool = True

    @model_validator(mode="after")
    def check_permissions(self):
        if self.allowed_tools and "tools:invoke" not in self.permissions:
            raise ValueError("Tools require tools:invoke permission")
        return self


class AgentPolicy(StrictModel):
    expected_revision: int = Field(ge=1)
    permissions: list[Literal["ai:invoke", "tools:invoke"]] = Field(max_length=2)
    allowed_tools: list[str] = Field(max_length=16)
    allowed_providers: list[Literal["mock", "openai", "ollama"]] = Field(max_length=3)
    task_limit_usd: Money
    max_output_tokens: int = Field(ge=64, le=16384)
    enabled: bool


class PromptCreate(StrictModel):
    content: str = Field(min_length=1, max_length=32768)
    change_note: str = Field(min_length=1, max_length=1000)


class ActivationRequest(StrictModel):
    expires_in_seconds: int = Field(default=3600, ge=1, le=86400)


class ToolInvocation(StrictModel):
    name: str = Field(max_length=64)
    text: str = Field(max_length=4096)


class AgentJobCreate(StrictModel):
    max_input_tokens: int | None = Field(default=None, ge=4096, le=65536)
    change_version_id: UUID | None = None
    change_variant: Literal["baseline", "candidate"] = "candidate"
    agent_id: Slug
    text: str = Field(min_length=1, max_length=65536)
    complexity: int = Field(default=1, ge=1, le=3)
    required_competencies: list[Slug] = Field(default_factory=list, max_length=6)
    required_model_capabilities: list[Slug] = Field(default_factory=list, max_length=6)
    minimum_quality: float = Field(default=0, ge=0, le=1, allow_inf_nan=False)
    provider: Literal["mock", "openai"] = "mock"
    max_cost_usd: Money = Decimal("0")
    max_output_tokens: int = Field(default=512, ge=64, le=16384)
    tools: list[ToolInvocation] = Field(default_factory=list, max_length=4)
    max_attempts: int = Field(default=3, ge=1, le=5)
    timeout_seconds: float = Field(default=30, ge=0.2, le=300, allow_inf_nan=False)
    approval_ttl_seconds: int = Field(default=3600, ge=1, le=86400)
    workflow_id: str | None = None
    stage: str | None = None


class AgentOutput(StrictModel):
    result: str
    assumptions: list[str]
    uncertainties: list[str]


class Decision(StrictModel):
    decision: Literal["approve", "reject"]
    reason: str = Field(min_length=1, max_length=1000)


class BudgetLimit(StrictModel):
    limit_usd: Money


class Reconciliation(StrictModel):
    actual_usd: Money
    evidence_ref: str = Field(min_length=1, max_length=512)


class RouteCreate(StrictModel):
    id: Slug
    role: str = Field(default="*", min_length=1, max_length=64, pattern=r"^(\*|[a-z][a-z0-9_.-]*)$")
    provider: Literal["mock", "openai"]
    model: str = Field(min_length=1, max_length=64)
    complexity: int = Field(ge=1, le=3)
    input_per_million: Money
    cached_input_per_million: Money
    output_per_million: Money
    max_input_tokens: int = Field(default=16384, ge=4096, le=65536)
    max_output_tokens: int = Field(default=512, ge=64, le=16384)
    priority: int = Field(default=100, ge=0, le=1000)
    enabled: bool = False
    price_valid_until: datetime

    @model_validator(mode="after")
    def check_route(self):
        if self.provider == "mock":
            if self.model != "mock-v1" or any(
                (self.input_per_million, self.cached_input_per_million, self.output_per_million)
            ):
                raise ValueError("Mock routes must use mock-v1 at zero cost")
        elif not self.input_per_million or not self.output_per_million:
            raise ValueError("Paid models require explicit positive prices")
        if self.cached_input_per_million > self.input_per_million:
            raise ValueError("Cached input price must not exceed input price")
        if self.price_valid_until.tzinfo is None:
            raise ValueError("Price expiry must include timezone")
        return self
