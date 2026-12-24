"""One owner-authorized DEV pilot. Real public sources/tools, Mock judgements, no publication."""

import argparse
import json
import os
import time
import urllib.request
import uuid
from pathlib import Path

from sqlalchemy import select

from app.config import get_settings
from app.db import build_engine, session_factory
from app.models import Approval, Artifact, Job, ResearchPortfolio

OUTPUT = Path("/tmp/pilot-001")
KEY = "pilot-001-20261224"


def api(path, body=None):
    headers = {"Authorization": "Bearer " + os.environ["JARVIS_API_TOKEN"]}
    if body is not None:
        headers.update(
            {
                "X-Owner-Token": os.environ["JARVIS_OWNER_TOKEN"],
                "Content-Type": "application/json",
                "Idempotency-Key": KEY + path,
            }
        )
    request = urllib.request.Request(
        "http://127.0.0.1:8100/v1/" + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers=headers,
    )
    with urllib.request.urlopen(request, timeout=120) as response:
        return json.load(response)


def root(session):
    return session.scalar(
        select(ResearchPortfolio).where(ResearchPortfolio.idempotency_key == KEY).with_for_update()
    )


def collect(factory, steps):
    from app.research_contracts import PortfolioCreate
    from app.research_engine import advance_portfolio, create_portfolio, portfolio_view

    with factory.begin() as session:
        row = root(session)
        if not row:
            row = create_portfolio(
                session,
                PortfolioCreate.model_validate(
                    {
                        "title": "Pilot 001 — public evidence and private offline prototype",
                        "targets": {"discovery": 5, "deep_analysis": 1, "products": 1},
                        "seeds": [
                            {"query": query, "category": "utility_3d"}
                            for query in (
                                "cable management",
                                "gridfinity organizer",
                                "drawer divider",
                                "camera mount",
                                "parametric storage",
                            )
                        ],
                        "adapters": [
                            "stackexchange.3dprinting",
                            "hn.comments",
                            "github.issues",
                            "github.repositories",
                            "hn.trend.current",
                            "hn.trend.previous",
                        ],
                        "max_requests": 30,
                        "deadline_hours": 24,
                        "execution": {"provider": "mock", "max_jobs": 40},
                    }
                ),
                KEY,
            )
        campaign_id = str(row.id)
    for _ in range(steps):
        with factory.begin() as session:
            row = root(session)
            if row.status != "discovering":
                break
            advance_portfolio(session, row, max_requests=3)
            status = {
                "portfolio_id": campaign_id,
                "phase": row.status,
                "niches": len(row.state["candidates"]),
                "queries": row.state["queries_processed"],
                "requests": row.state["requests_used"],
                "last": row.state["last_collection"]["status"],
            }
        print(json.dumps(status), flush=True)
        time.sleep(3)
    with factory() as session:
        data = portfolio_view(session, root(session))
    OUTPUT.mkdir(exist_ok=True)
    (OUTPUT / "research.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))


def generation():
    return {
        "selection": "auto",
        "requirements": {
            "category": "utility_3d",
            "deliverables": ["stl", "scad"],
            "editable": True,
            "max_adapters": 1,
        },
        "design_brief": {
            "goal": "Create a printable private desk storage divider prototype",
            "customer": "Desk organization users; segment remains unvalidated",
            "constraints": [
                "Millimetres; flat base; original CSG; no imported design",
                "Offline engineering study, not a validated market solution",
            ],
            "allowed_adapters": ["openscad"],
            "max_revision_rounds": 0,
            "checks": {
                "min_extents_mm": [90, 60, 15],
                "max_extents_mm": [110, 80, 30],
                "min_volume_mm3": 1000,
                "watertight": True,
            },
        },
        "design": {
            "rationale": "Original base and divider wall for an engineering feasibility study",
            "preferred_adapters": ["openscad"],
            "solid": {
                "nodes": [
                    {"id": "base", "operation": "box", "size_mm": [100, 70, 3]},
                    {
                        "id": "wall",
                        "operation": "box",
                        "size_mm": [100, 3, 18],
                        "position_mm": [0, 33.5, 2.5],
                    },
                    {"id": "divider", "operation": "union", "inputs": ["base", "wall"]},
                ],
                "output": "divider",
            },
        },
    }


def run(factory):
    from app.capabilities import fingerprint
    from app.registry import audit
    from app.research_engine import ranking
    from app.workflow_schemas import WorkflowCreate
    from app.workflows import create_workflow

    with factory.begin() as session:
        row = root(session)
        if not row or len(row.state["candidates"]) != 5:
            raise RuntimeError("Five sourced hypotheses are required before the one analysis")
        links = row.state["analysis_workflows"]
        if links:
            workflow_id = links[0]["workflow_id"]
        else:
            candidates = ranking(session, row)
            best = candidates[0]
            workflow = create_workflow(
                session,
                WorkflowCreate.model_validate(
                    {
                        "title": "Pilot 001 / offline storage divider feasibility",
                        "niches": [best["niche"]],
                        "provider": "mock",
                        "max_steps": 20,
                        "purpose": "experiment",
                        "generation": generation(),
                        "max_revision_rounds": 0,
                        "feedback": [
                            "No sales, publication or validated demand. "
                            "Owner-authorized private prototype only."
                        ],
                    }
                ),
                KEY + ":workflow",
            )
            workflow.brief = {
                **workflow.brief,
                "research_portfolio_id": str(row.id),
                "research_candidate_id": best["id"],
                "research_evidence_ids": best["evidence_ids"],
                "research_hypothesis": {
                    key: best[key] for key in ("category", "ranking_version", "priority_score")
                },
                "pilot_offline_scope": {
                    "owner_authorized": True,
                    "commercial_qualification": False,
                    "goal": "Technical feasibility study; demand and economics remain unverified",
                    "generation_hash": fingerprint(generation()),
                },
            }
            workflow_id = str(workflow.id)
            link = {
                "candidate_id": best["id"],
                "workflow_id": workflow_id,
                "scope": "owner_authorized_offline_feasibility_only",
            }
            row.state = {**row.state, "analysis_workflows": [link], "product_workflows": [link]}
            row.status = "analyzing"
            audit(session, "pilot001.offline_scope_authorized", row.id, actor="owner")
    end = time.monotonic() + 480
    approved = set()
    while time.monotonic() < end:
        state = api("workflows/" + workflow_id)
        if state["status"] == "waiting_approval":
            with factory() as session:
                approval = session.get(Approval, uuid.UUID(state["gate_approval_id"]))
                safe = (
                    approval.kind == "collaboration_resolution"
                    and approval.payload.get("action") == "continue_offline"
                )
            if not safe or len(approved) >= 3:
                raise RuntimeError("Approval exceeds authorized offline pilot scope")
            api(
                "approvals/" + state["gate_approval_id"] + "/decision",
                {
                    "decision": "approve",
                    "reason": (
                        "Pilot 001 owner request: private Mock prototype only; "
                        "zero paid calls and no publication"
                    ),
                },
            )
            approved.add(state["gate_approval_id"])
        print(
            json.dumps(
                {
                    "workflow_id": workflow_id,
                    "status": state["status"],
                    "stages": len(state.get("stages", [])),
                }
            ),
            flush=True,
        )
        if state["status"] in {"completed", "failed", "stopped", "expired"}:
            break
        time.sleep(4)
    (OUTPUT / "workflow.json").write_text(json.dumps(state, ensure_ascii=False, indent=2))
    if state["status"] != "completed":
        raise RuntimeError("Pilot did not complete; inspect recorded job error codes")


def report(factory):
    from app.research_engine import portfolio_view

    with factory() as session:
        row = root(session)
        links = row.state["analysis_workflows"]
        jobs = session.scalars(
            select(Job)
            .where(Job.execution_snapshot["campaign"]["id"].astext == str(row.id))
            .order_by(Job.created_at)
        ).all()
        artifacts = session.scalars(
            select(Artifact).where(
                Artifact.workflow_id.in_([uuid.UUID(link["workflow_id"]) for link in links])
            )
        ).all()
        data = {
            "pilot": "001",
            "campaign_id": str(row.id),
            "research": portfolio_view(session, row),
            "jobs": [
                {
                    "id": str(job.id),
                    "agent_id": job.agent_id,
                    "status": job.status,
                    "provider": job.execution_snapshot["route"]["provider"],
                    "error_code": job.error_code,
                    "prompt_id": job.execution_snapshot["prompt_id"],
                    "result": job.result,
                }
                for job in jobs
            ],
            "artifacts": [
                {"id": str(item.id), "qa": item.qa, "manifest": item.manifest} for item in artifacts
            ],
            "paid_calls": sum(
                job.execution_snapshot["route"]["provider"] != "mock" for job in jobs
            ),
            "publication": "not_authorized",
            "sales": "no_data",
        }
    (OUTPUT / "report.json").write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str))
    print(
        json.dumps(
            {
                "campaign_id": data["campaign_id"],
                "jobs": len(jobs),
                "artifacts": len(artifacts),
                "paid_calls": data["paid_calls"],
            }
        ),
        flush=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["collect", "run", "report"])
    parser.add_argument("--steps", type=int, default=12, choices=range(1, 21))
    args = parser.parse_args()
    settings = get_settings()
    if settings.mode != "MOCK" or settings.paid_calls_enabled or settings.api_budget:
        raise RuntimeError("Pilot 001 requires hard MOCK / zero budget / paid calls disabled")
    OUTPUT.mkdir(exist_ok=True)
    engine = build_engine(settings)
    try:
        factory = session_factory(engine)
        if args.phase == "collect":
            collect(factory, args.steps)
        elif args.phase == "run":
            run(factory)
        else:
            report(factory)
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
