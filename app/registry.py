import hashlib
import uuid

from sqlalchemy import func, select

from app.budget import ensure_account
from app.errors import DomainError
from app.models import Agent, Approval, AuditEvent, PromptVersion


def audit(session, event, resource, *, actor="owner", job_id=None, details=None):
    session.add(
        AuditEvent(
            event=event,
            resource_id=str(resource),
            actor=actor,
            job_id=job_id,
            details=details or {},
        )
    )


def get_agent(session, agent_id, lock=False):
    query = select(Agent).where(Agent.id == agent_id)
    if lock:
        query = query.with_for_update()
    agent = session.scalar(query)
    if agent is None:
        raise DomainError("agent_not_found", 404)
    return agent


def create_agent(session, request):
    from app.tools import TOOL_NAMES

    if set(request.allowed_tools) - TOOL_NAMES:
        raise DomainError("unknown_tool", 422)
    if session.get(Agent, request.id):
        raise DomainError("agent_exists")
    data = request.model_dump(exclude={"budget_limit_usd"})
    agent = Agent(**data)
    session.add(agent)
    session.flush()
    ensure_account(session, "system")
    ensure_account(session, f"agent:{agent.id}", request.budget_limit_usd)
    audit(session, "agent.created", agent.id)
    return agent


def create_prompt(session, agent_id, request):
    get_agent(session, agent_id, lock=True)
    version = (
        session.scalar(
            select(func.max(PromptVersion.version)).where(PromptVersion.agent_id == agent_id)
        )
        or 0
    ) + 1
    prompt = PromptVersion(
        id=uuid.uuid4(),
        agent_id=agent_id,
        version=version,
        content=request.content,
        change_note=request.change_note,
        content_hash=hashlib.sha256(request.content.encode()).hexdigest(),
    )
    session.add(prompt)
    session.flush()
    audit(session, "prompt.created", prompt.id, details={"agent_id": agent_id, "version": version})
    return prompt


def request_activation(session, agent_id, prompt_id, ttl):
    from datetime import timedelta

    agent = get_agent(session, agent_id)
    prompt = session.get(PromptVersion, prompt_id)
    if prompt is None or prompt.agent_id != agent_id:
        raise DomainError("prompt_not_found", 404)
    approval = Approval(
        id=uuid.uuid4(),
        kind="prompt_activation",
        payload={
            "agent_id": agent_id,
            "prompt_id": str(prompt_id),
            "prompt_revision": agent.prompt_revision,
            "previous_prompt_id": str(agent.active_prompt_id) if agent.active_prompt_id else None,
        },
        expires_at=session.scalar(select(func.now())) + timedelta(seconds=ttl),
    )
    session.add(approval)
    audit(session, "prompt.activation_requested", approval.id, actor="caller")
    return approval
