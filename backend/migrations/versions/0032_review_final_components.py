"""Allow scoped final component generation tasks."""

import sqlalchemy as sa
from alembic import op

revision = "0032_review_final_components"
down_revision = "0031_review_outline_assessment"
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
        "'final_review','outline_review','final_components')",
    )


def downgrade():
    op.execute(f"LOCK TABLE {TABLE} IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text(f"SELECT EXISTS(SELECT 1 FROM {TABLE} WHERE operation='final_components')")
    ):
        raise RuntimeError("Downgrade refused: final component records exist")
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.create_check_constraint(
        CHECK,
        TABLE,
        "operation IN ('chapter','outline','chapter_review','finalize',"
        "'final_review','outline_review')",
    )
