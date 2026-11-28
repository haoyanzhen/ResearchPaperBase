"""Allow independent chapter assessment in the existing Review task slot."""

import sqlalchemy as sa
from alembic import op

revision = "0029_review_chapter_assessment"
down_revision = "0028_review_pin_deferral"
branch_labels = None
depends_on = None

TABLE = "review_generation_tasks"
CHECK = "review_generation_tasks_operation_check"


def upgrade():
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.create_check_constraint(CHECK, TABLE, "operation IN ('chapter','outline','chapter_review')")


def downgrade():
    op.execute(f"LOCK TABLE {TABLE} IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text(f"SELECT EXISTS(SELECT 1 FROM {TABLE} WHERE operation='chapter_review')")
    ):
        raise RuntimeError("Downgrade refused: chapter assessment records exist")
    op.drop_constraint(CHECK, TABLE, type_="check")
    op.create_check_constraint(CHECK, TABLE, "operation IN ('chapter','outline')")
