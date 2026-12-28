"""Immutable versions over existing Artifact/ArtifactFile storage and fenced finalization."""

import base64
import hashlib
import uuid

from sqlalchemy import Integer, cast, func, or_, select

from app.capabilities import fingerprint
from app.errors import DomainError
from app.models import Artifact, ArtifactFile
from app.product_adapters import MEDIA
from app.product_sandbox import BUNDLE_LIMIT
from app.product_specs import ProductSpec
from app.product_validation import validate_bundle
from app.registry import audit
from app.tools import build_product


def lineage(artifact):
    return artifact.manifest.get("lineage") or {
        "product_id": str(artifact.id),
        "version": 1,
        "parent_artifact_id": None,
        "change_note": "Legacy product; no recorded parent",
    }


def parent_snapshot(session, artifact_id, simulation):
    parent = session.get(Artifact, uuid.UUID(str(artifact_id)))
    if parent is None:
        raise DomainError("parent_product_not_found", 404)
    if parent.manifest.get("simulation") is not simulation:
        raise DomainError("product_version_cohort_mismatch", 403)
    return {
        "artifact_id": str(parent.id),
        **lineage(parent),
        "manifest_hash": fingerprint(parent.manifest),
    }


def versions(session, artifact):
    product_id = lineage(artifact)["product_id"]
    return session.scalars(
        select(Artifact)
        .where(
            or_(
                Artifact.id == uuid.UUID(product_id),
                Artifact.manifest["lineage"]["product_id"].astext == product_id,
            )
        )
        .order_by(
            cast(Artifact.manifest["lineage"]["version"].astext, Integer).desc().nulls_last(),
            Artifact.created_at.desc(),
            Artifact.id.desc(),
        )
        .limit(100)
    ).all()


def store_product(session, job, outcome, context):
    from app.product_engine import receipt_integrity, validate_plan

    result, snapshot = outcome["result"], job.execution_snapshot
    content, qa = build_product(result)
    bundle = outcome.get("product_bundle")
    requested = context.get("generation") or context.get("brief", {}).get("generation")
    if (requested or result.get("generation")) and bundle is None:
        raise DomainError("product_files_missing", 422)
    files = {}
    if bundle:
        plan = bundle.get("plan")
        if not plan:
            raise DomainError("product_production_plan_required", 422)
        spec = validate_plan(plan)
        if ProductSpec.model_validate(bundle["spec"]) != spec:
            raise DomainError("product_recipe_changed", 422)
        if snapshot.get("production_plan") and snapshot["production_plan"] != plan:
            raise DomainError("product_plan_changed", 403)
        if requested:
            from app.product_engine import resolve_design

            approved = resolve_design(requested, result.get("generation"))
            if approved.model_dump(mode="json") != plan["requested"]:
                raise DomainError("product_requested_recipe_changed", 403)
        if ProductSpec.model_validate(result["generation"]) != spec:
            raise DomainError("product_result_recipe_changed", 422)
        try:
            if not 1 <= len(bundle["files"]) <= 32:
                raise ValueError("Invalid file count")
            for name, encoded in bundle["files"].items():
                if not name or len(name) > 128 or any(c in name for c in ("/", "\\", "..")):
                    raise ValueError("Invalid name")
                if len(encoded) > 11_000_000:
                    raise ValueError("Oversize")
                files[name] = base64.b64decode(encoded, validate=True)
            if sum(map(len, files.values())) > BUNDLE_LIMIT:
                raise ValueError("Oversize bundle")
        except ValueError:
            raise DomainError("invalid_product_files", 422) from None
        qa = validate_bundle(files, bundle["spec"])
        if not receipt_integrity(files, bundle["spec"], bundle.get("receipt"), plan=plan):
            raise DomainError("product_receipt_integrity_failed", 422)

    artifact_id = uuid.uuid4()
    parent = snapshot.get("product_parent")
    if parent:
        # All version writes take this transaction lock; no separate product database.
        lock_key = int.from_bytes(
            hashlib.sha256(parent["product_id"].encode()).digest()[:8], signed=True
        )
        session.execute(select(func.pg_advisory_xact_lock(lock_key)))
        current = session.get(Artifact, uuid.UUID(parent["artifact_id"]))
        if current is None or fingerprint(current.manifest) != parent["manifest_hash"]:
            raise DomainError("product_parent_changed", 409)
        if versions(session, current)[0].id != current.id:
            raise DomainError("product_version_conflict", 409)
        product_id, number = parent["product_id"], parent["version"] + 1
    else:
        product_id, number = str(artifact_id), 1
    version = {
        "product_id": product_id,
        "version": number,
        "parent_artifact_id": parent["artifact_id"] if parent else None,
        "change_note": context.get("version_note", "Generated product version")[:400],
    }
    experiment = None
    if bundle and bundle["spec"].get("design_brief"):
        from app.products import quality_from_storage

        previous = quality_from_storage(session, uuid.UUID(parent["artifact_id"])) if parent else {}

        def failures(report):
            return sorted(
                f"{name}:{key}"
                for name, item in report.get("files", {}).items()
                for key, passed in item.get("checks", {}).items()
                if not passed
            )

        old_failed, new_failed = set(failures(previous)), set(failures(qa))
        design = bundle["spec"].get("design") or {}
        experiment = {
            "selected_concept": design.get("selected_concept"),
            "unbuilt_concepts": [
                item["id"]
                for item in design.get("concepts", [])
                if item["id"] != design.get("selected_concept")
            ],
            "revision_notes": design.get("revision_notes", []),
            "parent_artifact_id": version["parent_artifact_id"],
            "technical_passed": qa["passed"],
            "failed_checks": sorted(new_failed),
            "resolved_checks": sorted(old_failed - new_failed) if parent else [],
            "regressed_checks": sorted(new_failed - old_failed) if parent else [],
            "measurement_origin": "Independent validation of generated bytes",
            "business_validation": False,
        }
    artifact = Artifact(
        id=artifact_id,
        job_id=job.id,
        workflow_id=uuid.UUID(snapshot["workflow_id"]) if snapshot.get("workflow_id") else None,
        name="product-bundle.zip" if bundle else "original-workbook.html",
        media_type="application/zip" if bundle else "text/html",
        content=content,
        qa=qa,
        manifest={
            "integration_test": bool(snapshot.get("integration_test")),
            "lineage": version,
            "provenance": result["provenance_notes"],
            "instruction_hash": snapshot["instruction_hash"],
            "simulation": (
                snapshot["route"]["provider"] == "mock" or snapshot.get("integration_test", False)
            ),
            "license": "Draft license: owner approval required before distribution",
            "title": result["title"],
            "usage_instructions": result["usage_instructions"],
            "generation": bundle["spec"] if bundle else None,
            "experiment": experiment,
            "tools": bundle["tools"] if bundle else {},
            "production": {"plan": bundle["plan"], "receipt": bundle["receipt"]}
            if bundle
            else None,
            "recipe_version": bundle["recipe_version"] if bundle else "legacy-html",
            "publication": "not_published",
        },
    )
    session.add(artifact)
    session.flush()
    for name, data in files.items():
        session.add(
            ArtifactFile(
                artifact_id=artifact.id,
                name=name,
                content=data,
                media_type=MEDIA[name.rsplit(".", 1)[-1]],
                sha256=hashlib.sha256(data).hexdigest(),
                size_bytes=len(data),
            )
        )
    result.update(
        artifact_id=str(artifact.id),
        product_id=product_id,
        product_version=number,
        parent_artifact_id=version["parent_artifact_id"],
        file_names=list(files) or [artifact.name],
        production={
            "engine_version": bundle["receipt"]["engine_version"],
            "adapters": bundle["receipt"]["adapters"],
            "technical_qa_passed": qa["passed"],
        }
        if bundle
        else {"engine_version": "legacy-html", "technical_qa_passed": qa["passed"]},
    )
    audit(
        session,
        "product.version_created",
        artifact.id,
        actor="worker",
        job_id=job.id,
        details={
            "product_id": product_id,
            "version": number,
            "parent_artifact_id": version["parent_artifact_id"],
        },
    )
    return artifact
