"""Immutable version-bound evidence identities registered by Research."""

import sqlalchemy as sa
from alembic import op

revision = "0022_research_evidence"
down_revision = "0021_research_turns"
branch_labels = None
depends_on = None


def upgrade():
    from rpb.adapters.knowledge_evidence_tables import evidence

    evidence.create(op.get_bind())
    op.execute("""CREATE FUNCTION rpb_evidence_immutable() RETURNS trigger AS $$
        BEGIN
            IF TG_OP='DELETE' AND pg_trigger_depth()>1 THEN RETURN OLD; END IF;
            RAISE EXCEPTION 'registered evidence is immutable';
        END; $$ LANGUAGE plpgsql""")
    op.execute("""CREATE TRIGGER evidence_immutable BEFORE UPDATE OR DELETE ON knowledge_evidence
        FOR EACH ROW EXECUTE FUNCTION rpb_evidence_immutable()""")


def downgrade():
    op.execute("LOCK TABLE knowledge_evidence IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(sa.text("SELECT EXISTS(SELECT 1 FROM knowledge_evidence)")):
        raise RuntimeError("Research evidence downgrade refused: table contains data")
    op.drop_table("knowledge_evidence")
    op.execute("DROP FUNCTION rpb_evidence_immutable()")
