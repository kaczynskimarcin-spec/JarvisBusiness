"""agent engine budgets approvals and business workflow

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("jobs_status_check", "jobs", type_="check")
    op.create_check_constraint(
        "ck_jobs_status",
        "jobs",
        "status IN ('queued','running','retrying','succeeded','failed',"
        "'waiting_approval','paused')",
    )
    op.drop_constraint("ck_mock_zero_cost", "cost_entries", type_="check")
    op.create_check_constraint("ck_nonnegative_cost", "cost_entries", "amount >= 0")
    op.create_table(
        "agents",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("policy_revision", sa.Integer(), nullable=False),
        sa.Column("prompt_revision", sa.Integer(), nullable=False),
        sa.Column("permissions", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("allowed_tools", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("allowed_providers", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("task_limit_usd", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False),
        sa.Column("active_prompt_id", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "budget_accounts",
        sa.Column("key", sa.String(length=128), nullable=False),
        sa.Column("limit_usd", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("held_usd", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("spent_usd", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("blocked", sa.Boolean(), nullable=False),
        sa.CheckConstraint(
            "limit_usd >= 0 AND held_usd >= 0 AND spent_usd >= 0", name="ck_budget_nonnegative"
        ),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_table(
        "model_routes",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("complexity", sa.Integer(), nullable=False),
        sa.Column("input_per_million", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("cached_input_per_million", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("output_per_million", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("max_input_tokens", sa.Integer(), nullable=False),
        sa.Column("max_output_tokens", sa.Integer(), nullable=False),
        sa.Column("priority", sa.Integer(), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("price_valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "schedules",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("cron", sa.String(length=64), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("template", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("approval_id", sa.Uuid(), nullable=True),
        sa.Column("last_tick", sa.DateTime(timezone=True), nullable=True),
        sa.Column("min_interval_seconds", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_table(
        "source_observations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("niche", sa.String(length=128), nullable=False),
        sa.Column("url", sa.String(length=2048), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("evidence_type", sa.String(length=32), nullable=False),
        sa.Column("reliability", sa.String(length=16), nullable=False),
        sa.Column("provenance", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "retrieved_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("fingerprint"),
    )
    op.create_index(
        op.f("ix_source_observations_niche"), "source_observations", ["niche"], unique=False
    )
    op.create_table(
        "workflows",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("request_hash", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("brief", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("max_steps", sa.Integer(), nullable=False),
        sa.Column("max_cost_usd", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("spent_usd", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("gate_approval_id", sa.Uuid(), nullable=True),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("deadline", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_table(
        "prompt_versions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("change_note", sa.String(length=1000), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent_id", "version"),
    )
    op.create_table(
        "agent_memories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.String(length=64), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=True),
        sa.Column("content", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id"),
    )
    op.create_index(
        op.f("ix_agent_memories_agent_id"), "agent_memories", ["agent_id"], unique=False
    )
    op.create_table(
        "approvals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.String(length=1000), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected','expired')", name="ck_approval_status"
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_approvals_job_id"), "approvals", ["job_id"], unique=False)
    op.create_table(
        "artifacts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=True),
        sa.Column("name", sa.String(length=128), nullable=False),
        sa.Column("media_type", sa.String(length=64), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("manifest", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("qa", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id"),
    )
    op.create_index(op.f("ix_artifacts_workflow_id"), "artifacts", ["workflow_id"], unique=False)
    op.create_table(
        "learning_proposals",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("source_job_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.String(length=64), nullable=False),
        sa.Column("prompt_id", sa.Uuid(), nullable=False),
        sa.Column("hypothesis", sa.Text(), nullable=False),
        sa.Column("review_verdict", sa.String(length=16), nullable=False),
        sa.Column("evaluation", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
        ),
        sa.ForeignKeyConstraint(
            ["prompt_id"],
            ["prompt_versions.id"],
        ),
        sa.ForeignKeyConstraint(
            ["source_job_id"],
            ["jobs.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("prompt_id"),
    )
    op.create_index(
        op.f("ix_learning_proposals_source_job_id"),
        "learning_proposals",
        ["source_job_id"],
        unique=False,
    )
    op.create_table(
        "workflow_stages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workflow_id", sa.Uuid(), nullable=False),
        sa.Column("stage", sa.String(length=32), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["workflow_id"],
            ["workflows.id"],
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id"),
        sa.UniqueConstraint("workflow_id", "stage"),
    )
    op.create_index(
        op.f("ix_workflow_stages_workflow_id"), "workflow_stages", ["workflow_id"], unique=False
    )
    op.create_table(
        "budget_reservations",
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("agent_id", sa.String(length=64), nullable=False),
        sa.Column("amount_usd", sa.Numeric(precision=18, scale=8), nullable=False),
        sa.Column("actual_usd", sa.Numeric(precision=18, scale=8), nullable=True),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("call_started", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('held','settled','uncertain')", name="ck_reservation_status"
        ),
        sa.CheckConstraint("amount_usd >= 0", name="ck_reservation_nonnegative"),
        sa.ForeignKeyConstraint(
            ["agent_id"],
            ["agents.id"],
        ),
        sa.ForeignKeyConstraint(
            ["job_id"],
            ["jobs.id"],
        ),
        sa.ForeignKeyConstraint(
            ["run_id"],
            ["runs.id"],
        ),
        sa.PrimaryKeyConstraint("run_id"),
    )
    op.create_index(
        op.f("ix_budget_reservations_job_id"), "budget_reservations", ["job_id"], unique=False
    )
    op.add_column(
        "audit_events",
        sa.Column("actor", sa.String(length=32), server_default="worker", nullable=False),
    )
    op.add_column("audit_events", sa.Column("resource_id", sa.String(length=128), nullable=True))
    op.alter_column("audit_events", "job_id", existing_type=sa.UUID(), nullable=True)
    op.create_index(
        op.f("ix_audit_events_resource_id"), "audit_events", ["resource_id"], unique=False
    )
    op.add_column(
        "cost_entries",
        sa.Column("state", sa.String(length=16), server_default="known", nullable=False),
    )
    op.alter_column(
        "cost_entries", "amount", existing_type=sa.NUMERIC(precision=18, scale=8), nullable=True
    )
    op.add_column("jobs", sa.Column("agent_id", sa.String(length=64), nullable=True))
    op.add_column(
        "jobs",
        sa.Column("execution_snapshot", postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    )
    op.add_column("jobs", sa.Column("approval_id", sa.Uuid(), nullable=True))
    op.add_column(
        "jobs", sa.Column("cancel_requested", sa.Boolean(), server_default="false", nullable=False)
    )
    op.create_foreign_key("fk_jobs_agent", "jobs", "agents", ["agent_id"], ["id"])
    op.add_column("runs", sa.Column("agent_id", sa.String(length=64), nullable=True))
    op.add_column("runs", sa.Column("prompt_id", sa.Uuid(), nullable=True))
    op.add_column("runs", sa.Column("instruction_hash", sa.String(length=64), nullable=True))
    op.add_column(
        "runs",
        sa.Column(
            "usage", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
    )
    op.add_column(
        "runs", sa.Column("result", postgresql.JSONB(astext_type=sa.Text()), nullable=True)
    )
    op.add_column("runs", sa.Column("provider_response_id", sa.String(length=128), nullable=True))
    op.create_foreign_key("fk_runs_agent", "runs", "agents", ["agent_id"], ["id"])
    op.create_foreign_key("fk_runs_prompt", "runs", "prompt_versions", ["prompt_id"], ["id"])
    op.execute("""CREATE FUNCTION immutable_prompt_version() RETURNS trigger AS $$
        BEGIN RAISE EXCEPTION 'Prompt versions are immutable'; END;
        $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER prompt_versions_immutable BEFORE UPDATE OR DELETE
        ON prompt_versions FOR EACH ROW EXECUTE FUNCTION immutable_prompt_version()""")


def downgrade():
    bind = op.get_bind()
    if bind.execute(sa.text("SELECT EXISTS (SELECT 1 FROM agents)")).scalar():
        raise RuntimeError(
            "Stage-two data exists; restore a verified backup instead of destructive downgrade"
        )
    op.execute("DROP TRIGGER prompt_versions_immutable ON prompt_versions")
    op.execute("DROP FUNCTION immutable_prompt_version()")
    op.drop_constraint("fk_runs_prompt", "runs", type_="foreignkey")
    op.drop_constraint("fk_runs_agent", "runs", type_="foreignkey")
    op.drop_column("runs", "provider_response_id")
    op.drop_column("runs", "result")
    op.drop_column("runs", "usage")
    op.drop_column("runs", "instruction_hash")
    op.drop_column("runs", "prompt_id")
    op.drop_column("runs", "agent_id")
    op.drop_constraint("fk_jobs_agent", "jobs", type_="foreignkey")
    op.drop_column("jobs", "approval_id")
    op.drop_column("jobs", "cancel_requested")
    op.drop_column("jobs", "execution_snapshot")
    op.drop_column("jobs", "agent_id")
    op.alter_column(
        "cost_entries", "amount", existing_type=sa.NUMERIC(precision=18, scale=8), nullable=False
    )
    op.drop_column("cost_entries", "state")
    op.drop_index(op.f("ix_audit_events_resource_id"), table_name="audit_events")
    op.alter_column("audit_events", "job_id", existing_type=sa.UUID(), nullable=False)
    op.drop_column("audit_events", "resource_id")
    op.drop_column("audit_events", "actor")
    op.drop_index(op.f("ix_budget_reservations_job_id"), table_name="budget_reservations")
    op.drop_table("budget_reservations")
    op.drop_index(op.f("ix_workflow_stages_workflow_id"), table_name="workflow_stages")
    op.drop_table("workflow_stages")
    op.drop_index(op.f("ix_learning_proposals_source_job_id"), table_name="learning_proposals")
    op.drop_table("learning_proposals")
    op.drop_index(op.f("ix_artifacts_workflow_id"), table_name="artifacts")
    op.drop_table("artifacts")
    op.drop_index(op.f("ix_approvals_job_id"), table_name="approvals")
    op.drop_table("approvals")
    op.drop_index(op.f("ix_agent_memories_agent_id"), table_name="agent_memories")
    op.drop_table("agent_memories")
    op.drop_table("prompt_versions")
    op.drop_table("workflows")
    op.drop_index(op.f("ix_source_observations_niche"), table_name="source_observations")
    op.drop_table("source_observations")
    op.drop_table("schedules")
    op.drop_table("model_routes")
    op.drop_table("budget_accounts")
    op.drop_table("agents")
    op.drop_constraint("ck_jobs_status", "jobs", type_="check")
    op.create_check_constraint(
        "jobs_status_check",
        "jobs",
        "status IN ('queued','running','retrying','succeeded','failed')",
    )
    op.drop_constraint("ck_nonnegative_cost", "cost_entries", type_="check")
    op.create_check_constraint("ck_mock_zero_cost", "cost_entries", "amount = 0")
