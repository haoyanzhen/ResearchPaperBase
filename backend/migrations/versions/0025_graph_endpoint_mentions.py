"""Preserve relation-local mention label references without rewriting historical seals."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0025_graph_endpoint_mentions"
down_revision = "0024_table_manifests"
branch_labels = None
depends_on = None


def upgrade():
    if not any(
        c["name"] == "endpoint_mentions"
        for c in sa.inspect(op.get_bind()).get_columns("knowledge_graph_edges")
    ):
        op.add_column(
            "knowledge_graph_edges",
            sa.Column("endpoint_mentions", JSONB(none_as_null=True), nullable=True),
        )


def downgrade():
    op.execute("LOCK TABLE knowledge_graph_edges IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS(SELECT 1 FROM knowledge_graph_edges WHERE endpoint_mentions IS NOT NULL)"
        )
    ):
        raise RuntimeError("Mention downgrade refused: endpoint evidence exists")
    op.drop_column("knowledge_graph_edges", "endpoint_mentions")
