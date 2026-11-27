"""Preserve per-chunk partial graph validation without changing legacy seals."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0023_graph_validation_report"
down_revision = "0022_research_evidence"
branch_labels = None
depends_on = None


def upgrade():
    # Early migrations create tables from current metadata in clean installations.
    columns = sa.inspect(op.get_bind()).get_columns("knowledge_graph_extractions")
    if not any(c["name"] == "validation_report" for c in columns):
        op.add_column(
            "knowledge_graph_extractions",
            sa.Column("validation_report", JSONB(none_as_null=True), nullable=True),
        )


def downgrade():
    op.execute("LOCK TABLE knowledge_graph_extractions IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text(
            "SELECT EXISTS(SELECT 1 FROM knowledge_graph_extractions "
            "WHERE validation_report IS NOT NULL)"
        )
    ):
        raise RuntimeError("Graph audit downgrade refused: validation reports exist")
    op.drop_column("knowledge_graph_extractions", "validation_report")
