"""Read-time learning reports and existing owner approval flows; no model dispatch here."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import inspect, select

from app.errors import DomainError
from app.learning_analysis import team_analysis
from app.learning_contracts import (
    BusinessOutcome,
    LessonActivation,
    LessonWithdrawal,
    RollbackRequest,
)
from app.learning_memory import request_lesson_activation, withdraw_lesson
from app.learning_outcomes import record_outcome
from app.models import Agent, Approval, LearningProposal, SharedExperience
from app.registry import request_activation
from app.team_memory import record_state


def view(row):
    return {col.key: getattr(row, col.key) for col in inspect(type(row)).columns}


def router(factory, owner):
    api = APIRouter()

    @api.get("/learning/analysis")
    def analysis(simulation: bool = False, days: int = Query(default=30, ge=1, le=90)):
        with factory() as session:
            return team_analysis(session, simulation=simulation, days=days)

    @api.get("/learning/lessons")
    def lessons(simulation: bool = False, limit: int = Query(default=30, ge=1, le=100)):
        with factory() as session:
            rows = session.scalars(
                select(SharedExperience)
                .where(
                    SharedExperience.kind == "lesson",
                    SharedExperience.simulation == simulation,
                    SharedExperience.content["lesson_index"].as_integer().is_not(None),
                )
                .order_by(SharedExperience.created_at.desc(), SharedExperience.id.desc())
                .limit(limit)
            )
            return [{**view(row), "record_state": record_state(row)} for row in rows]

    @api.post("/learning/lessons/{lesson_id}/activation", dependencies=[Depends(owner)])
    def activate_lesson(lesson_id: uuid.UUID, request: LessonActivation):
        with factory.begin() as session:
            row = request_lesson_activation(session, lesson_id, request.expires_in_seconds)
            session.flush()
            return view(row)

    @api.post("/learning/{proposal_id}/outcomes", dependencies=[Depends(owner)])
    def outcome(proposal_id: uuid.UUID, request: BusinessOutcome):
        with factory.begin() as session:
            row = record_outcome(session, proposal_id, request)
            return {"source_id": str(row.id), "verification": "owner_attested"}

    @api.post("/learning/lessons/{lesson_id}/withdraw", dependencies=[Depends(owner)])
    def withdraw(lesson_id: uuid.UUID, request: LessonWithdrawal):
        with factory.begin() as session:
            return view(withdraw_lesson(session, lesson_id, request.reason))

    @api.post("/learning/{proposal_id}/rollback", dependencies=[Depends(owner)])
    def rollback(proposal_id: uuid.UUID, request: RollbackRequest):
        with factory.begin() as session:
            proposal = session.get(LearningProposal, proposal_id)
            activation = session.get(Approval, request.activation_id)
            if (
                not proposal
                or not activation
                or activation.kind != "prompt_activation"
                or activation.status != "approved"
                or activation.payload.get("prompt_id") != str(proposal.prompt_id)
                or not activation.payload.get("previous_prompt_id")
            ):
                raise DomainError("approved_learning_activation_required", 409)
            agent = session.scalar(
                select(Agent).where(Agent.id == proposal.agent_id).with_for_update()
            )
            if agent.active_prompt_id != proposal.prompt_id:
                raise DomainError("rollback_active_version_changed", 409)
            approval = request_activation(
                session,
                agent.id,
                uuid.UUID(activation.payload["previous_prompt_id"]),
                request.expires_in_seconds,
            )
            approval.payload = {**approval.payload, "rollback_of": str(activation.id)}
            session.flush()
            return view(approval)

    return api
