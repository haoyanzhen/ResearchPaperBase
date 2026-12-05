"""Mark alternate TXT sources already recorded by successful material publications."""

from alembic import op

revision = "0035_duplicate_uploads"
down_revision = "0034_material_revisions"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""CREATE TABLE material_candidate_sources (
        project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        asset_id UUID NOT NULL, supplement_id UUID NOT NULL,
        input_revision UUID NOT NULL, document_asset_id UUID NOT NULL,
        PRIMARY KEY(project_id, asset_id, supplement_id, input_revision)
    )""")
    op.execute("""INSERT INTO material_candidate_sources
        SELECT DISTINCT run.project_id, (source->>'asset_id')::uuid,
            (source->>'supplement_id')::uuid,
            (source->>'input_revision')::uuid, (source->>'document_asset_id')::uuid
        FROM construction_runs run
        CROSS JOIN LATERAL jsonb_array_elements(run.payload->'candidate_sources') source
        WHERE run.status = 'succeeded' ON CONFLICT DO NOTHING""")
    op.execute("""UPDATE construction_txt_supplements AS upload
        SET supplement = supplement || jsonb_build_object(
            'inclusion_status', 'duplicate', 'revision', gen_random_uuid(), 'updated_at', now())
        FROM construction_runs AS run
        CROSS JOIN LATERAL jsonb_array_elements(run.payload->'candidate_sources') AS source
        WHERE run.status = 'succeeded' AND run.project_id = upload.project_id
          AND upload.supplement->>'inclusion_status' = 'processing'
          AND upload.supplement->>'assigned_run_id' = run.id::text
          AND upload.supplement->>'published_version_id' IS NULL
          AND source->>'supplement_id' = upload.id::text
          AND source->>'input_revision' = upload.supplement->>'input_revision'""")


def downgrade():
    op.execute("""DO $$ BEGIN
        IF EXISTS (SELECT FROM material_candidate_sources s WHERE NOT EXISTS (
            SELECT FROM construction_runs r,
                jsonb_array_elements(r.payload->'candidate_sources') src
            WHERE r.project_id=s.project_id AND r.status='succeeded'
              AND src->>'asset_id'=s.asset_id::text
              AND src->>'supplement_id'=s.supplement_id::text
              AND src->>'input_revision'=s.input_revision::text
        )) THEN RAISE EXCEPTION 'Standalone material candidate sources require migration 0035';
        END IF;
    END $$""")
    op.drop_table("material_candidate_sources")
    op.execute("""UPDATE construction_txt_supplements
        SET supplement = supplement || jsonb_build_object(
            'inclusion_status', 'processing', 'revision', gen_random_uuid(), 'updated_at', now())
        WHERE supplement->>'inclusion_status' = 'duplicate'""")
