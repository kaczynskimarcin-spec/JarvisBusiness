"""Authenticated team collaboration endpoints; mutations retain owner authorization."""

import hashlib
import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Header, Query
from sqlalchemy import func, inspect, select

from app.collaboration import add_tasks, send_message
from app.collaboration_contracts import MessageCreate, TaskBatch
from app.errors import DomainError
from app.models import (
    AgentMessage,
    SharedExperience,
    TaskConflict,
    TaskDependency,
    TeamTask,
    Workflow,
)


def view(row):
    return {col.key: getattr(row, col.key) for col in inspect(type(row)).columns}


def workflow_for(session, workflow_id, *, mutation=False, allow_paused=False):
    statement = select(Workflow).where(Workflow.id == workflow_id)
    workflow = session.scalar(statement.with_for_update(key_share=True) if mutation else statement)
    if workflow is None:
        raise DomainError("workflow_not_found", 404)
    allowed = {"running", "paused"} if allow_paused else {"running"}
    if mutation and (
        workflow.brief.get("orchestration") != "adaptive" or workflow.status not in allowed
    ):
        raise DomainError("adaptive_workflow_not_running", 409)
    return workflow


def router(factory, owner):
    api = APIRouter()

    @api.get("/workflows/{workflow_id}/tasks")
    def tasks(workflow_id: uuid.UUID):
        with factory() as session:
            workflow_for(session, workflow_id)
            rows = session.scalars(
                select(TeamTask)
                .where(TeamTask.workflow_id == workflow_id)
                .order_by(TeamTask.created_at, TeamTask.id)
            ).all()
            edges = session.scalars(
                select(TaskDependency)
                .join(TeamTask, TeamTask.id == TaskDependency.task_id)
                .where(TeamTask.workflow_id == workflow_id)
            ).all()
            return {"tasks": [view(t) for t in rows], "dependencies": [view(e) for e in edges]}

    @api.post("/workflows/{workflow_id}/tasks", dependencies=[Depends(owner)])
    def propose(workflow_id: uuid.UUID, request: TaskBatch):
        with factory.begin() as session:
            workflow = workflow_for(session, workflow_id, mutation=True)
            return [view(t) for t in add_tasks(session, workflow, request.tasks)]

    @api.get("/workflows/{workflow_id}/messages")
    def messages(workflow_id: uuid.UUID, limit: int = Query(default=50, ge=1, le=128)):
        with factory() as session:
            workflow_for(session, workflow_id)
            return [
                view(m)
                for m in session.scalars(
                    select(AgentMessage)
                    .where(AgentMessage.workflow_id == workflow_id)
                    .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
                    .limit(limit)
                )
            ]

    @api.post("/workflows/{workflow_id}/messages", dependencies=[Depends(owner)])
    def message(
        workflow_id: uuid.UUID,
        request: MessageCreate,
        idempotency_key: str = Header(min_length=8, max_length=128),
    ):
        with factory.begin() as session:
            workflow = workflow_for(session, workflow_id, mutation=True, allow_paused=True)
            task = (
                session.scalar(
                    select(TeamTask).where(
                        TeamTask.workflow_id == workflow_id, TeamTask.key == request.task_key
                    )
                )
                if request.task_key
                else None
            )
            if request.task_key and task is None:
                raise DomainError("task_not_found", 404)
            key = "owner:" + hashlib.sha256(idempotency_key.encode()).hexdigest()
            row = send_message(session, workflow, "owner", request, key, task=task)
            session.flush()
            return view(row)

    @api.get("/workflows/{workflow_id}/conflicts")
    def conflicts(workflow_id: uuid.UUID):
        with factory() as session:
            workflow_for(session, workflow_id)
            return [
                view(c)
                for c in session.scalars(
                    select(TaskConflict)
                    .where(TaskConflict.workflow_id == workflow_id)
                    .order_by(TaskConflict.created_at)
                )
            ]

    @api.get("/owner/recommendations", dependencies=[Depends(owner)])
    def recommendations(limit: int = Query(default=30, ge=1, le=100)):
        with factory() as session:
            return [
                view(m)
                for m in session.scalars(
                    select(AgentMessage)
                    .where(
                        AgentMessage.recipient == "owner",
                        AgentMessage.kind == "owner_recommendation",
                    )
                    .order_by(AgentMessage.created_at.desc(), AgentMessage.id.desc())
                    .limit(limit)
                )
            ]

    @api.get("/shared-experiences")
    def memory(
        workflow_id: uuid.UUID | None = None,
        kind: str | None = Query(default=None, max_length=24),
        include_simulated: bool = False,
        state: Literal["simulation", "hypothesis", "confirmed"] | None = None,
        limit: int = Query(default=30, ge=1, le=100),
    ):
        with factory() as session:
            statement = select(SharedExperience)
            if workflow_id is not None:
                workflow_for(session, workflow_id)
                statement = statement.where(SharedExperience.workflow_id == workflow_id)
            if kind is not None:
                statement = statement.where(SharedExperience.kind == kind)
            if not include_simulated:
                statement = statement.where(SharedExperience.simulation.is_(False))
            if state == "simulation":
                statement = statement.where(SharedExperience.simulation.is_(True))
            elif state is not None:
                statement = statement.where(
                    SharedExperience.simulation.is_(False),
                    func.coalesce(SharedExperience.content["record_state"].astext, "hypothesis")
                    == state,
                )
            return [
                {
                    **view(e),
                    "record_state": "simulation"
                    if e.simulation
                    else e.content.get("record_state", "hypothesis"),
                }
                for e in session.scalars(
                    statement.order_by(
                        SharedExperience.created_at.desc(), SharedExperience.id.desc()
                    ).limit(limit)
                )
            ]

    return api
