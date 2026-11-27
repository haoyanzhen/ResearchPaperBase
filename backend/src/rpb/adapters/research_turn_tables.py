"""Durable Research acceptance, queue and fixed-version retention dependencies."""

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from rpb.adapters.research_tables import metadata

turns = sa.Table(
    "research_turns",
    metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column(
        "project_id", sa.Uuid, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    ),
    sa.Column("session_id", sa.Uuid, nullable=False),
    sa.Column("turn_order", sa.Integer, nullable=False),
    sa.Column("knowledge_version_id", sa.Uuid, nullable=False),
    sa.Column("owner_id", sa.Uuid, nullable=False),
    sa.Column("user_message_id", sa.Uuid, nullable=False, unique=True),
    sa.Column("text", sa.Text, nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    sa.Column("attempt_id", sa.Uuid, nullable=False, unique=True),
    sa.Column("task_id", sa.Uuid, nullable=False, unique=True),
    sa.Column("status", sa.Text, nullable=False),
    sa.Column("payload", JSONB, nullable=False),
    sa.UniqueConstraint("session_id", "turn_order", name="uq_research_turn_order"),
    sa.ForeignKeyConstraint(
        ["project_id", "session_id"], ["research_sessions.project_id", "research_sessions.id"]
    ),
    sa.ForeignKeyConstraint(
        ["project_id", "knowledge_version_id"],
        ["knowledge_versions.project_id", "knowledge_versions.id"],
    ),
    sa.CheckConstraint("turn_order > 0", name="ck_research_turn_order"),
    sa.CheckConstraint(
        "status IN ('queued','running','waiting_user','succeeded','failed','cancelled')",
        name="ck_research_turn_status",
    ),
)
sa.Index(
    "uq_research_active_attempt",
    turns.c.session_id,
    unique=True,
    postgresql_where=turns.c.status.in_(["queued", "running", "waiting_user"]),
)

receipts = sa.Table(
    "research_turn_commands",
    metadata,
    sa.Column(
        "project_id", sa.Uuid, sa.ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    ),
    sa.Column("actor_id", sa.Uuid, primary_key=True),
    sa.Column("session_id", sa.Uuid, primary_key=True),
    sa.Column("operation", sa.Text, primary_key=True),
    sa.Column("key", sa.Text, primary_key=True),
    sa.Column("fingerprint", sa.Text, nullable=False),
    sa.Column("result", JSONB, nullable=False),
    sa.Column("turn_id", sa.Uuid, sa.ForeignKey("research_turns.id"), nullable=False),
    sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
)
