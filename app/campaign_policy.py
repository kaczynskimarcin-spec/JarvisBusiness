"""Campaign admission over ResearchPortfolio, Approval and existing budget accounts."""

import json
import uuid
from decimal import Decimal
from typing import Literal

from pydantic import Field, model_serializer, model_validator
from sqlalchemy import func, select

from app.agent_schemas import Money, StrictModel
from app.budget import ensure_account, money
from app.capabilities import fingerprint
from app.errors import DomainError
from app.models import Approval, BudgetAccount, Job, ResearchPortfolio, Workflow
from app.registry import audit


class CampaignExecution(StrictModel):
    provider: Literal["mock", "openai"] = "mock"
    max_cost_usd: Money = Decimal("0")
    max_job_cost_usd: Money = Decimal("0")
    max_jobs: int = Field(default=240, ge=1, le=500)
    # Conservative owner-attested conversion quotes, frozen in campaign approval.
    manual_spend_rates_usd: dict[Literal["USD", "EUR", "PLN", "GBP"], Money] = Field(
        default_factory=lambda: {"USD": Decimal("1")}
    )
    autonomous: bool = False
    max_recovery_attempts: int = Field(default=0, ge=0, le=1)

    @model_serializer(mode="wrap")
    def serialize_scope(self, handler):
        value = handler(self)
        if not self.autonomous:
            value.pop("autonomous", None)
            value.pop("max_recovery_attempts", None)
        return value

    @model_validator(mode="after")
    def bounded(self):
        if not self.autonomous and self.max_recovery_attempts:
            raise ValueError("Recovery requires an explicitly autonomous campaign")
        if self.provider == "mock" and (self.max_cost_usd or self.max_job_cost_usd):
            raise ValueError("Mock campaigns have a zero spending limit")
        if self.provider == "openai" and not (0 < self.max_job_cost_usd <= self.max_cost_usd):
            raise ValueError("Real campaigns need positive bounded job and campaign limits")
        if any(not 0 < rate <= 100 for rate in self.manual_spend_rates_usd.values()):
            raise ValueError("Supported currency conversion rates must be in (0, 100]")
        if self.manual_spend_rates_usd.get("USD", Decimal("1")) != Decimal("1"):
            raise ValueError("USD conversion must equal one")
        return self


def portfolio(session, campaign_id, *, lock=False):
    query = select(ResearchPortfolio).where(ResearchPortfolio.id == uuid.UUID(str(campaign_id)))
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise DomainError("campaign_not_found", 404)
    return row


def policy(row):
    # Existing portfolios remain Mock/0; never infer a paid grant from old metadata.
    return CampaignExecution.model_validate(row.state.get("execution", {}))


def scope(row):
    value = {
        "id": str(row.id),
        "policy_hash": fingerprint(policy(row).model_dump(mode="json")),
        "deadline": row.deadline.isoformat(),
    }
    if row.state.get("private_pilot_plan_hash"):
        value["plan_hash"] = row.state["private_pilot_plan_hash"]
    elif row.state.get("experiment_plan_hash"):
        if fingerprint(row.state.get("experiment_plan", {})) != row.state["experiment_plan_hash"]:
            raise DomainError("campaign_experiment_plan_changed", 403)
        value["plan_hash"] = row.state["experiment_plan_hash"]
    return value


def request_activation(session, row, *, actor="owner"):
    if policy(row).provider == "mock":
        raise DomainError("mock_campaign_needs_no_paid_activation", 422)
    now = session.scalar(select(func.now()))
    if row.deadline <= now or row.status in {"stopped", "expired"}:
        raise DomainError("campaign_not_active", 403)
    payload = {
        **scope(row),
        "execution": policy(row).model_dump(mode="json"),
        "scope": "bounded_campaign_only_no_publication_or_policy_changes",
    }
    if policy(row).autonomous:
        payload.update(
            title=row.title,
            goal=row.state.get("request", {}).get("objective", ""),
            workflow_id=next(
                (link["workflow_id"] for link in row.state.get("analysis_workflows", [])), None
            ),
            constraints=[
                "Autonomiczne zadania, prywatna produkcja i poprawki w limicie kampanii.",
                "Bez publikacji, zakupów, reklam i aktywacji zmian systemu.",
                "Najwyżej jedna naprawcza próba zadania po znanym błędzie i rozliczeniu kosztu.",
            ],
        )
        payload["autonomy"] = {
            "scope": "agents_private_production_quality_revisions_and_drafts",
            "max_recovery_attempts_per_task": policy(row).max_recovery_attempts,
            "excludes": [
                "publication",
                "purchases",
                "ads",
                "policy_activation",
                "uncertain_cost_retries",
            ],
        }
    if row.state.get("private_pilot_quote"):
        payload["private_pilot_quote"] = row.state["private_pilot_quote"]
    if row.state.get("experiment_plan"):
        plan = row.state["experiment_plan"]
        payload.update(
            title=row.title,
            workflow_id=plan["workflow_id"],
            goal=plan["objective"],
            proposed_limit_pln=plan["quote"]["proposed_limit_pln"],
            fx_rate=plan["quote"]["fx_rate"],
            experiment_plan=plan,
            constraints=plan["constraints"],
            risks=plan["risks"],
        )
    if row.state.get("integration_test"):
        payload["scope"] = "integration_test_real_artifact_no_business_validation_no_publication"
        payload["integration_test"] = True
    existing = session.scalar(
        select(Approval).where(
            Approval.kind == "campaign_execution",
            Approval.payload["id"].astext == str(row.id),
            Approval.payload["policy_hash"].astext == payload["policy_hash"],
            *(Approval.payload[key].astext == value for key, value in scope(row).items()),
            Approval.status.in_(["pending", "approved"]),
            Approval.expires_at > now,
        )
    )
    if existing:
        if existing.payload != payload:
            raise DomainError("campaign_approval_scope_changed", 409)
        return existing
    approval = Approval(
        id=uuid.uuid4(), kind="campaign_execution", payload=payload, expires_at=row.deadline
    )
    session.add(approval)
    audit(session, "campaign.activation_requested", row.id, actor=actor)
    return approval


def check_scope(session, row, expected=None, *, approval_required=True):
    current = scope(row)
    if expected is not None and current != expected:
        raise DomainError("campaign_scope_changed", 403)
    now = session.scalar(select(func.now()))
    if row.deadline <= now or row.status in {"stopped", "expired", "paused"}:
        raise DomainError("campaign_not_active", 403)
    if policy(row).provider == "openai" and approval_required:
        approval = session.scalar(
            select(Approval).where(
                Approval.kind == "campaign_execution",
                Approval.status == "approved",
                Approval.payload["id"].astext == str(row.id),
                Approval.expires_at > now,
                *(Approval.payload[key].astext == value for key, value in current.items()),
            )
        )
        if not approval or any(approval.payload.get(k) != v for k, v in current.items()):
            raise DomainError("campaign_owner_approval_required", 403)
    return current


def apply_activation(session, approval):
    row = portfolio(session, approval.payload["id"], lock=True)
    if approval.status in {"rejected", "expired"}:
        row.status = "stopped" if approval.status == "rejected" else "expired"
        return
    if approval.status == "approved":
        check_scope(
            session, row, {k: approval.payload[k] for k in scope(row)}, approval_required=False
        )
        ensure_account(session, "campaign:" + str(row.id), policy(row).max_cost_usd)
        account = session.scalar(
            select(BudgetAccount)
            .where(BudgetAccount.key == "campaign:" + str(row.id))
            .with_for_update()
        )
        if account.limit_usd != policy(row).max_cost_usd:
            raise DomainError("campaign_budget_scope_changed", 409)


def for_workflow(session, workflow_id):
    row = session.get(Workflow, uuid.UUID(str(workflow_id))) if workflow_id else None
    if workflow_id and row is None:
        raise DomainError("workflow_not_found", 404)
    return row.brief.get("research_portfolio_id") if row else None


def for_offer(session, offer):
    from app.models import Artifact

    artifact = session.get(Artifact, offer.artifact_id)
    return for_workflow(session, artifact.workflow_id) if artifact else None


def resolve(session, request, explicit=None):
    from app.models import Artifact

    found = {str(explicit)} if explicit else set()
    try:
        workflow_campaign = for_workflow(session, request.workflow_id)
        if workflow_campaign:
            found.add(str(workflow_campaign))
        try:
            context = json.loads(request.text)
        except ValueError:
            context = {}
        if isinstance(context, dict):
            for name in ("artifact_id", "parent_artifact_id"):
                if context.get(name):
                    artifact = session.get(Artifact, uuid.UUID(str(context[name])))
                    linked = for_workflow(session, artifact.workflow_id) if artifact else None
                    if linked:
                        found.add(str(linked))
    except (ValueError, TypeError):
        raise DomainError("invalid_campaign_reference", 422) from None
    if len(found) > 1:
        raise DomainError("cross_campaign_input_forbidden", 403)
    return next(iter(found), None)


def admit(session, campaign_id, request):
    # Serialize counting all jobs (including waiting approvals and failed attempts).
    # No extra graph/controller: children keep their existing contracts and queue.
    row = portfolio(session, campaign_id, lock=True)
    current = check_scope(session, row)
    config = policy(row)
    if row.state.get("private_pilot_workflow_id"):
        from app.pilot_campaign import validate_request

        validate_request(session, row, request)
    if request.provider != config.provider:
        raise DomainError("campaign_provider_mismatch", 403)
    if request.max_cost_usd > config.max_job_cost_usd:
        raise DomainError("campaign_job_budget_exceeded", 403)
    jobs = session.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.execution_snapshot["campaign"]["id"].astext == str(row.id))
    )
    if jobs >= config.max_jobs:
        raise DomainError("campaign_job_limit", 403)
    ensure_account(session, "campaign:" + str(row.id), config.max_cost_usd)
    return current


def validate_job(session, job):
    expected = job.execution_snapshot.get("campaign")
    if not expected:
        if job.execution_snapshot.get("campaign_autonomy"):
            raise DomainError("campaign_owner_approval_required", 403)
        return
    row = portfolio(session, expected["id"])
    check_scope(session, row, expected)
    if job.execution_snapshot.get("campaign_autonomy"):
        if not policy(row).autonomous:
            raise DomainError("campaign_scope_changed", 403)
        snapshot = {k: v for k, v in job.execution_snapshot.items() if k != "integrity_hash"}
        if fingerprint(
            {"snapshot": snapshot, "text": job.payload["text"]}
        ) != job.execution_snapshot.get("integrity_hash"):
            raise DomainError("campaign_job_integrity_changed", 403)
    if job.execution_snapshot["route"]["provider"] != policy(row).provider:
        raise DomainError("campaign_provider_mismatch", 403)
    plan = row.state.get("experiment_plan")
    if plan:
        route = job.execution_snapshot["route"]
        if (
            route["model"] != plan["model"]
            or route["input_upper_bound"] > plan["max_input_tokens"]
            or route["max_output_tokens"] > plan["max_output_tokens"]
        ):
            raise DomainError("campaign_quoted_route_required", 403)


def autonomous_policy(session, workflow):
    campaign_id = for_workflow(session, workflow.id)
    if not campaign_id:
        return None
    row = portfolio(session, campaign_id)
    config = policy(row)
    if not config.autonomous:
        return None
    check_scope(session, row)
    return config


def paused(session, campaign_id):
    return bool(campaign_id and portfolio(session, campaign_id).status == "paused")


def view(session, row):
    config = policy(row)
    account = session.get(BudgetAccount, "campaign:" + str(row.id))
    jobs = session.scalar(
        select(func.count())
        .select_from(Job)
        .where(Job.execution_snapshot["campaign"]["id"].astext == str(row.id))
    )
    approval = session.scalar(
        select(Approval)
        .where(
            Approval.kind == "campaign_execution",
            Approval.payload["id"].astext == str(row.id),
        )
        .order_by(Approval.created_at.desc())
        .limit(1)
    )
    activation = (
        "not_required_mock"
        if config.provider == "mock"
        else (approval.status if approval else "not_requested")
    )
    if approval and approval.expires_at <= session.scalar(select(func.now())):
        activation = "expired"
    return {
        **scope(row),
        "execution": config.model_dump(mode="json"),
        "activation_status": activation,
        "activation_id": str(approval.id) if approval else None,
        "budget_limit_usd": str(account.limit_usd) if account else "0",
        "jobs_used": jobs,
        "spent_usd": str(account.spent_usd) if account else "0",
        "held_usd": str(account.held_usd) if account else "0",
        "budget_blocked": account.blocked if account else False,
    }


def manual_quote(session, offer, currency, maximum):
    campaign_id = for_offer(session, offer)
    if not campaign_id:
        return None
    row = portfolio(session, campaign_id)
    current = check_scope(session, row)
    rate = policy(row).manual_spend_rates_usd.get(currency)
    if rate is None:
        raise DomainError("campaign_manual_fx_quote_required", 403)
    return {
        "campaign": current,
        "rate_usd": str(rate),
        "reserved_usd": str(money(maximum * rate)),
        "basis": "owner_attested_conservative_rate_valid_to_campaign_deadline",
    }


def manual_account(session, quote):
    account = session.scalar(
        select(BudgetAccount)
        .where(BudgetAccount.key == "campaign:" + quote["campaign"]["id"])
        .with_for_update()
    )
    if account is None:
        raise DomainError("campaign_budget_not_configured", 403)
    return account


def reserve_manual(session, publication):
    quote = publication.intent.get("campaign_budget")
    if not quote:
        return
    check_scope(session, portfolio(session, quote["campaign"]["id"]), quote["campaign"])
    account = manual_account(session, quote)
    amount = Decimal(quote["reserved_usd"])
    if account.blocked or account.spent_usd + account.held_usd + amount > account.limit_usd:
        raise DomainError("campaign_budget_exceeded", 403)
    account.held_usd += amount
    audit(
        session,
        "campaign.manual_spend_reserved",
        publication.id,
        details={"amount_usd": str(amount)},
    )


def settle_manual(session, publication, actual):
    # Caller holds publication row. Status guards make reconciliation exactly once.
    quote = publication.intent.get("campaign_budget")
    if not quote:
        return
    account = manual_account(session, quote)
    reserved = Decimal(quote["reserved_usd"])
    amount = money(actual * Decimal(quote["rate_usd"]))
    account.held_usd -= reserved
    account.spent_usd += amount
    if amount > reserved or account.spent_usd + account.held_usd > account.limit_usd:
        account.blocked = True
    audit(
        session,
        "campaign.manual_spend_settled",
        publication.id,
        details={"amount_usd": str(amount), "approval_exceeded": amount > reserved},
    )
