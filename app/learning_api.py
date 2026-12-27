"""Read-time learning reports and existing owner approval flows; no model dispatch here."""

import uuid

from fastapi import APIRouter, Depends, Query
from sqlalchemy import inspect, select

from app.errors import DomainError
from app.learning_analysis import team_analysis
from app.learning_contracts import (
    LessonActivation,
    LessonWithdrawal,
)
from app.learning_memory import request_lesson_activation, withdraw_lesson
from app.models import Job, SharedExperience
from app.team_memory import record_state


def view(row):
    return {col.key: getattr(row, col.key) for col in inspect(type(row)).columns}


def recommendation(session, lesson):
    """The advice stays in the canonical Learning result; the lesson only refers to it."""
    job = session.get(Job, lesson.job_id) if lesson.job_id else None
    lessons = ((job.result or {}) if job else {}).get("lessons", [])
    index = lesson.content["lesson_index"]
    return lessons[index]["recommendation"] if index < len(lessons) else None


def router(factory, owner):
    api = APIRouter()

    @api.get("/learning/commerce-feedback/{feedback_id}")
    def feedback(feedback_id: uuid.UUID):
        from app.commerce_feedback import view as feedback_view

        with factory() as session:
            row = session.get(SharedExperience, feedback_id)
            if not row or row.kind != "commerce_feedback":
                raise DomainError("commerce_feedback_not_found", 404)
            return {**feedback_view(row), "context": row.content["input"]["commerce_context"]}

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
            return [
                {
                    **view(row),
                    "record_state": record_state(row),
                    "recommendation": recommendation(session, row),
                }
                for row in rows
            ]

    @api.post("/learning/lessons/{lesson_id}/activation", dependencies=[Depends(owner)])
    def activate_lesson(lesson_id: uuid.UUID, request: LessonActivation):
        with factory.begin() as session:
            row = request_lesson_activation(session, lesson_id, request.expires_in_seconds)
            session.flush()
            return view(row)

    @api.post("/learning/lessons/{lesson_id}/withdraw", dependencies=[Depends(owner)])
    def withdraw(lesson_id: uuid.UUID, request: LessonWithdrawal):
        with factory.begin() as session:
            return view(withdraw_lesson(session, lesson_id, request.reason))

    return api
