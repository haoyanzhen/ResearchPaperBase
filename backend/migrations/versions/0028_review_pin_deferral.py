"""Check Review version pins after all same-transaction Project cascades."""
from alembic import op

revision = "0028_review_pin_deferral"
down_revision = "0027_review_runs"
branch_labels = None
depends_on = None

PIN = "review_generation_tasks_project_id_knowledge_version_id_fkey"


def upgrade():
    op.execute(
        f"ALTER TABLE review_generation_tasks ALTER CONSTRAINT {PIN} DEFERRABLE INITIALLY DEFERRED"
    )


def downgrade():
    op.execute(f"ALTER TABLE review_generation_tasks ALTER CONSTRAINT {PIN} NOT DEFERRABLE")
