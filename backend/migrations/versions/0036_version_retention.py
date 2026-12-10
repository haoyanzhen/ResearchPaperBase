"""Retain immutable publication facts while retiring independently reclaimable artifacts."""

from alembic import op

revision = "0036_version_retention"
down_revision = "0035_duplicate_uploads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TABLE knowledge_version_retention (
        project_id UUID NOT NULL,
        version_id UUID NOT NULL,
        unprotected_since TIMESTAMPTZ NOT NULL,
        retired_at TIMESTAMPTZ,
        PRIMARY KEY (project_id, version_id),
        FOREIGN KEY (project_id, version_id)
            REFERENCES knowledge_versions(project_id, id) ON DELETE CASCADE
    )""")
    op.execute("""CREATE TABLE knowledge_retired_files (
        project_id UUID NOT NULL,
        object_id UUID NOT NULL,
        removed_at TIMESTAMPTZ,
        PRIMARY KEY (project_id, object_id),
        FOREIGN KEY (project_id, object_id)
            REFERENCES knowledge_paper_objects(project_id, id) ON DELETE CASCADE
    )""")
    op.execute("""CREATE FUNCTION rpb_guard_version_retirement() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.retired_at IS NULL OR pg_trigger_depth() > 1 THEN RETURN OLD; END IF;
                RAISE EXCEPTION 'retired knowledge cannot become readable again';
            END IF;
            IF TG_OP = 'INSERT' THEN
                IF NEW.retired_at IS NOT NULL THEN
                    RAISE EXCEPTION 'record an unprotected observation before retirement';
                END IF;
                IF NOT EXISTS (SELECT 1 FROM knowledge_versions
                    WHERE project_id = NEW.project_id AND sealed
                    AND base_version_id = NEW.version_id
                    AND published_at <= NEW.unprotected_since
                ) THEN RAISE EXCEPTION 'knowledge version remains protected'; END IF;
                RETURN NEW;
            END IF;
            PERFORM 1 FROM projects WHERE id = NEW.project_id FOR UPDATE;
            IF NEW.project_id <> OLD.project_id OR NEW.version_id <> OLD.version_id
                OR NEW.unprotected_since <> OLD.unprotected_since
                OR OLD.retired_at IS NOT NULL OR NEW.retired_at IS NULL
                OR NEW.retired_at < (
                    ((OLD.unprotected_since AT TIME ZONE 'UTC') + interval '1 month')
                    AT TIME ZONE 'UTC'
                )
                OR EXISTS (
                    SELECT 1 FROM knowledge_project_heads
                    WHERE project_id = NEW.project_id AND version_id = NEW.version_id
                    UNION ALL
                    SELECT 1 FROM research_turns WHERE project_id = NEW.project_id
                    AND knowledge_version_id = NEW.version_id
                    UNION ALL
                    SELECT 1 FROM review_generation_tasks WHERE project_id = NEW.project_id
                    AND knowledge_version_id = NEW.version_id
                    UNION ALL
                    SELECT 1 FROM knowledge_evidence WHERE project_id = NEW.project_id
                    AND knowledge_version_id = NEW.version_id
                    UNION ALL
                    SELECT 1 FROM construction_runs WHERE project_id = NEW.project_id
                    AND payload->'input_snapshot'->>'base_knowledge_version_id'
                        = NEW.version_id::text
                    AND status IN ('queued', 'running', 'waiting_user')
                ) THEN RAISE EXCEPTION 'knowledge version remains protected'; END IF;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER guard_version_retirement
        BEFORE INSERT OR UPDATE OR DELETE ON knowledge_version_retention FOR EACH ROW
        EXECUTE FUNCTION rpb_guard_version_retirement()""")
    op.execute("""CREATE FUNCTION rpb_guard_retired_head() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM 1 FROM projects WHERE id = NEW.project_id FOR UPDATE;
            IF EXISTS (SELECT 1 FROM knowledge_version_retention
                WHERE project_id = NEW.project_id AND version_id = NEW.version_id
                AND retired_at IS NOT NULL) THEN
                RAISE EXCEPTION 'historical knowledge version is retired';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER guard_retired_head
        BEFORE INSERT OR UPDATE ON knowledge_project_heads FOR EACH ROW
        EXECUTE FUNCTION rpb_guard_retired_head()""")
    op.execute("""CREATE FUNCTION rpb_guard_retired_file() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF pg_trigger_depth() > 1 THEN RETURN OLD; END IF;
                RAISE EXCEPTION 'retired object cannot be protected again';
            END IF;
            IF TG_OP = 'UPDATE' THEN
                IF OLD.project_id = NEW.project_id AND OLD.object_id = NEW.object_id
                    AND OLD.removed_at IS NULL AND NEW.removed_at IS NOT NULL
                THEN RETURN NEW; END IF;
                RAISE EXCEPTION 'invalid knowledge object retirement transition';
            END IF;
            PERFORM 1 FROM knowledge_object_lifecycle
                WHERE project_id = NEW.project_id AND object_id = NEW.object_id
                AND state = 'ready' FOR UPDATE;
            IF NOT FOUND OR NEW.removed_at IS NOT NULL OR EXISTS (
                SELECT 1 FROM knowledge_object_build_pins
                WHERE project_id = NEW.project_id AND object_id = NEW.object_id
            ) OR NOT EXISTS (
                SELECT 1 FROM knowledge_version_object_pins
                WHERE project_id = NEW.project_id AND object_id = NEW.object_id
            ) OR EXISTS (
                SELECT 1 FROM knowledge_version_object_pins AS p
                LEFT JOIN knowledge_version_retention AS r
                ON r.project_id = p.project_id AND r.version_id = p.version_id
                WHERE p.project_id = NEW.project_id AND p.object_id = NEW.object_id
                    AND r.retired_at IS NULL
            ) THEN RAISE EXCEPTION 'knowledge object remains protected'; END IF;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE TRIGGER guard_retired_file
        BEFORE INSERT OR UPDATE OR DELETE ON knowledge_retired_files FOR EACH ROW
        EXECUTE FUNCTION rpb_guard_retired_file()""")
    op.execute("""CREATE FUNCTION rpb_guard_retired_version_dependency() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM 1 FROM projects WHERE id = NEW.project_id FOR UPDATE;
            IF TG_OP = 'UPDATE' AND (OLD.project_id <> NEW.project_id
                OR OLD.knowledge_version_id <> NEW.knowledge_version_id) THEN
                RAISE EXCEPTION 'fixed knowledge dependency cannot be rebound';
            END IF;
            IF EXISTS (SELECT 1 FROM knowledge_version_retention AS r
                WHERE r.project_id = NEW.project_id AND r.version_id = NEW.knowledge_version_id
                AND r.retired_at IS NOT NULL) THEN
                RAISE EXCEPTION 'historical knowledge version is retired';
            END IF;
            DELETE FROM knowledge_version_retention
                WHERE project_id = NEW.project_id AND version_id = NEW.knowledge_version_id
                AND retired_at IS NULL;
            RETURN NEW;
        END $$""")
    op.execute("""CREATE FUNCTION rpb_observe_version_dependency_release() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            PERFORM 1 FROM projects WHERE id = OLD.project_id
                AND status IN ('active', 'archived') FOR UPDATE;
            IF FOUND AND NOT EXISTS (
                SELECT 1 FROM knowledge_project_heads
                WHERE project_id = OLD.project_id AND version_id = OLD.knowledge_version_id
            ) AND NOT EXISTS (
                SELECT 1 FROM research_turns WHERE project_id = OLD.project_id
                AND knowledge_version_id = OLD.knowledge_version_id
                UNION ALL
                SELECT 1 FROM review_generation_tasks WHERE project_id = OLD.project_id
                AND knowledge_version_id = OLD.knowledge_version_id
                UNION ALL
                SELECT 1 FROM knowledge_evidence WHERE project_id = OLD.project_id
                AND knowledge_version_id = OLD.knowledge_version_id
                UNION ALL
                SELECT 1 FROM construction_runs WHERE project_id = OLD.project_id
                AND payload->'input_snapshot'->>'base_knowledge_version_id'
                    = OLD.knowledge_version_id::text
                AND status IN ('queued', 'running', 'waiting_user')
            ) THEN
                INSERT INTO knowledge_version_retention (project_id, version_id, unprotected_since)
                VALUES (OLD.project_id, OLD.knowledge_version_id, clock_timestamp())
                ON CONFLICT (project_id, version_id) DO NOTHING;
            END IF;
            RETURN OLD;
        END $$""")
    for table in ("research_turns", "review_generation_tasks", "knowledge_evidence"):
        op.execute(f"""CREATE TRIGGER guard_retired_version_dependency
            BEFORE INSERT OR UPDATE OF project_id, knowledge_version_id ON {table} FOR EACH ROW
            EXECUTE FUNCTION rpb_guard_retired_version_dependency()""")
        op.execute(f"""CREATE TRIGGER observe_version_dependency_release
            AFTER DELETE ON {table} FOR EACH ROW
            EXECUTE FUNCTION rpb_observe_version_dependency_release()""")
    _replace_artifact_guards(True)


def _replace_artifact_guards(retention_enabled: bool) -> None:
    retired_object = (
        """ OR EXISTS (
                SELECT 1 FROM knowledge_retired_files
                WHERE project_id = NEW.project_id AND object_id = NEW.object_id
            )"""
        if retention_enabled
        else ""
    )
    retired_view = (
        """            IF TG_OP = 'DELETE' AND EXISTS (
                SELECT 1 FROM knowledge_publication_events AS e
                WHERE e.project_id = pid
                    AND CASE WHEN TG_ARGV[0] = 'vector' THEN e.vector_view_id = vid
                        ELSE e.graph_view_id = vid END
            ) AND NOT EXISTS (
                SELECT 1 FROM knowledge_publication_events AS e
                LEFT JOIN knowledge_version_retention AS r
                    ON r.project_id = e.project_id AND r.version_id = e.version_id
                WHERE e.project_id = pid
                    AND CASE WHEN TG_ARGV[0] = 'vector' THEN e.vector_view_id = vid
                        ELSE e.graph_view_id = vid END
                    AND r.retired_at IS NULL
            ) THEN RETURN OLD; END IF;
"""
        if retention_enabled
        else ""
    )
    op.execute(f"""CREATE OR REPLACE FUNCTION rpb_guard_object_protection() RETURNS trigger AS $$
        DECLARE object_state text;
        BEGIN
            SELECT state INTO object_state FROM knowledge_object_lifecycle
                WHERE project_id = NEW.project_id AND object_id = NEW.object_id FOR UPDATE;
            IF object_state IS DISTINCT FROM 'ready'{retired_object} THEN
                RAISE EXCEPTION 'object unavailable for protection';
            END IF;
            RETURN NEW;
        END; $$ LANGUAGE plpgsql""")
    op.execute(f"""CREATE OR REPLACE FUNCTION rpb_guard_view_member() RETURNS trigger AS $$
        DECLARE view_sealed boolean; pid uuid; vid uuid;
        BEGIN
            IF TG_OP = 'UPDATE' THEN RAISE EXCEPTION 'view members are immutable'; END IF;
            IF TG_OP = 'DELETE' AND pg_trigger_depth() > 1 THEN RETURN OLD; END IF;
            IF TG_OP = 'DELETE' THEN pid := OLD.project_id; vid := OLD.view_id;
            ELSE pid := NEW.project_id; vid := NEW.view_id; END IF;
            {retired_view}
            IF TG_ARGV[0] = 'vector' THEN
                SELECT sealed INTO view_sealed FROM knowledge_vector_views
                WHERE project_id = pid AND id = vid FOR UPDATE;
            ELSE
                SELECT sealed INTO view_sealed FROM knowledge_graph_views
                WHERE project_id = pid AND id = vid FOR UPDATE;
            END IF;
            IF view_sealed IS DISTINCT FROM false THEN
                RAISE EXCEPTION 'view is unavailable or sealed';
            END IF;
            IF TG_OP = 'DELETE' THEN RETURN OLD; END IF;
            RETURN NEW;
        END; $$ LANGUAGE plpgsql""")


def downgrade() -> None:
    from sqlalchemy import text

    conn = op.get_bind()
    conn.execute(
        text(
            "LOCK TABLE knowledge_version_retention, knowledge_retired_files"
            " IN ACCESS EXCLUSIVE MODE"
        )
    )
    if conn.scalar(
        text(
            "SELECT EXISTS (SELECT 1 FROM knowledge_version_retention WHERE retired_at IS NOT NULL)"
        )
    ):
        raise RuntimeError("Retired knowledge artifacts cannot be restored by schema downgrade")
    for table in ("research_turns", "review_generation_tasks", "knowledge_evidence"):
        op.execute(f"DROP TRIGGER observe_version_dependency_release ON {table}")
        op.execute(f"DROP TRIGGER guard_retired_version_dependency ON {table}")
    op.execute("DROP FUNCTION rpb_observe_version_dependency_release()")
    op.execute("DROP FUNCTION rpb_guard_retired_version_dependency()")
    op.execute("DROP TRIGGER guard_version_retirement ON knowledge_version_retention")
    op.execute("DROP FUNCTION rpb_guard_version_retirement()")
    op.execute("DROP TRIGGER guard_retired_head ON knowledge_project_heads")
    op.execute("DROP FUNCTION rpb_guard_retired_head()")
    op.execute("DROP TRIGGER guard_retired_file ON knowledge_retired_files")
    op.execute("DROP FUNCTION rpb_guard_retired_file()")
    _replace_artifact_guards(False)
    op.drop_table("knowledge_retired_files")
    op.drop_table("knowledge_version_retention")
