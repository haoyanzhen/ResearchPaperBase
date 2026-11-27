"""Immutable source-bound table structures; no publication bypass."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

from rpb.adapters.knowledge_table_storage import table_manifests

revision = "0024_table_manifests"
down_revision = "0023_graph_validation_report"
branch_labels = None
depends_on = None


def upgrade():
    table_manifests.create(op.get_bind(), checkfirst=True)
    if not any(
        c["name"] == "table_structure"
        for c in sa.inspect(op.get_bind()).get_columns("knowledge_chunks")
    ):
        op.add_column(
            "knowledge_chunks",
            sa.Column("table_structure", JSONB(none_as_null=True), nullable=True),
        )


def downgrade():
    op.execute("LOCK TABLE knowledge_table_manifests IN ACCESS EXCLUSIVE MODE")
    op.execute("LOCK TABLE knowledge_chunks IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.select(sa.func.count()).select_from(table_manifests)):
        raise RuntimeError("Table manifest downgrade refused: source records exist")
    if op.get_bind().scalar(
        sa.text("SELECT EXISTS(SELECT 1 FROM knowledge_chunks WHERE table_structure IS NOT NULL)")
    ):
        raise RuntimeError("Table manifest downgrade refused: chunk associations exist")
    op.drop_column("knowledge_chunks", "table_structure")
    table_manifests.drop(op.get_bind())
