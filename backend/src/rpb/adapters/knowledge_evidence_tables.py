import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from rpb.adapters.knowledge_tables import metadata

evidence = sa.Table(
    "knowledge_evidence",
    metadata,
    sa.Column(
        "project_id", sa.Uuid, sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    ),
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("knowledge_version_id", sa.Uuid, nullable=False),
    sa.Column("body", JSONB, nullable=False),
    sa.Column("body_digest", sa.Text, nullable=False),
    sa.Column("excerpt_digest", sa.Text, nullable=False),
    sa.ForeignKeyConstraint(
        ["project_id", "knowledge_version_id"],
        ["knowledge_versions.project_id", "knowledge_versions.id"],
        name="fk_evidence_version",
    ),
)
