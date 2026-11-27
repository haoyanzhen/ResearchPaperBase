"""Atomic research turn acceptance and immutable version dependencies."""

import sqlalchemy as sa
from alembic import op

revision = "0021_research_turns"
down_revision = "0020_research_sessions"
branch_labels = None
depends_on = None


def upgrade():
    from rpb.adapters.research_turn_tables import receipts, turns

    turns.create(op.get_bind())
    receipts.create(op.get_bind())


def downgrade():
    for name in ("research_turn_commands", "research_turns"):
        op.execute(f"LOCK TABLE {name} IN ACCESS EXCLUSIVE MODE")
        if op.get_bind().scalar(sa.text(f"SELECT EXISTS(SELECT 1 FROM {name})")):
            raise RuntimeError("Research turn downgrade refused: table contains data")
    op.drop_table("research_turn_commands")
    op.drop_table("research_turns")
