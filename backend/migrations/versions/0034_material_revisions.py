"""Project-scoped material revisions share protected immutable knowledge objects."""

from alembic import op
import sqlalchemy as sa

revision = "0034_material_revisions"
down_revision = "0033_txt_supplements"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE knowledge_material_revisions (
        id UUID PRIMARY KEY, project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        asset_id UUID NOT NULL, run_id UUID NOT NULL, candidate_id UUID NOT NULL,
        content JSONB NOT NULL, digest TEXT NOT NULL,
        UNIQUE(project_id, id), UNIQUE(project_id, run_id, candidate_id),
        FOREIGN KEY(project_id,run_id) REFERENCES construction_runs(project_id,id)
    )""")
    op.execute("""CREATE TRIGGER immutable_update BEFORE UPDATE ON knowledge_material_revisions
        FOR EACH ROW EXECUTE FUNCTION rpb_no_artifact_update()""")
    op.execute("""CREATE TABLE knowledge_version_material_pins (
        project_id UUID NOT NULL, version_id UUID NOT NULL, material_revision_id UUID NOT NULL,
        PRIMARY KEY(project_id, version_id, material_revision_id),
        FOREIGN KEY(project_id,version_id) REFERENCES knowledge_versions(project_id,id) ON DELETE CASCADE,
        FOREIGN KEY(project_id,material_revision_id) REFERENCES knowledge_material_revisions(project_id,id)
    )""")
    op.execute("""CREATE TRIGGER immutable_material_pin BEFORE INSERT OR UPDATE OR DELETE
        ON knowledge_version_material_pins FOR EACH ROW EXECUTE FUNCTION rpb_guard_paper_pin()""")
    op.execute("""ALTER TABLE knowledge_paper_objects
        ALTER COLUMN paper_revision_id DROP NOT NULL,
        ADD COLUMN material_revision_id UUID,
        ADD CONSTRAINT fk_object_material FOREIGN KEY(project_id,material_revision_id)
            REFERENCES knowledge_material_revisions(project_id,id),
        ADD CONSTRAINT ck_object_one_revision CHECK(num_nonnulls(paper_revision_id,material_revision_id)=1),
        ADD CONSTRAINT uq_material_object_kind UNIQUE(project_id,material_revision_id,kind)""")
    op.drop_constraint("ck_chunk_source", "knowledge_chunks")
    op.create_check_constraint(
        "ck_chunk_source",
        "knowledge_chunks",
        "source_kind IN ('full_text','abstract_fallback','material_text')",
    )


def downgrade():
    op.execute("LOCK TABLE knowledge_material_revisions, knowledge_chunks IN ACCESS EXCLUSIVE MODE")
    if op.get_bind().scalar(
        sa.text("""SELECT EXISTS(SELECT FROM knowledge_material_revisions)
          OR EXISTS(SELECT FROM knowledge_chunks WHERE source_kind='material_text')""")
    ):
        raise RuntimeError("Downgrade refused: material knowledge records exist")
    op.drop_constraint("ck_chunk_source", "knowledge_chunks")
    op.create_check_constraint(
        "ck_chunk_source", "knowledge_chunks", "source_kind IN ('full_text','abstract_fallback')"
    )
    op.execute("""ALTER TABLE knowledge_paper_objects DROP COLUMN material_revision_id,
        ALTER COLUMN paper_revision_id SET NOT NULL""")
    op.drop_table("knowledge_version_material_pins")
    op.drop_table("knowledge_material_revisions")
