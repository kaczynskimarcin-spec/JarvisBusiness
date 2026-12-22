import base64
import hashlib
import json
import uuid

from app.agent_schemas import PromptCreate
from app.errors import DomainError
from app.models import AgentMemory, Artifact, ArtifactFile, LearningProposal, SourceObservation
from app.registry import create_prompt
from app.tools import build_product


def persist_result(session, job, outcome):
    result = outcome["result"]
    snapshot = job.execution_snapshot
    from app.models import Agent

    agent = session.get(Agent, job.agent_id)
    if not agent.enabled or agent.policy_revision != snapshot["policy_revision"]:
        raise DomainError("policy_changed_during_execution", 403)
    role = snapshot["role"]
    if snapshot.get("evaluation"):
        result["simulation"] = snapshot["route"]["provider"] == "mock"
        session.add(
            AgentMemory(
                agent_id=job.agent_id,
                job_id=job.id,
                content={
                    "role": role,
                    "evaluation": True,
                    "result": result,
                    "prompt_id": snapshot["prompt_id"],
                },
            )
        )
        return
    refs = result.get("evidence_ids", []) + [
        ref for finding in result.get("findings", []) for ref in finding.get("evidence_ids", [])
    ]
    for ref in refs:
        try:
            source = session.get(SourceObservation, uuid.UUID(ref))
        except ValueError:
            source = None
        if source is None:
            raise DomainError("unverifiable_evidence_reference")
    try:
        context = json.loads(job.payload["text"])
    except ValueError:
        context = {}
    provided = {s["id"] for s in context.get("sources", [])}
    if set(refs) - provided:
        raise DomainError("evidence_not_in_input")
    if snapshot.get("team_phase") == "communication":
        from app.team_memory import result_fact

        result["simulation"] = snapshot["route"]["provider"] == "mock"
        result_fact(session, job, result)
        session.add(
            AgentMemory(
                agent_id=job.agent_id,
                job_id=job.id,
                workflow_id=uuid.UUID(snapshot["workflow_id"]),
                content={
                    "role": role,
                    "communication_only": True,
                    "result": result,
                    "prompt_id": snapshot["prompt_id"],
                },
            )
        )
        return
    if role == "market_research":
        for finding in result["findings"]:
            observations = [
                session.get(SourceObservation, uuid.UUID(ref)) for ref in finding["evidence_ids"]
            ]
            if not any(row.evidence_type == "owner_sales" for row in observations):
                finding["score"] = None
                finding["unknowns"].append("Comparable verified demand data unavailable")
    elif role == "financial_analyst":
        result["calculations"] = context.get("finance", {"status": "insufficient_data"})
        if result["calculations"]["status"] == "insufficient_data":
            result["decision"] = "insufficient_data"
    elif role == "performance":
        result["metrics"] = context.get("metrics", {"status": "no_data"})
        if result["metrics"]["status"] != "observed":
            result["data_status"] = "no_data"
    elif role == "quality":
        if context.get("artifact_id"):
            from app.products import quality_from_storage

            result["file_checks"] = quality_from_storage(session, uuid.UUID(context["artifact_id"]))
            result["artifact_id"] = context["artifact_id"]
        else:
            result["file_checks"] = context.get("artifact_qa", {})
        if not result["file_checks"].get("passed"):
            result["verdict"] = "fail"
            result["issues"].append(
                {"severity": "critical", "description": "Deterministic artifact checks failed"}
            )
        result["limitations"].append("Rendered visual inspection is not verified by file checks")
    workflow_id = uuid.UUID(snapshot["workflow_id"]) if snapshot.get("workflow_id") else None
    if role == "product_creator":
        content, qa = build_product(result)
        bundle = outcome.get("product_bundle")
        requested = (
            context.get("generation")
            or context.get("brief", {}).get("generation")
            or result.get("generation")
        )
        if requested and bundle is None:
            raise DomainError("product_files_missing", 422)
        files = {}
        if bundle:
            from app.product_factory import MEDIA
            from app.product_specs import ProductSpec
            from app.product_validation import validate_bundle

            spec = ProductSpec.model_validate(bundle["spec"])
            if spec != ProductSpec.model_validate(requested):
                raise DomainError("product_recipe_changed", 422)
            try:
                for name, encoded in bundle["files"].items():
                    if not name or len(name) > 128 or any(c in name for c in ("/", "\\", "..")):
                        raise ValueError("Invalid name")
                    if len(encoded) > 11_000_000:
                        raise ValueError("Oversize")
                    files[name] = base64.b64decode(encoded, validate=True)
                if sum(map(len, files.values())) > 16_000_000:
                    raise ValueError("Oversize bundle")
            except ValueError:
                raise DomainError("invalid_product_files", 422) from None
            qa = validate_bundle(files, spec.model_dump())
        artifact = Artifact(
            job_id=job.id,
            workflow_id=workflow_id,
            name="product-bundle.zip" if bundle else "original-workbook.html",
            media_type="application/zip" if bundle else "text/html",
            content=content,
            qa=qa,
            manifest={
                "provenance": result["provenance_notes"],
                "instruction_hash": snapshot["instruction_hash"],
                "simulation": snapshot["route"]["provider"] == "mock",
                "license": "Draft license: owner approval required before distribution",
                "title": result["title"],
                "usage_instructions": result["usage_instructions"],
                "generation": bundle["spec"] if bundle else None,
                "tools": bundle["tools"] if bundle else {},
                "recipe_version": "1" if bundle else "legacy-html",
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
        result["artifact_id"] = str(artifact.id)
        result["file_names"] = list(files) or [artifact.name]
    if role == "learning":
        from app.learning_memory import persist_lessons, validate_lessons

        validate_lessons(result, context)
        proposals = []
        for proposal in result["proposals"]:
            prompt = create_prompt(
                session,
                proposal["agent_id"],
                PromptCreate(
                    content=proposal["proposed_instruction"],
                    change_note=proposal["hypothesis"][:1000],
                ),
            )
            candidate = LearningProposal(
                id=uuid.uuid4(),
                source_job_id=job.id,
                agent_id=proposal["agent_id"],
                prompt_id=prompt.id,
                hypothesis=proposal["hypothesis"],
                evaluation={
                    "passed": False,
                    "cases": proposal["evaluation_cases"],
                    "status": "requires_controlled_baseline_candidate_runs",
                },
            )
            session.add(candidate)
            proposals.append(candidate)
        persist_lessons(session, job, result, context, proposals)
    # Simulation is persisted explicitly, including in memory and API results.
    result["simulation"] = snapshot["route"]["provider"] == "mock"
    from app.team_memory import result_fact

    result_fact(session, job, result)
    session.add(
        AgentMemory(
            agent_id=job.agent_id,
            job_id=job.id,
            workflow_id=workflow_id,
            content={"role": role, "result": result, "prompt_id": snapshot["prompt_id"]},
        )
    )
