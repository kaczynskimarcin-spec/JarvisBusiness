"""Allow the improvement records already written by the Learning pipeline."""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

CONSTRAINT = "shared_experiences_kind_check"
LEGACY = "'plan','experience','decision','conflict','outcome','lesson','failure'"


def upgrade():
    op.drop_constraint(CONSTRAINT, "shared_experiences", type_="check")
    op.create_check_constraint(
        CONSTRAINT, "shared_experiences", f"kind IN ({LEGACY},'improvement')"
    )


def downgrade():
    # Never discard versioned improvements to make an older schema fit.
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS (SELECT 1 FROM shared_experiences WHERE kind = 'improvement')")
    ):
        raise RuntimeError("Archive improvement records explicitly before schema downgrade")
    op.drop_constraint(CONSTRAINT, "shared_experiences", type_="check")
    op.create_check_constraint(CONSTRAINT, "shared_experiences", f"kind IN ({LEGACY})")
