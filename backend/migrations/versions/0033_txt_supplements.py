"""Durable Project-scoped TXT supplement intake and preparation queue."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0033_txt_supplements"
down_revision = "0032_review_final_components"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "construction_txt_supplements",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column(
            "project_id", sa.Uuid, sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("actor_id", sa.Uuid, nullable=False),
        sa.Column("command_key", sa.Text, nullable=False),
        sa.Column("fingerprint", sa.Text, nullable=False),
        sa.Column("request_id", sa.Uuid, nullable=False),
        sa.Column("task_id", sa.Uuid, nullable=False, unique=True),
        sa.Column("authority_epoch", sa.BigInteger, nullable=False),
        sa.Column("content", sa.LargeBinary, nullable=False),
        sa.Column("prepared", JSONB),
        sa.Column("signing_key", sa.Text, nullable=False),
        sa.Column("decisions", JSONB, nullable=False),
        sa.Column("digest", sa.Text, nullable=False),
        sa.Column("filename", sa.Text, nullable=False),
        sa.Column("supplement", JSONB, nullable=False),
        sa.Column("task", JSONB, nullable=False),
        sa.Column("events", JSONB, nullable=False),
        sa.UniqueConstraint("actor_id", "project_id", "command_key"),
        sa.CheckConstraint("octet_length(content) <= 52428800"),
    )


def downgrade():
    op.execute("LOCK TABLE construction_txt_supplements IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM construction_txt_supplements)")):
        raise RuntimeError("Downgrade refused: supplement records exist")
    op.drop_table("construction_txt_supplements")
