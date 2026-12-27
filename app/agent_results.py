import json
import uuid

from app.agent_schemas import PromptCreate
from app.errors import DomainError
from app.models import AgentMemory, LearningProposal, SourceObservation
from app.registry import create_prompt
from app.tools import calculate_finance


def validate_evidence_references(session, refs, context):
    provided = {
        source["id"]
        for source in context.get("sources", [])
        if isinstance(source, dict) and isinstance(source.get("id"), str)
    }
    malformed, missing = 0, 0
    for ref in refs:
        try:
            key = uuid.UUID(ref)
        except (ValueError, TypeError, AttributeError):
            malformed += 1
            continue
        if session.get(SourceObservation, key) is None:
            missing += 1
    outside = len(set(refs) - provided)
    code = (
        "unverifiable_evidence_reference"
        if malformed or missing
        else "evidence_not_in_input"
        if outside
        else None
    )
    if code:
        error = DomainError(code)
        error.evidence_diagnostics = {
            "malformed_count": malformed,
            "missing_count": missing,
            "out_of_input_count": outside,
            "provided_count": len(provided),
            "reference_count": len(refs),
        }
        raise error


def financial_scenario(result, context):
    """The host calculates; missing inputs may come only from labelled assumptions."""
    known = context.get("finance") or {"status": "insufficient_data"}
    assumed = result.get("assumed_economics")
    if known["status"] != "insufficient_data" or not assumed:
        return known
    owner = (context.get("coordination") or {}).get("owner_inputs") or {}
    values = {key: value for key, value in assumed.items() if key != "rationale"} | owner
    return {
        **calculate_finance(values),
        "basis": "agent_assumptions",
        "rationale": assumed["rationale"],
        "assumed_fields": sorted(set(values) - set(owner)),
        "assumption": "Assumed fields are agent assumptions, not observed prices, costs or sales",
    }


def persist_result(session, job, outcome):
    from app.learning_changes import validate_bundle

    validate_bundle(session, job)
    result = outcome["result"]
    snapshot = job.execution_snapshot
    if snapshot.get("integration_test"):
        result["integration_test"] = True
        result["business_validation"] = False
    from app.models import Agent

    agent = session.get(Agent, job.agent_id)
    if not agent.enabled or agent.policy_revision != snapshot["policy_revision"]:
        raise DomainError("policy_changed_during_execution", 403)
    role = snapshot["role"]
    if snapshot.get("evaluation"):
        result["simulation"] = snapshot["route"]["provider"] == "mock" or snapshot.get(
            "integration_test", False
        )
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
    try:
        context = json.loads(job.payload["text"])
    except ValueError:
        context = {}
    validate_evidence_references(session, refs, context)
    if role == "market_research":
        for finding in result["findings"]:
            observations = [
                session.get(SourceObservation, uuid.UUID(ref)) for ref in finding["evidence_ids"]
            ]
            if not any(row.evidence_type == "owner_sales" for row in observations):
                finding["score"] = None
                finding["unknowns"].append("Comparable verified demand data unavailable")
    elif role == "financial_analyst":
        result["calculations"] = financial_scenario(result, context)
        if result["calculations"].get("basis") == "agent_assumptions":
            # An assumed scenario can support or weaken an idea, never prove it.
            positive = result["calculations"]["status"] == "positive_margin"
            result["decision"] = "conditional" if positive else "not_viable"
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
            from app.models import Artifact
            from app.product_storage import lineage

            version = lineage(session.get(Artifact, uuid.UUID(context["artifact_id"])))
            result["product_id"] = version["product_id"]
            result["product_version"] = version["version"]
        else:
            result["file_checks"] = context.get("artifact_qa", {})
        if not result["file_checks"].get("passed"):
            result["verdict"] = "fail"
            result["issues"].append(
                {"severity": "critical", "description": "Deterministic artifact checks failed"}
            )
        result["limitations"].append("Rendered visual inspection is not verified by file checks")
        from app.visual_quality import record_visual

        record_visual(result, outcome, snapshot)
        from app.quality_gate import (
            private_prototype_verdict,
            quality_passed,
            record_product_review,
        )

        if context.get("artifact_id"):
            from app.products import quality_context

            product, _ = quality_context(session, uuid.UUID(context["artifact_id"]))
            record_product_review(result, product)
            if snapshot.get("team_task_id"):
                private_prototype_verdict(result)

        if not quality_passed(result):
            result["verdict"] = "fail"
    workflow_id = uuid.UUID(snapshot["workflow_id"]) if snapshot.get("workflow_id") else None
    if role == "product_creator":
        from app.product_storage import store_product

        store_product(session, job, outcome, context)
    if role == "learning":
        from app.learning_memory import persist_campaign_reviews, persist_lessons, validate_lessons

        persist_campaign_reviews(session, job, result, context)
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
    result["simulation"] = snapshot["route"]["provider"] == "mock" or snapshot.get(
        "integration_test", False
    )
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
