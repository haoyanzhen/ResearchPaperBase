"""Committed disposable PostgreSQL tests; these records do not approve tables."""

# ruff: noqa: F811
import copy
from dataclasses import replace
from uuid import uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from test_search_terms import subject  # noqa: F401
from test_table_publication_gate import table_run  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.knowledge_table_storage import (
    read_table_manifest,
    store_table_manifest,
    table_manifests,
)
from rpb.modules.knowledge.domain.table_manifest import TableManifest
from rpb.modules.knowledge.domain.table_structure import TableBlock


@pytest.fixture
def source(subject, table_run, tmp_path):
    _, _, _, app, engine, _ = subject
    _, text, _, _, project, run = table_run

    def never(*args, **kwargs):
        pytest.fail("table remains pending before model/embedding")

    assert FirstPublicationWorker(app.state.run_store, tmp_path, never, None).run_once()
    with engine.connect() as conn:
        obj = conn.execute(sa.select(objects).where(objects.c.kind == "text")).mappings().one()
        pdf_digest = conn.scalar(sa.select(objects.c.sha256).where(objects.c.kind == "file"))
    table = TableBlock("t", 0, 20, obj["sha256"], text_revision=str(obj["id"]))
    manifest = TableManifest(
        pdf_digest, obj["sha256"], str(obj["id"]), "test-reviewed-v1", (table,)
    )
    return engine, project, run, obj["id"], text, manifest


def read(conn, project, identity, text, digest):
    pdf_digest = conn.scalar(
        sa.select(objects.c.sha256).where(objects.c.project_id == project, objects.c.kind == "file")
    )
    return read_table_manifest(
        conn,
        project,
        digest,
        identity,
        text,
        pdf_digest=pdf_digest,
        verifier_revision="test-reviewed-v1",
    )


def test_committed_roundtrip_duplicate_and_rollback(source):
    engine, project, run, identity, text, manifest = source
    with engine.begin() as conn:
        digest = store_table_manifest(conn, project, run, identity, text, manifest)
    with engine.begin() as conn:
        assert store_table_manifest(conn, project, run, identity, text, manifest) == digest
        assert read(conn, project, identity, text, digest) == manifest
        assert conn.scalar(sa.select(sa.func.count()).select_from(table_manifests)) == 1
    with pytest.raises(RuntimeError, match="rollback"):
        with engine.begin() as conn:
            conn.execute(table_manifests.delete())
            raise RuntimeError("rollback")
    with engine.connect() as conn:
        assert read(conn, project, identity, text, digest) == manifest


def test_other_project_revision_and_tampered_body_refuse(source):
    engine, project, run, identity, text, manifest = source
    with engine.begin() as conn:
        digest = store_table_manifest(conn, project, run, identity, text, manifest)
    with engine.connect() as conn:
        with pytest.raises(ValueError):
            read(conn, uuid4(), identity, text, digest)
        with pytest.raises(ValueError):
            read(conn, project, uuid4(), text, digest)
    with engine.begin() as conn:
        body = copy.deepcopy(conn.scalar(sa.select(table_manifests.c.body)))
        body["tables"][0]["end"] -= 1
        conn.execute(table_manifests.update().values(body=body))
    with engine.connect() as conn:
        with pytest.raises(ValueError, match="integrity"):
            read(conn, project, identity, text, digest)
        with pytest.raises(ValueError, match="storage conflict"):
            store_table_manifest(conn, project, run, identity, text, manifest)


def test_cross_project_foreign_key_and_wrong_object_refuse(source):
    engine, project, run, identity, text, manifest = source
    with pytest.raises(ValueError, match="text object mismatch"):
        with engine.begin() as conn:
            store_table_manifest(conn, project, run, uuid4(), text, manifest)
    with pytest.raises(ValueError, match="text source mismatch"):
        with engine.begin() as conn:
            store_table_manifest(conn, uuid4(), run, identity, text, manifest)
    with pytest.raises(sa.exc.IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                table_manifests.insert().values(
                    project_id=uuid4(),
                    run_id=run,
                    text_revision_id=identity,
                    digest="a" * 64,
                    body={},
                )
            )


def test_migration_cannot_erase_existing_structure_records(source, storage):
    engine, project, run, identity, text, manifest = source
    _, cfg = storage
    with engine.begin() as conn:
        store_table_manifest(conn, project, run, identity, text, manifest)
    with pytest.raises(RuntimeError, match="downgrade refused"):
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.downgrade(cfg, "0023_graph_validation_report")
    with engine.begin() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(table_manifests)) == 1
        conn.execute(table_manifests.delete())
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0023_graph_validation_report")
        command.upgrade(cfg, "head")
        assert conn.scalar(sa.select(sa.func.count()).select_from(table_manifests)) == 0


def test_wrong_pdf_hash_or_file_object_cannot_be_a_text_manifest(source):
    engine, project, run, identity, text, manifest = source
    with engine.begin() as conn:
        with pytest.raises(ValueError, match="PDF source mismatch"):
            store_table_manifest(
                conn, project, run, identity, text, replace(manifest, pdf_digest="b" * 64)
            )
        file_id = conn.scalar(sa.select(objects.c.id).where(objects.c.kind == "file"))
        bad = replace(manifest, text_revision=str(file_id), tables=())
        with pytest.raises(ValueError, match="text source mismatch"):
            store_table_manifest(conn, project, run, file_id, text, bad)
