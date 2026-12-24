"""Owner-attested business observations stored once in the existing source registry."""

import hashlib
import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from app.errors import DomainError
from app.models import Job, LearningProposal, SharedExperience, SourceObservation
from app.registry import audit


def record_outcome(session, proposal_id, request):
    proposal = session.scalar(
        select(LearningProposal).where(LearningProposal.id == proposal_id).with_for_update()
    )
    change = (
        session.scalar(
            select(SharedExperience)
            .where(SharedExperience.id == proposal_id, SharedExperience.kind == "improvement")
            .with_for_update()
        )
        if not proposal
        else None
    )
    if (
        not proposal
        and not change
        or proposal
        and not proposal.evaluation.get("baseline_prompt_id")
    ):
        raise DomainError("evaluation_not_started")
    job = session.get(Job, request.job_id)
    expected = (
        (
            proposal.evaluation["baseline_prompt_id"]
            if request.variant == "baseline"
            else str(proposal.prompt_id)
        )
        if proposal
        else None
    )
    if (
        not job
        or job.status != "succeeded"
        or job.agent_id != (proposal.agent_id if proposal else change.content["target"])
        or proposal
        and job.execution_snapshot.get("prompt_id") != expected
        or change
        and job.execution_snapshot.get("change_pilot")
        != {"id": str(change.id), "variant": request.variant}
        or job.execution_snapshot["route"]["provider"] == "mock"
    ):
        raise DomainError("real_outcome_prompt_attribution_required", 422)
    now = session.scalar(select(func.now()))
    if request.period_end > now:
        raise DomainError("future_business_outcome", 422)
    subject_id = proposal.id if proposal else change.id
    data = {
        "schema": "v1",
        "proposal_id": str(subject_id),
        **request.model_dump(
            mode="json", exclude={"commerce_source_id"} if not request.commerce_source_id else set()
        ),
    }
    if change and (
        change.content.get("evaluation", {}).get("finalized") or not request.commerce_source_id
    ):
        raise DomainError("unfinalized_canonical_commerce_experiment_required")
    if request.commerce_source_id:
        source = session.scalar(
            select(SourceObservation)
            .where(SourceObservation.id == request.commerce_source_id)
            .with_for_update()
        )
        commerce = source.provenance.get("commerce_outcome", {}) if source else {}
        trace = source.provenance.get("commerce_attribution", {}) if source else {}
        expected_values = {
            "platform": request.platform,
            "period_start": request.period_start.isoformat(),
            "period_end": request.period_end.isoformat(),
            "currency": request.currency,
            "sales": request.sales,
            "views": request.views,
        }
        if (
            not commerce
            or any(commerce.get(key) != value for key, value in expected_values.items())
            or job.id not in {uuid.UUID(item["job_id"]) for item in trace.get("decisions", [])}
            or request.product != commerce.get("product_id")
        ):
            raise DomainError("commerce_experiment_attribution_mismatch")
        if (
            Decimal(commerce["revenue"]) != request.revenue
            or Decimal(commerce["refunds"]) != request.refunds
            or Decimal(commerce["fees"]) + Decimal(commerce["other_cost"]) != request.cost
        ):
            raise DomainError("commerce_experiment_metrics_mismatch")
        existing_data = source.provenance.get("learning_outcome")
        if existing_data and existing_data != data:
            raise DomainError("commerce_report_already_assigned")
        if existing_data == data:
            return source
        if proposal and (
            proposal.evaluation.get("status") in {"reviewed", "failed"}
            or proposal.evaluation.get("business_deadline")
            and now > datetime.fromisoformat(proposal.evaluation["business_deadline"])
        ):
            raise DomainError("evaluation_finalized_or_expired")
        outcome = SourceObservation.provenance["learning_outcome"]
        if session.scalar(
            select(SourceObservation.id)
            .where(
                outcome["proposal_id"].astext == str(subject_id),
                outcome["experiment"].astext == request.experiment,
                outcome["variant"].astext == request.variant,
            )
            .limit(1)
        ):
            raise DomainError("business_observation_conflict")
        source.provenance = {**source.provenance, "learning_outcome": data}
        if proposal and proposal.evaluation.get("status") == "waiting_business":
            proposal.evaluation = {**proposal.evaluation, "status": "running"}
        audit(
            session,
            "learning.commerce_experiment_linked",
            source.id,
            details={"proposal_id": str(subject_id)},
        )
        return source
    fingerprint = hashlib.sha256(
        f"learning-outcome:{subject_id}:{request.experiment}:{request.variant}".encode()
    ).hexdigest()
    existing = session.scalar(
        select(SourceObservation).where(SourceObservation.fingerprint == fingerprint)
    )
    if existing:
        if existing.provenance["learning_outcome"] != data:
            raise DomainError("business_observation_conflict", 409)
        return existing
    if proposal.evaluation.get("business_deadline") and now > datetime.fromisoformat(
        proposal.evaluation["business_deadline"]
    ):
        raise DomainError("business_observation_deadline", 409)
    if proposal.evaluation.get("status") in {"reviewed", "failed"}:
        raise DomainError("evaluation_finalized_new_version_required", 409)
    # Immutable experiment/variant snapshots: a repeat must contain exactly the same observation.
    session.execute(
        insert(SourceObservation)
        .values(
            id=uuid.uuid4(),
            fingerprint=fingerprint,
            niche=request.product,
            url=str(request.source_url),
            title=f"Owner observation: {request.experiment}",
            excerpt="Owner-attested business observation; structured metrics in provenance.",
            evidence_type="owner_sales",
            reliability="medium",
            provenance={
                "learning_outcome": data,
                "verification": "owner_attested",
                "limitations": "Not independently verified by a platform connector",
            },
            expires_at=now + timedelta(days=3650),
        )
        .on_conflict_do_nothing(index_elements=[SourceObservation.fingerprint])
    )
    row = session.scalar(
        select(SourceObservation).where(SourceObservation.fingerprint == fingerprint)
    )
    if row.provenance["learning_outcome"] != data:
        raise DomainError("business_observation_conflict", 409)
    if proposal.evaluation.get("status") == "waiting_business":
        proposal.evaluation = {**proposal.evaluation, "status": "running"}
    audit(session, "learning.business_observed", row.id, details={"proposal_id": str(proposal.id)})
    return row


def business_comparison(session, proposal, policy):
    metric = policy.get("business_metric", "not_required")
    if metric == "not_required":
        return {"status": "not_required", "passed": True, "causal_uplift": False}
    rows = session.scalars(
        select(SourceObservation)
        .where(
            SourceObservation.evidence_type == "owner_sales",
            SourceObservation.provenance["learning_outcome"]["proposal_id"].astext
            == str(proposal.id),
            SourceObservation.provenance["learning_outcome"]["schema"].astext == "v1",
        )
        .order_by(SourceObservation.id)
        .limit(101)
    ).all()
    if len(rows) > 100:
        return {"status": "too_many_observations", "passed": False}
    experiments = {}
    for row in rows:
        data = row.provenance["learning_outcome"]
        experiments.setdefault(data["experiment"], {})[data["variant"]] = (row, data)
    measured = []
    for experiment, variants in experiments.items():
        if set(variants) != {"baseline", "candidate"}:
            return {"status": "unpaired_business_observations", "passed": False}
        baseline, candidate = [variants[label][1] for label in ("baseline", "candidate")]
        comparable = ("product", "platform", "currency", "period_start", "period_end")
        if any(baseline[key] != candidate[key] for key in comparable):
            return {"status": "incomparable_business_observations", "passed": False}
        if metric == "profit_per_sale" and baseline["currency"] != policy.get("business_currency"):
            return {"status": "business_currency_mismatch", "passed": False}
        if min(baseline["sales"], candidate["sales"]) < policy.get("min_business_sales", 1):
            return {"status": "insufficient_business_sample", "passed": False}

        def value(data):
            if metric == "conversion":
                return Decimal(data["sales"]) / data["views"] if data["views"] else None
            return (
                (
                    (Decimal(data["revenue"]) - Decimal(data["cost"]) - Decimal(data["refunds"]))
                    / data["sales"]
                )
                if data["sales"]
                else None
            )

        left, right = value(baseline), value(candidate)
        if left is None or right is None:
            return {"status": "insufficient_business_sample", "passed": False}
        gain = right - left
        measured.append(
            {
                "experiment": experiment,
                "currency": baseline["currency"],
                "baseline": str(left),
                "candidate": str(right),
                "gain": str(gain),
                "source_ids": [str(variants[v][0].id) for v in ("baseline", "candidate")],
            }
        )
    passed = bool(measured) and all(
        Decimal(item["gain"]) >= Decimal(str(policy.get("min_business_gain", 0)))
        for item in measured
    )
    return {
        "status": "observed" if measured else "no_business_data",
        "passed": passed,
        "metric": metric,
        "observations": measured,
        "verification": "owner_attested",
        "causal_uplift": False,
    }
