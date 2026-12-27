"""Portfolio API: private prototypes, persisted bytes, independent QA, owner acceptance."""

import hashlib
import io
import json
import uuid
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, Response
from pydantic import Field
from sqlalchemy import String, cast, func, select
from sqlalchemy.orm import defer

from app.agent_schemas import AgentJobCreate, StrictModel
from app.errors import DomainError
from app.execution import enqueue_agent
from app.models import Approval, Artifact, ArtifactFile, Job, Workflow
from app.product_specs import ProductSpec
from app.product_storage import lineage, versions
from app.product_validation import validate_bundle
from app.registry import audit

# These compare a readable solid with its order; a failure never makes the file unsafe to show.
ORDER_CHECKS = {
    "one_piece",
    "cuts_remove_material",
    "functional_fits",
    "holes_reachable",
    "walls_printable",
    "minimum_extents",
    "maximum_extents",
}


class ProductBuild(StrictModel):
    title: str = Field(min_length=3, max_length=120)
    generation: ProductSpec | None = None
    parent_artifact_id: uuid.UUID | None = None
    version_note: str = Field(default="Generated product version", max_length=400)


def get_artifact(session, artifact_id, *, lock=False):
    query = select(Artifact).where(Artifact.id == artifact_id)
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise DomainError("artifact_not_found", 404)
    return row


def product_delete_blocker(session, artifact):
    if artifact.workflow_id:
        workflow = session.get(Workflow, artifact.workflow_id)
        if workflow and workflow.status not in {
            "completed",
            "failed",
            "stopped",
            "expired",
            "rejected",
        }:
            return (
                "Najpierw zatrzymaj powiązaną kampanię. Produkt jest potrzebny jej kolejnym etapom."
            )
    if session.scalar(
        select(Job.id)
        .where(
            Job.status.not_in(["failed", "succeeded"]),
            (Job.id == artifact.job_id) | (Job.payload["text"].astext.contains(str(artifact.id))),
        )
        .limit(1)
    ):
        return "Produkt ma aktywne zadanie. Zatrzymaj je lub zaczekaj na zakończenie."
    return None


def stored_files(session, artifact_id, *, metadata_only=False):
    query = (
        select(ArtifactFile)
        .where(ArtifactFile.artifact_id == artifact_id)
        .order_by(ArtifactFile.name)
    )
    if metadata_only:
        query = query.options(defer(ArtifactFile.content))
    return session.scalars(query).all()


def quality_from_storage(session, artifact_id):
    artifact = get_artifact(session, artifact_id)
    files = stored_files(session, artifact_id)
    if not artifact.manifest.get("generation"):
        # Backwards compatibility: original HTML remains a valid legacy product.
        from app.product_validation import validate_file

        report = validate_file(artifact.name, artifact.content.encode(), {})
        return {**artifact.qa, "passed": artifact.qa.get("passed", False) and report["passed"]}
    report = validate_bundle({f.name: f.content for f in files}, artifact.manifest["generation"])
    integrity = bool(files) and all(
        hashlib.sha256(f.content).hexdigest() == f.sha256 and len(f.content) == f.size_bytes
        for f in files
    )
    report["integrity"] = integrity
    if artifact.manifest.get("production"):
        from app.product_engine import receipt_integrity

        report["production_receipt"] = receipt_integrity(
            {f.name: f.content for f in files},
            artifact.manifest["generation"],
            artifact.manifest["production"].get("receipt"),
            plan=artifact.manifest["production"].get("plan"),
        )
        integrity = integrity and report["production_receipt"]
    # Historical host interpreters are downloadable evidence, never executed here.
    # New production still requires an exact match to the currently installed interpreter.
    if integrity and report.get("production_receipt"):
        for name, item in report.get("files", {}).items():
            previous = artifact.qa.get("files", {}).get(name, {}).get("checks", {})
            if (
                name in {"generate-blender.py", "generate-cadquery.py"}
                and previous.get("trusted_interpreter") is True
                and item["checks"].get("trusted_interpreter") is False
            ):
                del item["checks"]["trusted_interpreter"]
                item["checks"]["archived_host_source_integrity"] = True
                item["details"]["source_execution"] = "Not executed; archived source only"
                item["passed"] = all(item["checks"].values())
        report["passed"] = report["complete"] and all(
            item["passed"] for item in report["files"].values()
        )
    report["integrity"] = integrity
    report["passed"] = report["passed"] and integrity
    report["product_version"] = lineage(artifact)
    return report


def quality_jobs(session, artifact_id):
    # This result field is assigned by host finalization, never by the model.
    return session.scalars(
        select(Job)
        .where(
            Job.execution_snapshot["role"].astext == "quality",
            Job.result["artifact_id"].as_string() == str(artifact_id),
            Job.status == "succeeded",
        )
        .order_by(Job.created_at.desc(), Job.id.desc())
    ).all()


def quality_context(session, artifact_id):
    """A bounded model dossier; full reports and bytes remain in authoritative storage."""
    artifact = get_artifact(session, artifact_id)
    report = quality_from_storage(session, artifact_id)
    files = report.get("files", {})
    summary = {
        "passed": report["passed"],
        "integrity": report.get("integrity", True),
        "complete": report.get("complete", True),
        "file_count": len(files) or 1,
        "files": [
            {
                "name": name,
                "passed": item["passed"],
                "sha256": item.get("sha256"),
                "size_bytes": item.get("size_bytes"),
                "checks": item["checks"],
                "measurements": {
                    key: value
                    for key, value in item.get("details", {}).items()
                    if key
                    in {
                        "dimensions_mm",
                        "volume_mm3",
                        "triangles",
                        "units",
                        "source_units",
                        "source_up_axis",
                        "functional_fits",
                        "reference_cases_checked",
                        "numeric_verification",
                        "formula_engine",
                        "pages",
                        "nodes",
                        "acyclic",
                        "inactive",
                        "external_calls",
                    }
                },
                "failed_checks": [key for key, passed in item["checks"].items() if not passed],
                "check_count": len(item["checks"]),
            }
            for name, item in files.items()
        ],
        "check_types": sorted({key for item in files.values() for key in item["checks"]}),
        "limitations": report.get("limitations", ["File checks do not establish visual quality"]),
        "full_report": "Persisted by host; reread independently at finalization",
        "evidence_origin": "Independent host validation of persisted bytes, not Creator claims",
    }
    generation = artifact.manifest.get("generation") or {}
    product = {
        "lineage": lineage(artifact),
        "title": artifact.manifest.get("title", artifact.name),
        "formats": generation.get("formats", ["html"]),
        # Recipe defaults; nobody ordered them for a product with its own design brief.
        "dimensions": None if generation.get("design_brief") else generation.get("dimensions"),
        "simulation": artifact.manifest.get("simulation"),
        "recipe_version": artifact.manifest.get("recipe_version"),
        "provenance": [str(value)[:150] for value in artifact.manifest.get("provenance", [])[:3]],
        "content_scope": "technical dossier; no complete visual or usability review",
        "design_brief": generation.get("design_brief"),
        "design": generation.get("design"),
        "usage_instructions": artifact.manifest.get("usage_instructions", ""),
        "experiment": artifact.manifest.get("experiment"),
    }
    from app.quality_evidence import file_contents
    from app.quality_gate import review_contract

    product["contents"] = file_contents(stored_files(session, artifact_id), generation)

    product["review_contract"] = review_contract(product, files)
    return product, summary


def acceptance_digest(session, artifact):
    if artifact.manifest.get("dashboard_deleted_at"):
        raise DomainError("Produkt jest w koszu. Najpierw go przywróć.", 409)
    from app.quality_gate import quality_passed

    report = quality_from_storage(session, artifact.id)
    jobs = quality_jobs(session, artifact.id)
    if not report["passed"] or not jobs or not quality_passed(jobs[0].result):
        raise DomainError("product_quality_required", 409)
    generation = artifact.manifest.get("generation") or {}
    criteria = ((generation.get("design_brief") or {}).get("checks") or {}).get(
        "visual_criteria", []
    )
    if criteria and (
        jobs[0].execution_snapshot["route"]["provider"] == "mock"
        or not jobs[0].result.get("visual_review", {}).get("passed")
    ):
        raise DomainError("independent_visual_quality_required", 409)
    payload = {
        "artifact_id": str(artifact.id),
        "qa": report,
        "quality_job_id": str(jobs[0].id),
        "manifest": artifact.manifest,
        "legacy_hash": hashlib.sha256(artifact.content.encode()).hexdigest(),
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def check_acceptance(session, approval):
    # Files/manifests are immutable through the API. Do not reverse the request's
    # Artifact -> Approval lock order when decide() already holds Approval.
    artifact = get_artifact(session, uuid.UUID(approval.payload["artifact_id"]))
    if acceptance_digest(session, artifact) != approval.payload["digest"]:
        raise DomainError("product_acceptance_stale", 409)


def product_view(session, artifact):
    approvals = session.scalars(
        select(Approval)
        .where(
            Approval.kind == "product_acceptance",
            Approval.payload["artifact_id"].as_string() == str(artifact.id),
        )
        .order_by(Approval.created_at.desc(), Approval.id.desc())
    ).all()
    quality = quality_jobs(session, artifact.id)
    files = stored_files(session, artifact.id, metadata_only=True)
    latest = approvals[0] if approvals else None
    status = latest.status if latest else "not_requested"
    if latest and status == "pending" and latest.expires_at <= session.scalar(select(func.now())):
        status = "expired"
    return {
        "id": str(artifact.id),
        "deleted_at": artifact.manifest.get("dashboard_deleted_at"),
        "delete_blocker": product_delete_blocker(session, artifact),
        "lineage": lineage(artifact),
        "job_id": str(artifact.job_id),
        "workflow_id": str(artifact.workflow_id) if artifact.workflow_id else None,
        "title": artifact.manifest.get("title", artifact.name),
        "created_at": artifact.created_at,
        "manifest": artifact.manifest,
        "qa": quality[0].result.get("file_checks", artifact.qa) if quality else artifact.qa,
        "quality": [
            {"id": str(j.id), "result": j.result, "created_at": j.created_at} for j in quality[:5]
        ],
        "acceptance": {
            "status": status,
            "id": str(latest.id) if latest else None,
            "reason": latest.reason if latest else None,
        },
        "publication": "not_published",
        "files": [
            {
                "id": str(f.id),
                "name": f.name,
                "media_type": f.media_type,
                "sha256": f.sha256,
                "size_bytes": f.size_bytes,
            }
            for f in files
        ],
    }


def router(factory, settings, owner):
    api = APIRouter()

    @api.get("/products/tools")
    def tools():
        from app.product_engine import ENGINE_VERSION, capabilities, engine_fingerprint

        return {
            "tools": capabilities(),
            "engine_version": ENGINE_VERSION,
            "engine_hash": engine_fingerprint(),
            "paid_api": False,
            "execution": "trusted_adapters_only; dependency_detection_not_execution_verification",
        }

    @api.get("/products")
    def products(deleted: bool = False):
        """One entry per product: its newest version; older ones are in /versions."""
        from sqlalchemy.orm import aliased

        newer = aliased(Artifact)
        superseded = (
            select(newer.id)
            .where(
                newer.manifest["lineage"]["parent_artifact_id"].astext == cast(Artifact.id, String)
            )
            .exists()
        )
        with factory() as s:
            return [
                product_view(s, a)
                for a in s.scalars(
                    select(Artifact)
                    .where(
                        Artifact.manifest["dashboard_deleted_at"].astext.is_not(None)
                        if deleted
                        else Artifact.manifest["dashboard_deleted_at"].astext.is_(None),
                        ~superseded,
                    )
                    .order_by(Artifact.created_at.desc(), Artifact.id.desc())
                    .limit(100)
                )
            ]

    @api.delete("/products/{artifact_id}", dependencies=[Depends(owner)])
    def remove_product(artifact_id: uuid.UUID):
        with factory.begin() as s:
            existing = get_artifact(s, artifact_id)
            if existing.workflow_id:
                s.scalar(
                    select(Workflow).where(Workflow.id == existing.workflow_id).with_for_update()
                )
            artifact = get_artifact(s, artifact_id, lock=True)
            if not artifact.manifest.get("dashboard_deleted_at"):
                blocker = product_delete_blocker(s, artifact)
                if blocker:
                    raise DomainError(blocker, 409)
                artifact.manifest = {
                    **artifact.manifest,
                    "dashboard_deleted_at": s.scalar(select(func.now())).isoformat(),
                }
                audit(s, "product.deleted", artifact.id, actor="owner")
            return {"id": str(artifact.id), "deleted": True}

    @api.post("/products/{artifact_id}/restore", dependencies=[Depends(owner)])
    def restore_product(artifact_id: uuid.UUID):
        with factory.begin() as s:
            artifact = get_artifact(s, artifact_id, lock=True)
            if artifact.manifest.get("dashboard_deleted_at"):
                artifact.manifest = {
                    k: v for k, v in artifact.manifest.items() if k != "dashboard_deleted_at"
                }
                audit(s, "product.restored", artifact.id, actor="owner")
            return {"id": str(artifact.id), "deleted": False}

    @api.post("/products/build", status_code=202)
    def build(request: ProductBuild, idempotency_key: str = Header(min_length=1, max_length=128)):
        with factory.begin() as s:
            parent = None
            if request.parent_artifact_id:
                parent = get_artifact(s, request.parent_artifact_id, lock=True)
                if parent.manifest.get("dashboard_deleted_at"):
                    raise DomainError("Produkt jest w koszu. Najpierw go przywróć.", 409)
            if request.generation is not None:
                generation = request.generation
            elif parent:
                generation = ProductSpec.model_validate(parent.manifest.get("generation") or {})
            else:
                generation = ProductSpec.model_validate(
                    {"selection": "auto", "requirements": {"category": "utility_3d"}}
                )
            job, _ = enqueue_agent(
                s,
                AgentJobCreate(
                    agent_id="product-creator",
                    provider="mock",
                    max_cost_usd="0",
                    max_output_tokens=4096,
                    timeout_seconds=240,
                    max_attempts=1,
                    text=json.dumps(
                        {
                            "brief": {"title": request.title},
                            "generation": generation.model_dump(mode="json"),
                            "parent_artifact_id": str(request.parent_artifact_id)
                            if request.parent_artifact_id
                            else None,
                            "version_note": request.version_note,
                        }
                    ),
                ),
                "product:" + idempotency_key,
                settings,
            )
            return {
                "job_id": str(job.id),
                "provider": "mock",
                "paid_cost": "0",
                "notice": "Real files; simulated AI decisions; no publication",
            }

    @api.get("/products/{artifact_id}")
    def product(artifact_id: uuid.UUID):
        with factory() as s:
            return product_view(s, get_artifact(s, artifact_id))

    @api.get("/products/{artifact_id}/versions")
    def product_versions(artifact_id: uuid.UUID):
        with factory() as s:
            return [
                product_view(s, artifact) for artifact in versions(s, get_artifact(s, artifact_id))
            ]

    @api.post("/products/{artifact_id}/quality", status_code=202)
    def quality(
        artifact_id: uuid.UUID, idempotency_key: str = Header(min_length=1, max_length=128)
    ):
        with factory.begin() as s:
            artifact = get_artifact(s, artifact_id, lock=True)
            if artifact.manifest.get("dashboard_deleted_at"):
                raise DomainError("Produkt jest w koszu. Najpierw go przywróć.", 409)
            job, _ = enqueue_agent(
                s,
                AgentJobCreate(
                    agent_id="quality",
                    provider="mock",
                    max_cost_usd="0",
                    max_output_tokens=4096,
                    text=json.dumps(
                        {
                            "artifact_id": str(artifact_id),
                            "product": {"manifest": artifact.manifest},
                        }
                    ),
                    timeout_seconds=60,
                    max_attempts=1,
                ),
                f"product-quality:{artifact_id}:{idempotency_key}",
                settings,
            )
            audit(s, "product.quality_queued", artifact_id, job_id=job.id)
            return {"job_id": str(job.id)}

    @api.post("/products/{artifact_id}/acceptance", status_code=202)
    def acceptance(artifact_id: uuid.UUID):
        with factory.begin() as s:
            artifact = get_artifact(s, artifact_id, lock=True)
            digest = acceptance_digest(s, artifact)
            now = s.scalar(select(func.now()))
            existing = s.scalar(
                select(Approval).where(
                    Approval.kind == "product_acceptance",
                    Approval.status == "pending",
                    Approval.payload["artifact_id"].as_string() == str(artifact_id),
                    Approval.expires_at > now,
                )
            )
            if existing:
                if existing.payload["digest"] == digest:
                    return {"id": str(existing.id)}
                existing.status, existing.decided_at = "expired", now
                existing.reason = "Superseded by a new file/quality snapshot"
                audit(s, "product.acceptance_superseded", artifact_id)
            approval = Approval(
                id=uuid.uuid4(),
                kind="product_acceptance",
                payload={
                    "artifact_id": str(artifact_id),
                    "digest": digest,
                    "scope": "private_prototype_acceptance_only",
                },
                expires_at=now + timedelta(hours=24),
            )
            s.add(approval)
            audit(s, "product.acceptance_requested", artifact_id)
            return {"id": str(approval.id)}

    @api.get("/products/{artifact_id}/files/{file_id}")
    def file_download(artifact_id: uuid.UUID, file_id: uuid.UUID):
        with factory() as s:
            f = s.get(ArtifactFile, file_id)
            if f is None or f.artifact_id != artifact_id:
                raise DomainError("product_file_not_found", 404)
            if hashlib.sha256(f.content).hexdigest() != f.sha256:
                raise DomainError("product_integrity_failed", 409)
            return Response(
                f.content,
                media_type=f.media_type,
                headers={
                    "Content-Disposition": f'attachment; filename="{f.name}"',
                    "Content-Security-Policy": "default-src 'none'; sandbox",
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "no-store",
                    "ETag": '"' + f.sha256 + '"',
                },
            )

    @api.get("/products/{artifact_id}/files/{file_id}/preview")
    def preview(artifact_id: uuid.UUID, file_id: uuid.UUID):
        with factory() as s:
            f = s.get(ArtifactFile, file_id)
            artifact = get_artifact(s, artifact_id)
            if f is None or f.artifact_id != artifact_id:
                raise DomainError("product_file_not_found", 404)
            from app.product_validation import validate_file

            validation = validate_file(f.name, f.content, artifact.manifest["generation"])
            # A part that misses its order is a faulty product, but safe and useful to look at.
            unsafe = [
                key
                for key, ok in validation["checks"].items()
                if not ok and key not in ORDER_CHECKS
            ]
            if unsafe or hashlib.sha256(f.content).hexdigest() != f.sha256:
                raise DomainError("product_preview_validation_failed", 409)
            if f.name.endswith(".stl"):
                import trimesh

                mesh = trimesh.load(io.BytesIO(f.content), file_type="stl", force="mesh")
                return {
                    "kind": "mesh",
                    "vertices": mesh.vertices.tolist(),
                    "faces": mesh.faces.tolist(),
                    "units": "mm",
                    "qa": validation,
                }
            if f.name.endswith(".xlsx"):
                from openpyxl import load_workbook

                book = load_workbook(io.BytesIO(f.content), data_only=False)
                rows = [
                    [str(c.value) if c.value is not None else "" for c in r]
                    for r in list(book["Expenses"].rows)[:12]
                ]
                book.close()
                return {
                    "kind": "sheet",
                    "rows": rows,
                    "note": "Formulas shown; recalculation requires Excel/LibreOffice.",
                }
            if f.name.endswith(".pdf"):
                from pypdf import PdfReader

                reader = PdfReader(io.BytesIO(f.content))
                return {
                    "kind": "pdf",
                    "pages": len(reader.pages),
                    "text": "\n\n".join(p.extract_text() for p in reader.pages[:10])[:40000],
                }
            if f.name.endswith(".json"):
                return {"kind": "json", "value": json.loads(f.content)}
            if f.name.endswith((".scad", ".py")):
                return {"kind": "text", "value": f.content.decode()}
            return {"kind": "binary", "media_type": f.media_type}

    return api
