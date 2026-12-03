"""Review-owned runs, immutable execution pins and command receipts."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from rpb.adapters.knowledge_tables import metadata

runs = sa.Table(
    "review_runs",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column(
        "project_id", sa.Uuid, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    ),
    sa.Column("revision", sa.Uuid, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("data", JSONB, nullable=False),
    sa.UniqueConstraint("project_id", "id"),
)
tasks = sa.Table(
    "review_generation_tasks",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("project_id", sa.Uuid, nullable=False),
    sa.Column("owner_id", sa.Uuid, nullable=False),
    sa.Column("run_id", sa.Uuid, nullable=False),
    sa.Column("chapter_id", sa.Uuid),
    sa.Column("knowledge_version_id", sa.Uuid, nullable=False),
    sa.Column("attempt_id", sa.Uuid, nullable=False, unique=True),
    sa.Column("operation", sa.Text, nullable=False),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("data", JSONB, nullable=False),
    sa.ForeignKeyConstraint(
        ["project_id", "run_id"], ["review_runs.project_id", "review_runs.id"], ondelete="CASCADE"
    ),
    sa.ForeignKeyConstraint(
        ["project_id", "knowledge_version_id"],
        ["knowledge_versions.project_id", "knowledge_versions.id"],
        deferrable=True,
        initially="DEFERRED",
    ),
    sa.CheckConstraint(
        "operation IN ('chapter','outline','chapter_review','finalize',"
        "'final_review','outline_review','final_components')"
    ),
    sa.CheckConstraint("status IN ('queued','running','succeeded','failed','cancelled')"),
)
sa.Index(
    "uq_review_active_chapter",
    tasks.c.run_id,
    tasks.c.chapter_id,
    unique=True,
    postgresql_where=tasks.c.status.in_(("queued", "running")),
)
sa.Index(
    "uq_review_active_outline",
    tasks.c.run_id,
    unique=True,
    postgresql_where=sa.and_(
        tasks.c.chapter_id.is_(None), tasks.c.status.in_(("queued", "running"))
    ),
)
commands = sa.Table(
    "review_commands",
    metadata,
    sa.Column(
        "project_id", sa.Uuid, sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    ),
    sa.Column("actor_id", sa.Uuid, primary_key=True),
    sa.Column("scope", sa.Text, primary_key=True),
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("fingerprint", sa.Text, nullable=False),
    sa.Column("result", JSONB, nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
)
