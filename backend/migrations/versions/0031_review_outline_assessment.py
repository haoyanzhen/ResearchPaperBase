"""Allow an independent assessment of an existing outline."""

import sqlalchemy as sa
from alembic import op

revision = "0031_review_outline_assessment"
down_revision = "0030_review_final_tasks"
branch_labels = None
depends_on = None

TABLE = "review_generation_tasks"
CHECK = "review_generation_tasks_operation_check"


def upgrade():
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.create_check_constraint(
        CHECK,
        TABLE,
        "operation IN ('chapter','outline','chapter_review','finalize',"
        "'final_review','outline_review')",
    )


def downgrade():
    op.execute(f"LOCK TABLE {TABLE} IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text(f"SELECT EXISTS(SELECT 1 FROM {TABLE} WHERE operation='outline_review')")
    ):
        raise RuntimeError("Downgrade refused: outline review records exist")
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.create_check_constraint(
        CHECK,
        TABLE,
        "operation IN ('chapter','outline','chapter_review','finalize','final_review')",
    )
