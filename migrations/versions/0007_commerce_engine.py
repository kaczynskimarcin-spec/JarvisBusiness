"""Immutable commerce offers and owner-authorized manual publication intents."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "commerce_offers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("artifact_id", sa.Uuid(), sa.ForeignKey("artifacts.id"), nullable=False),
        sa.Column("product_id", sa.String(36), nullable=False),
        sa.Column("previous_id", sa.Uuid(), sa.ForeignKey("commerce_offers.id")),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), unique=True, nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("platform", sa.String(32), nullable=False),
        sa.Column("snapshot_hash", sa.String(64), nullable=False),
        sa.Column("snapshot", postgresql.JSONB(), nullable=False),
        sa.Column("coordination", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("product_id", "platform", "version"),
    )
    op.create_index("ix_commerce_offers_artifact_id", "commerce_offers", ["artifact_id"])
    op.create_index("ix_commerce_offers_product_id", "commerce_offers", ["product_id"])
    op.create_table(
        "commerce_publications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("offer_id", sa.Uuid(), sa.ForeignKey("commerce_offers.id"), nullable=False),
        sa.Column(
            "approval_id", sa.Uuid(), sa.ForeignKey("approvals.id"), unique=True, nullable=False
        ),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("intent", postgresql.JSONB(), nullable=False),
        sa.Column("receipt", postgresql.JSONB()),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_commerce_publications_offer_id", "commerce_publications", ["offer_id"])


def downgrade():
    op.drop_table("commerce_publications")
    op.drop_table("commerce_offers")
