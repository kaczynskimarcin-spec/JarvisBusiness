"""Typed collaboration graph, peer communication and shared PostgreSQL experiences."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "team_tasks",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workflow_id", sa.Uuid(), sa.ForeignKey("workflows.id"), nullable=False),
        sa.Column("key", sa.String(24), nullable=False),
        sa.Column("agent_id", sa.String(64), sa.ForeignKey("agents.id"), nullable=False),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("specification", postgresql.JSONB(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("team_tasks.id")),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id"), unique=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("accepted", sa.Boolean(), nullable=False),
        sa.Column("processed", sa.Boolean(), nullable=False),
        sa.Column("depth", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("phase", sa.String(32), nullable=False),
        sa.Column("frozen_input", postgresql.JSONB()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("workflow_id", "key"),
        sa.CheckConstraint("depth BETWEEN 0 AND 4 AND revision BETWEEN 0 AND 3"),
        sa.CheckConstraint("status IN ('pending','submitted','succeeded','failed')"),
    )
    op.create_index("ix_team_tasks_workflow_id", "team_tasks", ["workflow_id"])
    op.create_table(
        "task_dependencies",
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("team_tasks.id"), primary_key=True),
        sa.Column("depends_on_id", sa.Uuid(), sa.ForeignKey("team_tasks.id"), primary_key=True),
        sa.Column("condition", sa.String(16), nullable=False),
        sa.CheckConstraint("task_id != depends_on_id"),
        sa.CheckConstraint("condition IN ('accepted','completed')"),
    )
    op.create_table(
        "agent_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workflow_id", sa.Uuid(), sa.ForeignKey("workflows.id"), nullable=False),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("team_tasks.id")),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id")),
        sa.Column("sender", sa.String(64), nullable=False),
        sa.Column("recipient", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(32), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("reply_to_id", sa.Uuid(), sa.ForeignKey("agent_messages.id")),
        sa.Column("event_key", sa.String(96), nullable=False),
        sa.Column("simulation", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("workflow_id", "event_key"),
    )
    op.create_index("ix_agent_messages_workflow_id", "agent_messages", ["workflow_id"])
    op.create_table(
        "task_conflicts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workflow_id", sa.Uuid(), sa.ForeignKey("workflows.id"), nullable=False),
        sa.Column("topic", sa.String(64), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("state", postgresql.JSONB(), nullable=False),
        sa.Column("approval_id", sa.Uuid(), sa.ForeignKey("approvals.id")),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("workflow_id", "topic"),
        sa.CheckConstraint("round BETWEEN 0 AND 3"),
        sa.CheckConstraint("status IN ('open','resolved','escalated')"),
    )
    op.create_index("ix_task_conflicts_workflow_id", "task_conflicts", ["workflow_id"])
    op.create_table(
        "shared_experiences",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("event_key", sa.String(120), nullable=False, unique=True),
        sa.Column("workflow_id", sa.Uuid(), sa.ForeignKey("workflows.id")),
        sa.Column("task_id", sa.Uuid(), sa.ForeignKey("team_tasks.id")),
        sa.Column("job_id", sa.Uuid(), sa.ForeignKey("jobs.id")),
        sa.Column("agent_id", sa.String(64), sa.ForeignKey("agents.id")),
        sa.Column("kind", sa.String(24), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("simulation", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "kind IN ('plan','experience','decision','conflict','outcome','lesson','failure')"
        ),
    )
    op.create_index(
        "ix_shared_experiences_scope", "shared_experiences", ["workflow_id", "kind", "created_at"]
    )


def downgrade():
    for table in (
        "shared_experiences",
        "task_conflicts",
        "agent_messages",
        "task_dependencies",
        "team_tasks",
    ):
        op.drop_table(table)
