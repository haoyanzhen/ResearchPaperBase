"""Store directed, qualified assertions without rewriting historical seals."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0026_scientific_assertion"
down_revision = "0025_graph_endpoint_mentions"
branch_labels = None
depends_on = None


def upgrade():
    if not any(
        c["name"] == "scientific_assertion"
        for c in sa.inspect(op.get_bind()).get_columns("knowledge_graph_edges")
    ):
        op.add_column(
            "knowledge_graph_edges",
            sa.Column("scientific_assertion", JSONB(none_as_null=True), nullable=True),
        )


def downgrade():
    op.execute("LOCK TABLE knowledge_graph_edges IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS(SELECT 1 FROM knowledge_graph_edges "
            "WHERE scientific_assertion IS NOT NULL)"
        )
    ):
        raise RuntimeError("Downgrade refused: scientific assertions exist")
    op.drop_column("knowledge_graph_edges", "scientific_assertion")
