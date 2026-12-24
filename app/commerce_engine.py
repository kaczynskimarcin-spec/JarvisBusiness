"""Immutable commercial drafts and explicit, bounded manual publication authorizations."""

import hashlib
import io
import json
import uuid
import zipfile
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import PurePosixPath

from sqlalchemy import func, select

from app.capabilities import fingerprint, load_config
from app.commerce_adapters import catalog, get_adapter
from app.commerce_contracts import FeeProfile
from app.commerce_pricing import price_platform
from app.errors import DomainError
from app.models import Approval, ArtifactFile, CommerceOffer, CommercePublication, SourceObservation
from app.product_storage import lineage
from app.products import acceptance_digest, get_artifact, stored_files
from app.registry import audit
from app.team_memory import remember


def get_offer(session, offer_id, *, lock=False):
    query = select(CommerceOffer).where(CommerceOffer.id == offer_id)
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise DomainError("commerce_offer_not_found", 404)
    return row


def artifact_snapshot(session, artifact):
    files = [
        {
            "id": str(row.id),
            "name": row.name,
            "sha256": row.sha256,
            "size_bytes": row.size_bytes,
            "media_type": row.media_type,
        }
        for row in stored_files(session, artifact.id, metadata_only=True)
    ]
    return {
        "artifact_id": str(artifact.id),
        "manifest_hash": fingerprint(artifact.manifest),
        "legacy_hash": hashlib.sha256(artifact.content.encode()).hexdigest(),
        "files": files,
    }


def select_platforms(request, facts, now):
    config = load_config("commerce_platforms.json")
    ranked = []
    for platform in dict.fromkeys(request.platforms):
        adapter = get_adapter(platform)
        spec = config["platforms"][platform]
        if request.category not in spec["categories"]:
            continue
        pricing = price_platform(request.pricing, platform, now)
        package = adapter.prepare(facts, pricing)
        hard_blockers = [
            b
            for b in package["blockers"]
            if b
            in {
                "too_many_delivery_files",
                "delivery_file_exceeds_platform_limit",
            }
        ]
        score = (50 if pricing["selected_price"] else 0) + (20 if not hard_blockers else 0)
        profile = pricing.get("fee_profile", {})
        no_listing_fee_reference = spec["fee_reference"].get("no_listing_fee_reference", False)
        ranked.append(
            {
                "platform": platform,
                "priority": score,
                "pricing": pricing,
                "package": package,
                "upfront_cost": profile.get("upfront_fee"),
                "no_listing_fee_reference": no_listing_fee_reference,
                "selection_basis": "category_compatibility_cost_constraints_not_sales_forecast",
                "distribution_evidence": "not_established",
                "connector_status": spec["connector_status"],
            }
        )
    if not ranked:
        raise DomainError("commerce_no_compatible_platform", 422)
    ranked.sort(
        key=lambda item: (
            -item["priority"],
            Decimal(item["upfront_cost"])
            if item["upfront_cost"] is not None
            else Decimal("0")
            if item["no_listing_fee_reference"]
            else Decimal("Infinity"),
            item["platform"],
        )
    )
    return ranked


def create_offer(session, request, key):
    request_hash = fingerprint(request.model_dump(mode="json"))
    lock = int.from_bytes(
        hashlib.sha256(("commerce-key:" + key).encode()).digest()[:8], signed=True
    )
    session.execute(select(func.pg_advisory_xact_lock(lock)))
    existing = session.scalar(select(CommerceOffer).where(CommerceOffer.idempotency_key == key))
    if existing:
        if existing.request_hash != request_hash:
            raise DomainError("idempotency_conflict")
        return existing
    artifact = get_artifact(session, request.artifact_id)
    product_id = lineage(artifact)["product_id"]
    lock = int.from_bytes(
        hashlib.sha256(("commerce-product:" + product_id).encode()).digest()[:8], signed=True
    )
    session.execute(select(func.pg_advisory_xact_lock(lock)))
    source_ids = [str(value) for value in request.evidence_ids]
    sources = session.scalars(
        select(SourceObservation).where(
            SourceObservation.id.in_(request.evidence_ids),
            SourceObservation.expires_at > func.now(),
        )
    ).all()
    if len({str(row.id) for row in sources}) != len(set(source_ids)):
        raise DomainError("commerce_evidence_missing_or_expired", 422)
    artifact_state = artifact_snapshot(session, artifact)
    facts = {
        "title": request.title,
        "customer": request.customer,
        "use_case": request.use_case,
        "category": request.category,
        "license_text": request.license_text,
        "language": request.language,
        "rights_note": request.rights_note,
        "ai_disclosure": request.ai_disclosure,
        "keywords": list(dict.fromkeys(request.keywords)),
        "files": artifact_state["files"],
        "evidence_ids": source_ids,
    }
    if not facts["files"]:
        facts["files"] = [
            {
                "name": artifact.name,
                "size_bytes": len(artifact.content.encode()),
                "sha256": artifact_state["legacy_hash"],
                "media_type": artifact.media_type,
            }
        ]
    now = session.scalar(select(func.now()))
    ranking = select_platforms(request, facts, now)
    chosen = ranking[0]
    latest = session.scalar(
        select(CommerceOffer)
        .where(
            CommerceOffer.product_id == product_id,
            CommerceOffer.platform == chosen["platform"],
        )
        .order_by(CommerceOffer.version.desc())
        .limit(1)
    )
    if (str(latest.id) if latest else None) != (
        str(request.previous_offer_id) if request.previous_offer_id else None
    ):
        raise DomainError("commerce_previous_version_required")
    snapshot = {
        "schema": "commerce-offer-v1",
        "facts": facts,
        "artifact": artifact_state,
        "simulation": artifact.manifest.get("simulation", True),
        "pricing": chosen["pricing"],
        "package": chosen["package"],
        "platform_ranking": [
            {
                k: row[k]
                for k in (
                    "platform",
                    "priority",
                    "selection_basis",
                    "upfront_cost",
                    "distribution_evidence",
                )
            }
            for row in ranking
        ],
        "policy_hash": fingerprint(load_config("commerce_platforms.json")),
        "platform_policy": load_config("commerce_platforms.json")["platforms"][chosen["platform"]],
    }
    offer = CommerceOffer(
        id=uuid.uuid4(),
        artifact_id=artifact.id,
        product_id=product_id,
        previous_id=latest.id if latest else None,
        version=latest.version + 1 if latest else 1,
        platform=chosen["platform"],
        idempotency_key=key,
        request_hash=request_hash,
        snapshot_hash=fingerprint(snapshot),
        snapshot=snapshot,
        coordination={},
    )
    session.add(offer)
    session.flush()
    remember(
        session,
        f"commerce:offer:{offer.id}",
        "plan",
        {
            "summary": "Commercial draft and conditional native-currency price proposal",
            "commerce_offer_id": str(offer.id),
            "artifact_id": str(artifact.id),
            "platform": offer.platform,
            "record_state": "hypothesis",
            "verification": "host_draft_not_published",
            "snapshot_hash": offer.snapshot_hash,
        },
        simulation=snapshot["simulation"],
    )
    audit(session, "commerce.offer_created", offer.id)
    return offer


def validate_current_offer(session, offer):
    if fingerprint(offer.snapshot) != offer.snapshot_hash:
        raise DomainError("commerce_snapshot_changed")
    latest = session.scalar(
        select(CommerceOffer.id)
        .where(
            CommerceOffer.product_id == offer.product_id,
            CommerceOffer.platform == offer.platform,
        )
        .order_by(CommerceOffer.version.desc())
        .limit(1)
    )
    if latest != offer.id:
        raise DomainError("commerce_offer_superseded")
    artifact = get_artifact(session, offer.artifact_id)
    if artifact_snapshot(session, artifact) != offer.snapshot["artifact"]:
        raise DomainError("commerce_artifact_changed")
    return artifact


def publication_checks(session, offer, *, withdrawal=False):
    from app.commerce_coordination import independent_decisions

    if withdrawal:
        if fingerprint(offer.snapshot) != offer.snapshot_hash or offer.snapshot["simulation"]:
            raise DomainError("commerce_withdrawal_scope_invalid", 403)
        if not offer.snapshot["pricing"].get("fee_profile"):
            raise DomainError("commerce_withdraw_using_original_priced_offer")
        return FeeProfile.model_validate(offer.snapshot["pricing"]["fee_profile"])
    artifact = validate_current_offer(session, offer)
    if offer.snapshot["simulation"]:
        raise DomainError("commerce_mock_publication_forbidden", 403)
    now = session.scalar(select(func.now()))
    if not catalog(now)["policy_reference_current"]:
        raise DomainError("commerce_platform_policy_expired")
    if offer.snapshot["policy_hash"] != fingerprint(load_config("commerce_platforms.json")):
        raise DomainError("commerce_platform_policy_changed")
    pricing = offer.snapshot["pricing"]
    if pricing["status"] != "proposal":
        raise DomainError("commerce_supported_price_required")
    profile = FeeProfile.model_validate(pricing["fee_profile"])
    if profile.checked_at > now or profile.valid_until <= now:
        raise DomainError("commerce_fee_profile_expired")
    if any(
        code in offer.snapshot["package"]["blockers"]
        for code in (
            "too_many_delivery_files",
            "delivery_file_exceeds_platform_limit",
        )
    ):
        raise DomainError("commerce_delivery_not_supported")
    digest = acceptance_digest(session, artifact)
    acceptance = session.scalar(
        select(Approval)
        .where(
            Approval.kind == "product_acceptance",
            Approval.status == "approved",
            Approval.payload["artifact_id"].astext == str(artifact.id),
            Approval.payload["digest"].astext == digest,
        )
        .limit(1)
    )
    if not acceptance:
        raise DomainError("commerce_product_acceptance_required")
    if not independent_decisions(session, offer, require_real=True):
        raise DomainError("commerce_independent_real_decisions_required")
    return profile


def request_publication(session, offer, request, key):
    # Caller holds the offer lock. Approval is bound to this immutable revision and cap.
    existing = session.scalars(
        select(CommercePublication).where(
            CommercePublication.offer_id == offer.id,
        )
    ).all()
    request_hash = fingerprint(request.model_dump(mode="json"))
    for row in existing:
        if row.intent.get("idempotency_key") == key:
            if row.intent["request_hash"] != request_hash:
                raise DomainError("idempotency_conflict")
            return row
    profile = publication_checks(session, offer, withdrawal=request.action == "withdraw")
    target = None
    if request.target_publication_id:
        target = session.get(CommercePublication, request.target_publication_id)
        target_offer = get_offer(session, target.offer_id) if target else None
        if (
            not target
            or target.status != "owner_reported_live"
            or not target.receipt
            or target_offer.product_id != offer.product_id
            or target_offer.platform != offer.platform
            or target.intent["account_reference"] != request.account_reference
        ):
            raise DomainError("commerce_publication_target_mismatch")
    required = (
        Decimal("0")
        if request.action == "withdraw"
        else (profile.upfront_fee + profile.allocated_subscription_cost)
    )
    if request.maximum_manual_spend < required:
        raise DomainError("commerce_manual_spend_cap_too_low", 422)
    if len(existing) >= 20:
        raise DomainError("commerce_publication_intent_limit")
    publication_id = uuid.uuid4()
    intent = {
        **request.model_dump(mode="json"),
        "publication_id": str(publication_id),
        "offer_id": str(offer.id),
        "offer_hash": offer.snapshot_hash,
        "currency": profile.currency,
        "request_hash": request_hash,
        "idempotency_key": key,
        "scope": "owner_manual_action_only",
        "automated_spend_authorized": False,
        "system_budget_reserved": False,
        "target_product_id": target.receipt["external_product_id"] if target else None,
    }
    from app.campaign_policy import manual_quote

    quote = manual_quote(session, offer, profile.currency, request.maximum_manual_spend)
    if quote:
        intent["campaign_budget"] = quote
    approval = Approval(
        id=uuid.uuid4(),
        kind="commerce_publication",
        payload=intent,
        expires_at=session.scalar(select(func.now()))
        + timedelta(seconds=request.expires_in_seconds),
    )
    if quote:
        approval.expires_at = min(
            approval.expires_at, datetime.fromisoformat(quote["campaign"]["deadline"])
        )
    session.add(approval)
    session.flush()
    publication = CommercePublication(
        id=publication_id,
        offer_id=offer.id,
        approval_id=approval.id,
        status="awaiting_approval",
        intent=intent,
    )
    session.add(publication)
    audit(session, "commerce.publication_requested", publication_id)
    return publication


def apply_publication_approval(session, approval):
    publication = session.scalar(
        select(CommercePublication)
        .where(
            CommercePublication.approval_id == approval.id,
        )
        .with_for_update()
    )
    if publication is None or publication.status != "awaiting_approval":
        raise DomainError("commerce_publication_not_awaiting_approval")
    offer = get_offer(session, publication.offer_id)
    if (
        publication.intent != approval.payload
        or offer.snapshot_hash != approval.payload["offer_hash"]
    ):
        raise DomainError("commerce_publication_scope_changed")
    if approval.status == "approved":
        publication_checks(session, offer, withdrawal=publication.intent["action"] == "withdraw")
        from app.campaign_policy import reserve_manual

        reserve_manual(session, publication)
    publication.status = {
        "approved": "approved_manual",
        "rejected": "rejected",
        "expired": "expired",
    }[approval.status]


def authorized_publication(session, publication):
    approval = session.get(Approval, publication.approval_id)
    if (
        publication.status != "approved_manual"
        or not approval
        or approval.status != "approved"
        or approval.expires_at <= session.scalar(select(func.now()))
        or approval.payload != publication.intent
    ):
        raise DomainError("commerce_publication_not_authorized", 403)
    offer = get_offer(session, publication.offer_id)
    publication_checks(session, offer, withdrawal=publication.intent["action"] == "withdraw")
    if publication.intent.get("campaign_budget"):
        from app.campaign_policy import check_scope, portfolio

        expected = publication.intent["campaign_budget"]["campaign"]
        check_scope(session, portfolio(session, expected["id"]), expected)
    return offer


def record_publication(session, publication, request):
    data = request.model_dump(mode="json")
    if publication.receipt is not None:
        if publication.receipt != data:
            raise DomainError("commerce_publication_receipt_conflict")
        return publication
    if publication.status != "approved_manual":
        raise DomainError("commerce_publication_not_authorized", 403)
    offer = get_offer(session, publication.offer_id)
    approval = session.get(Approval, publication.approval_id)
    if (
        not approval
        or approval.status != "approved"
        or approval.payload != publication.intent
        or offer.snapshot_hash != publication.intent["offer_hash"]
        or request.executed_at > session.scalar(select(func.now()))
        or not approval.decided_at
        or request.executed_at < approval.decided_at
        or request.executed_at > approval.expires_at
    ):
        raise DomainError("commerce_action_outside_approved_window", 403)
    if (
        publication.intent["target_product_id"]
        and request.external_product_id != publication.intent["target_product_id"]
    ):
        raise DomainError("commerce_external_product_changed")
    if not get_adapter(offer.platform).accepts_receipt_url(str(request.url)):
        raise DomainError("commerce_external_origin_not_supported", 422)
    from app.campaign_policy import settle_manual

    if request.actual_manual_spend > Decimal(publication.intent["maximum_manual_spend"]):
        audit(session, "commerce.manual_approval_exceeded", publication.id)
    settle_manual(session, publication, request.actual_manual_spend)
    publication.receipt = data
    publication.status = (
        "owner_reported_withdrawn"
        if publication.intent["action"] == "withdraw"
        else "owner_reported_live"
    )
    if publication.intent.get("target_publication_id"):
        target = session.scalar(
            select(CommercePublication)
            .where(
                CommercePublication.id == uuid.UUID(publication.intent["target_publication_id"]),
            )
            .with_for_update()
        )
        target.status = (
            "owner_reported_withdrawn"
            if publication.intent["action"] == "withdraw"
            else "owner_reported_superseded"
        )
    remember(
        session,
        f"commerce:publication:{publication.id}",
        "experience",
        {
            "summary": "Owner reported a manual marketplace action; not independently verified",
            "commerce_publication_id": str(publication.id),
            "commerce_offer_id": str(offer.id),
            "record_state": "hypothesis",
            "verification": "owner_attested_manual_action",
        },
    )
    audit(session, "commerce.publication_reported", publication.id)
    return publication


def reconcile_manual_spend(session, publication, request):
    data = {"manual_reconciliation": request.model_dump(mode="json")}
    if publication.receipt is not None:
        if publication.receipt != data:
            raise DomainError("commerce_publication_receipt_conflict", 409)
        return publication
    if publication.status != "approved_manual":
        raise DomainError("commerce_publication_not_authorized", 403)
    from app.campaign_policy import settle_manual

    settle_manual(session, publication, request.actual_manual_spend)
    publication.receipt = data
    publication.status = "owner_reported_" + request.outcome
    audit(session, "commerce.manual_action_reconciled", publication.id)
    return publication


def export_package(session, offer, *, publication=None):
    if not publication or publication.intent["action"] != "withdraw":
        validate_current_offer(session, offer)
    if publication:
        authorized_publication(session, publication)
    files = {
        "listing.json": json.dumps(offer.snapshot["package"], indent=2).encode(),
        "pricing.json": json.dumps(offer.snapshot["pricing"], indent=2).encode(),
        "license.txt": offer.snapshot["facts"]["license_text"].encode(),
    }
    facts = offer.snapshot["facts"]
    text = offer.snapshot["package"]["fields"]["description"]
    files["listing.md"] = ("# " + facts["title"] + "\n\n" + text).encode()
    files["marketing.md"] = (
        "# English launch copy — draft\n\n"
        + facts["title"]
        + "\n\n"
        + facts["use_case"]
        + "\n\nFor: "
        + facts["customer"]
        + "\nDigital download; no physical item.\n\n"
        + "Keywords: "
        + ", ".join(facts["keywords"])
        + "\n\nNo verified demand, sales or performance claims are supplied.\n"
    ).encode()
    files["README.txt"] = (
        "Owner manual publication package only. "
        "No account is connected; no remote action occurred.\n"
        + (
            "Owner approval: " + str(publication.approval_id)
            if publication
            else "DRAFT: publication and spending are not authorized."
        )
        + "\nReview platform-specific blockers, images, taxonomy, taxes and consumer terms.\n"
        + "No advertising purchase, automatic budget reservation or marketplace authentication.\n"
        + "Review renewals and ads; no recurring charge is approved by this package.\n"
    ).encode()
    if publication:
        files["publication-intent.json"] = json.dumps(
            {
                "approval_id": str(publication.approval_id),
                "intent": publication.intent,
            },
            indent=2,
        ).encode()
    marketing_id = offer.coordination.get("jobs", {}).get("marketing")
    if marketing_id:
        from app.models import Job

        marketing = session.get(Job, uuid.UUID(marketing_id))
        if marketing and marketing.status == "succeeded":
            files["analysis/marketing-agent.json"] = json.dumps(
                {
                    "status": "proposal_not_applied_to_immutable_listing",
                    "job_id": str(marketing.id),
                    "result": marketing.result,
                    "simulation": marketing.execution_snapshot["route"]["provider"] == "mock",
                },
                indent=2,
            ).encode()
    metadata = stored_files(session, offer.artifact_id, metadata_only=True)
    cap = load_config("commerce_platforms.json")["max_export_bytes"]
    if sum(row.size_bytes for row in metadata) + sum(len(value) for value in files.values()) > cap:
        raise DomainError("commerce_export_too_large", 422)
    rows = session.scalars(
        select(ArtifactFile).where(ArtifactFile.artifact_id == offer.artifact_id)
    ).all()
    if not rows:
        artifact = get_artifact(session, offer.artifact_id)
        if len(artifact.content.encode()) + sum(len(value) for value in files.values()) > cap:
            raise DomainError("commerce_export_too_large", 422)
        files["product/legacy-product.html"] = artifact.content.encode()
    for row in rows:
        if PurePosixPath(row.name).name != row.name or "\\" in row.name or row.name in {".", ".."}:
            raise DomainError("commerce_unsafe_filename")
        if (
            len(row.content) != row.size_bytes
            or hashlib.sha256(row.content).hexdigest() != row.sha256
        ):
            raise DomainError("commerce_artifact_integrity")
        files["product/" + row.name] = row.content
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as archive:
        for name, value in sorted(files.items()):
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(entry, value)
    return output.getvalue()


def offer_context(offer):
    return {
        "offer_id": str(offer.id),
        "offer_hash": offer.snapshot_hash,
        "platform": offer.platform,
        "price": offer.snapshot["pricing"]["selected_price"],
        "currency": offer.snapshot["pricing"]["currency"],
        "financial_status": offer.snapshot["pricing"]["status"],
        "connector_status": "not_connected_manual_package_only",
        "publication": "requires_owner_action_and_authorization",
        "not_sales_forecast": True,
    }


def commerce_summary(session, *, simulation=False):
    offers = session.scalars(
        select(CommerceOffer)
        .where(
            CommerceOffer.snapshot["simulation"].as_boolean() == simulation,
        )
        .order_by(CommerceOffer.created_at.desc())
        .limit(6)
    ).all()
    return {
        "offers": [offer_context(offer) for offer in offers],
        "cohort": "simulation" if simulation else "real_artifacts_hypotheses",
        "canonical_results": "source_observations.commerce_outcome",
        "sample_limit": 6,
    }
