"""Artifact-only vision inputs and explicit, owner-maintained token ceilings."""

import base64
import hashlib
import io
import uuid
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator
from sqlalchemy import select

from app.agent_schemas import StrictModel
from app.capabilities import fingerprint, load_config
from app.errors import DomainError
from app.models import Artifact, ArtifactFile

MAX_IMAGES = 4


class VisionQuote(StrictModel):
    detail: Literal["low", "high"] = "low"
    image_tokens_upper_bound: int = Field(ge=1, le=16384)
    verified_at: datetime
    valid_until: datetime
    source: str = Field(min_length=10, max_length=500)

    @model_validator(mode="after")
    def dates(self):
        if (
            self.verified_at.tzinfo is None
            or self.valid_until.tzinfo is None
            or self.verified_at >= self.valid_until
        ):
            raise ValueError("Vision quotes require ordered aware timestamps")
        return self


def vision_quote(model, now):
    policy = load_config("vision_policy.json")
    raw = policy.get("models", {}).get(model)
    if not policy.get("enabled") or not raw:
        return None
    quote = VisionQuote.model_validate(raw)
    if not quote.verified_at <= now < quote.valid_until:
        return None
    return {**quote.model_dump(mode="json"), "policy_hash": fingerprint(policy)}


def as_jpeg(content):
    from PIL import Image

    with Image.open(io.BytesIO(content)) as original:
        if max(original.size) > 4096 or original.width * original.height > 16000000:
            raise DomainError("visual_preview_unbounded", 422)
        image = original.convert("RGB")
        image.thumbnail((512, 512))
        buffer = io.BytesIO()
        image.save(buffer, "JPEG", quality=80)
    encoded = "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode()
    if len(encoded) > 350000:
        raise DomainError("visual_preview_too_large", 422)
    return hashlib.sha256(buffer.getvalue()).hexdigest(), encoded


def reference_visual(queries, contact):
    """Photographs of real objects for the first design; None when nothing usable was found."""
    from app.public_research import reference_photos

    images = []
    for photo in reference_photos(queries, contact):
        try:
            digest, encoded = as_jpeg(photo.pop("content"))
        except Exception:  # A broken picture is only a missing example.
            continue
        images.append({**photo, "image_sha256": digest, "data_url": encoded})
    if not images:
        return None
    return {
        "required": False,
        "reference": True,
        "criteria": [],
        "images": images,
        "limitations": "Public photographs of other objects, found by a word search.",
    }


def prepare_visual(session, artifact_id):
    artifact = session.get(Artifact, uuid.UUID(str(artifact_id)))
    raw = artifact.manifest.get("generation") or {}
    criteria = ((raw.get("design_brief") or {}).get("checks") or {}).get("visual_criteria", [])
    criteria = list(
        dict.fromkeys(
            criteria
            + [
                item["requirement"]
                for item in (raw.get("design_brief") or {}).get("criteria", [])
                if item["verification"] == "visual" and item["required"]
            ]
        )
    )
    files = session.scalars(
        select(ArtifactFile)
        .where(
            ArtifactFile.artifact_id == artifact.id,
            ArtifactFile.media_type == "image/png",
        )
        .order_by(ArtifactFile.name, ArtifactFile.id)
    ).all()
    photos = [file for file in files if file.name.startswith("photo-")]
    if not criteria and not photos:
        return {"required": False, "criteria": [], "images": []}
    files = photos or files  # Photographs of the finished part replace its wireframe.
    images = []
    coverage = {
        "photo-1.png": {"stl"},
        "photo-2.png": {"stl"},
        "photo-3.png": {"stl"},
        "photo-4.png": {"stl"},
        "render.png": {"stl", "blend"},
        "openscad-preview.png": {"stl"},
        "cadquery-preview.png": {"stl", "step"},
        "graphic-preview.png": {"svg"},
        "sheet-preview.png": {"xlsx"},
    }
    targets = set(((raw.get("design_brief") or {}).get("checks") or {}).get("visual_targets", []))
    if photos:
        targets = {"stl"}
    elif not targets:
        for adapter in raw.get("formats", []):
            targets |= {
                "openscad": {"stl"},
                "blender": {"stl", "blend"},
                "cadquery": {"stl", "step"},
            }.get(adapter, {adapter})
    covered = set()
    for file in files[:MAX_IMAGES]:
        if hashlib.sha256(file.content).hexdigest() != file.sha256:
            raise DomainError("visual_artifact_integrity_failed", 403)
        digest, encoded = as_jpeg(file.content)
        images.append(
            {
                "file_id": str(file.id),
                "name": file.name,
                "source_sha256": file.sha256,
                "image_sha256": digest,
                "data_url": encoded,
            }
        )
        covered |= coverage.get(file.name, set())
    return {
        "required": bool(criteria),
        "artifact_id": str(artifact.id),
        "criteria": [
            {"id": f"visual-{index}", "criterion": text} for index, text in enumerate(criteria)
        ],
        "images": images,
        "truncated": len(files) > MAX_IMAGES,
        "missing_visual_targets": sorted(targets - covered),
        "limitations": (
            "Only attached PNG views. CAD wireframes and workbook projections are not "
            "physical tests, Excel recalculation or PDF/HTML rendering."
        ),
    }


def visual_context(visual):
    return {
        **visual,
        "images": [
            {k: v for k, v in image.items() if k != "data_url"} for image in visual["images"]
        ],
    }


def validate_visual(session, snapshot):
    visual = snapshot.get("visual_input")
    if not visual or not visual["images"]:
        return
    from sqlalchemy import func

    quote = vision_quote(snapshot["route"]["model"], session.scalar(select(func.now())))
    if quote != snapshot["route"].get("vision"):
        raise DomainError("vision_quote_changed_or_expired", 403)
    if visual.get("reference"):
        return  # Not a stored product file; its bytes are part of the frozen snapshot.
    for image in visual["images"]:
        file = session.get(ArtifactFile, uuid.UUID(image["file_id"]))
        if (
            file is None
            or str(file.artifact_id) != visual["artifact_id"]
            or hashlib.sha256(file.content).hexdigest() != image["source_sha256"]
        ):
            raise DomainError("visual_artifact_changed", 403)


def record_visual(result, outcome, snapshot):
    visual = snapshot.get("visual_input") or {"required": False, "images": []}
    performed = bool(
        outcome.get("visual_reviewed")
        and visual["images"]
        and snapshot["route"]["provider"] != "mock"
    )
    expected = {item["id"] for item in visual.get("criteria", [])}
    rows = result.get("visual_checks", [])
    files = {item["file_id"] for item in visual["images"]}
    passed = (
        performed
        and not visual.get("truncated")
        and not visual.get("missing_visual_targets")
        and len(rows) == len(expected)
        and {item["criterion_id"] for item in rows} == expected
        and all(
            item["verdict"] == "pass"
            and item["evidence_file_ids"]
            and set(item["evidence_file_ids"]) <= files
            for item in rows
        )
    )
    result["visual_review"] = {
        "status": "performed" if performed else "not_performed",
        "passed": bool(passed),
        "required": visual["required"],
        "missing_visual_targets": visual.get("missing_visual_targets", []),
        "images": [{k: v for k, v in item.items() if k != "data_url"} for item in visual["images"]],
    }
    if visual["required"] and not passed:
        result["verdict"] = "fail"
        result["issues"].append(
            {
                "severity": "major",
                "description": (
                    "Required visual criteria not independently verified; "
                    "missing, truncated, simulated or failed assessment"
                ),
            }
        )
