"""Review-owned editable runs with immutable task-to-version dependencies."""

import sqlalchemy as sa
from alembic import op

revision = "0027_review_runs"
down_revision = "0026_scientific_assertion"
branch_labels = None
depends_on = None


def upgrade():
    from rpb.adapters.review_tables import commands, runs, tasks

    for table in (runs, tasks, commands):
        table.create(op.get_bind())


def downgrade():
    for name in ("review_commands", "review_generation_tasks", "review_runs"):
        op.execute(f"LOCK TABLE {name} IN ACCESS EXCLUSIVE MODE")
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS(SELECT 1 FROM {name})")):
            raise RuntimeError("Downgrade refused: Review records exist")
    for name in ("review_commands", "review_generation_tasks", "review_runs"):
        op.drop_table(name)
