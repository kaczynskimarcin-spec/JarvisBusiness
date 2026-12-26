"""Research API; collection/control require owner authority, reads inherit API authentication."""

import uuid

from fastapi import APIRouter, Depends, Header
from sqlalchemy import func, select

from app.errors import DomainError
from app.finance_contracts import ResearchEconomics
from app.models import Approval, ResearchPortfolio, Schedule
from app.registry import audit
from app.research_contracts import PortfolioAdvance, PortfolioCreate, ResearchProductRequest
from app.research_engine import (
    advance_portfolio,
    create_portfolio,
    portfolio_view,
    start_analysis,
    start_product,
)
from app.research_sources import describe_sources
from app.workflow_schemas import Control


def get_portfolio(session, portfolio_id, *, lock=False):
    query = select(ResearchPortfolio).where(ResearchPortfolio.id == portfolio_id)
    row = session.scalar(query.with_for_update() if lock else query)
    if row is None:
        raise DomainError("research_portfolio_not_found", 404)
    return row


def router(factory, owner):
    api = APIRouter(prefix="/research")
    owner_only = [Depends(owner)]

    @api.get("/sources")
    def sources():
        return describe_sources()

    @api.get("/portfolios")
    def portfolios():
        with factory() as session:
            return [
                {
                    "id": str(row.id),
                    "title": row.title,
                    "status": row.status,
                    "discovered": len(row.state["candidates"]),
                    "created_at": row.created_at,
                }
                for row in session.scalars(
                    select(ResearchPortfolio)
                    .order_by(ResearchPortfolio.created_at.desc())
                    .limit(50)
                )
            ]

    @api.post("/portfolios", dependencies=owner_only)
    def create(
        request: PortfolioCreate, idempotency_key: str = Header(min_length=8, max_length=128)
    ):
        with factory.begin() as session:
            return portfolio_view(session, create_portfolio(session, request, idempotency_key))

    @api.get("/portfolios/{portfolio_id}")
    def detail(portfolio_id: uuid.UUID):
        with factory() as session:
            return portfolio_view(session, get_portfolio(session, portfolio_id))

    @api.post("/portfolios/{portfolio_id}/activation", dependencies=owner_only)
    def activate(portfolio_id: uuid.UUID):
        from app.campaign_policy import request_activation

        with factory.begin() as session:
            row = request_activation(session, get_portfolio(session, portfolio_id, lock=True))
            session.flush()
            return {
                "approval_id": str(row.id),
                "status": row.status,
                "expires_at": row.expires_at,
                "scope": row.payload,
            }

    @api.post("/portfolios/{portfolio_id}/advance", dependencies=owner_only)
    def advance(portfolio_id: uuid.UUID, request: PortfolioAdvance):
        with factory.begin() as session:
            row = get_portfolio(session, portfolio_id, lock=True)
            advance_portfolio(session, row, max_requests=request.max_requests)
            if row.status == "analysis_ready" or (
                row.status == "insufficient_evidence" and row.state["request"].get("objective")
            ):
                start_analysis(session, row)
            session.flush()
            return portfolio_view(session, row)

    @api.post("/portfolios/{portfolio_id}/analysis", dependencies=owner_only)
    def analyze(portfolio_id: uuid.UUID):
        with factory.begin() as session:
            row = start_analysis(session, get_portfolio(session, portfolio_id, lock=True))
            session.flush()
            return portfolio_view(session, row)

    @api.post("/portfolios/{portfolio_id}/products", dependencies=owner_only)
    def product(portfolio_id: uuid.UUID, request: ResearchProductRequest):
        with factory.begin() as session:
            workflow = start_product(
                session, get_portfolio(session, portfolio_id, lock=True), request
            )
            return {
                "workflow_id": str(workflow.id),
                "simulation": workflow.provider == "mock",
                "publication": "not_authorized",
            }

    @api.put("/portfolios/{portfolio_id}/economics/{candidate_id}", dependencies=owner_only)
    def economics(portfolio_id: uuid.UUID, candidate_id: str, request: ResearchEconomics):
        from app.models import Workflow

        with factory.begin() as session:
            row = get_portfolio(session, portfolio_id, lock=True)
            now = session.scalar(select(func.now()))
            if row.status in {"paused", "stopped", "expired"} or row.deadline <= now:
                raise DomainError("research_control_not_allowed")
            if candidate_id not in {value["id"] for value in row.state["candidates"]}:
                raise DomainError("research_candidate_not_found", 404)
            if any(link["candidate_id"] == candidate_id for link in row.state["product_workflows"]):
                raise DomainError("research_product_already_started")
            profiles = row.state.get("economics", row.state["request"].get("economics", {}))
            value = request.model_dump(mode="json")
            if profiles.get(candidate_id) == value:
                return portfolio_view(session, row)
            links = [
                link
                for link in row.state["analysis_workflows"]
                if link["candidate_id"] == candidate_id
            ]
            for link in links:
                workflow = session.get(Workflow, uuid.UUID(link["workflow_id"]))
                if workflow and workflow.status not in {
                    "completed",
                    "failed",
                    "stopped",
                    "rejected",
                    "expired",
                }:
                    raise DomainError("research_analysis_in_progress")
            history = row.state.get("analysis_history", [])
            if len(history) + len(links) > 50:
                raise DomainError("research_reanalysis_limit")
            row.state = {
                **row.state,
                "economics": {**profiles, candidate_id: value},
                "analysis_history": history + links,
                "analysis_workflows": [
                    link for link in row.state["analysis_workflows"] if link not in links
                ],
            }
            if row.status != "discovering":
                row.status = "analysis_ready"
            audit(
                session,
                "research.economics_updated",
                row.id,
                actor="owner",
                details={"candidate_id": candidate_id},
            )
            return portfolio_view(session, row)

    @api.post("/schedules/{schedule_id}/advance")
    def scheduled_advance(schedule_id: str):
        # Caller token suffices only inside the exact owner-approved schedule and TTL.
        with factory.begin() as session:
            schedule = session.scalar(
                select(Schedule).where(Schedule.id == schedule_id).with_for_update()
            )
            now = session.scalar(select(func.now()))
            approval = (
                session.get(Approval, schedule.approval_id)
                if schedule and schedule.approval_id
                else None
            )
            if (
                not schedule
                or not schedule.enabled
                or schedule.template.get("kind") != "market_research"
                or not approval
                or approval.status != "approved"
                or approval.expires_at <= now
                or approval.kind != "schedule_activation"
                or approval.payload.get("schedule_id") != schedule_id
            ):
                raise DomainError("schedule_not_authorized", 403)
            portfolio_id = schedule.template.get("active_portfolio_id")
            if not portfolio_id:
                raise DomainError("research_schedule_not_started")
            row = get_portfolio(session, uuid.UUID(portfolio_id), lock=True)
            if row.status != "discovering":
                return {"portfolio_id": str(row.id), "status": row.status, "advanced": False}
            previous = row.state.get("last_step_at")
            if previous:
                from datetime import datetime

                if (now - datetime.fromisoformat(previous)).total_seconds() < 60:
                    raise DomainError("research_step_interval_not_elapsed")
            advance_portfolio(session, row, max_requests=3)
            row.state = {**row.state, "last_step_at": now.isoformat()}
            if row.status == "analysis_ready":
                start_analysis(session, row)
            return {"portfolio_id": str(row.id), "status": row.status, "advanced": True}

    @api.post("/portfolios/{portfolio_id}/control", dependencies=owner_only)
    def control(portfolio_id: uuid.UUID, request: Control):
        with factory.begin() as session:
            row = get_portfolio(session, portfolio_id, lock=True)
            if request.action == "pause" and row.status not in {"paused", "stopped", "expired"}:
                row.state = {**row.state, "resume_status": row.status}
                row.status = "paused"
            elif request.action == "resume" and row.status == "paused":
                row.status = row.state.get("resume_status", "discovering")
            elif request.action == "stop" and row.status not in {"stopped", "expired"}:
                row.status = "stopped"
            else:
                raise DomainError("research_control_not_allowed")
            if request.action == "stop":
                from app.models import Job

                jobs = session.scalars(
                    select(Job)
                    .where(
                        Job.execution_snapshot["campaign"]["id"].astext == str(row.id),
                        Job.status.notin_(["succeeded", "failed"]),
                    )
                    .order_by(Job.id)
                    .with_for_update()
                ).all()
                for job in jobs:
                    job.cancel_requested = True
                    if job.status != "running":
                        job.status, job.error_code = "failed", "campaign_stopped"
            audit(session, "research." + row.status, row.id, actor="owner")
            return portfolio_view(session, row)

    return api
