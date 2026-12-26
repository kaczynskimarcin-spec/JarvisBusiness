"""Permit the existing Commerce -> Performance -> Learning feedback record."""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

CONSTRAINT = "shared_experiences_kind_check"
PREVIOUS = "'plan','experience','decision','conflict','outcome','lesson','failure','improvement'"


def upgrade():
    op.drop_constraint(CONSTRAINT, "shared_experiences", type_="check")
    op.create_check_constraint(
        CONSTRAINT, "shared_experiences", f"kind IN ({PREVIOUS},'commerce_feedback')"
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM shared_experiences WHERE kind = 'commerce_feedback')")
    ):
        raise RuntimeError("Archive commerce feedback explicitly before schema downgrade")
    op.drop_constraint(CONSTRAINT, "shared_experiences", type_="check")
    op.create_check_constraint(CONSTRAINT, "shared_experiences", f"kind IN ({PREVIOUS})")
