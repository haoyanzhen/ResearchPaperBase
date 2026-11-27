"""Trusted source results remain fenced, and sealed table references cannot drift."""

# ruff: noqa: F811
import copy
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_ingestion_preview import FakePort
from test_search_terms import subject  # noqa: F401
from test_table_publication_gate import table_run  # noqa: F401
from test_verified_table_construction import WholeSourceGraph, reviewed_source

from rpb.adapters import knowledge_vector_builder as builder
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_failure import BuildClaimChanged
from rpb.adapters.knowledge_build_tables import chunks, graph_views, vector_views
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_table_storage import table_manifests
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.project import projects
from rpb.adapters.run_tables import runs
from rpb.adapters.search_terms import load
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.knowledge.domain.table_review import TableReviewRequired


@pytest.mark.parametrize("change", ["claim", "lease", "authority", "source_revision"])
def test_late_verified_source_cannot_dispatch_or_store(
    subject, table_run, tmp_path, monkeypatch, change
):
    _, _, _, app, engine, _ = subject
    _, text, raw, actor, project, identity = table_run
    source, _ = reviewed_source(text, raw)
    original = builder.resolve_build_tables

    def mutate():
        if change == "source_revision":
            source.revision += "-changed"
            return
        with engine.begin() as conn:
            run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
            if change == "claim":
                run["vector_build_claim"]["id"] = str(uuid4())
            elif change == "lease":
                run["lease_until"] = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
            else:
                conn.execute(
                    projects.update()
                    .where(projects.c.id == project)
                    .values(authority_epoch=projects.c.authority_epoch + 1)
                )
            conn.execute(runs.update().where(runs.c.id == identity).values(payload=run))

    def delayed(*args):
        calls = 0
        permit = args[-2]

        @contextmanager
        def late():
            nonlocal calls
            with permit():
                yield
            calls += 1
            if calls == 1:
                mutate()

        return original(*args[:-2], late, args[-1])

    monkeypatch.setattr(builder, "resolve_build_tables", delayed)
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
    with pytest.raises((AccountError, BuildClaimChanged)):
        builder.build_vector_view(
            app.state.run_store,
            tmp_path,
            actor,
            project,
            identity,
            UUID(run["attempt_id"]),
            lambda *a: pytest.fail("late source dispatched embedding"),
            table_source=source,
        )
    with engine.connect() as conn:
        for table in (table_manifests, chunks, vector_views, graph_views, versions):
            assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0


def test_unknown_pdf_cannot_use_other_reviewed_tables(subject, table_run, tmp_path, monkeypatch):
    _, _, _, app, engine, _ = subject
    _, text, raw, actor, project, identity = table_run
    source, _ = reviewed_source(text, raw + b"other")
    monkeypatch.setattr(builder, "enrich_pending_review", lambda *args: None)
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
    with pytest.raises(TableReviewRequired):
        builder.build_vector_view(
            app.state.run_store,
            tmp_path,
            actor,
            project,
            identity,
            UUID(run["attempt_id"]),
            lambda *a: pytest.fail("unknown source dispatched embedding"),
            table_source=source,
        )
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 0


@pytest.mark.parametrize(
    "defect", ["root_range", "note_link", "header_ref", "manifest", "report_scope"]
)
def test_published_table_tamper_is_rejected(subject, table_run, tmp_path, defect):
    _, _, _, app, engine, _ = subject
    _, text, raw, actor, project, _ = table_run
    source, _ = reviewed_source(text, raw, note=True)
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, WholeSourceGraph(), table_source=source
    ).run_once()
    with engine.begin() as conn:
        version = conn.scalar(sa.select(versions.c.id))
        assert version
        if defect == "manifest":
            body = copy.deepcopy(conn.scalar(sa.select(table_manifests.c.body)))
            body["verifier_revision"] = "tampered"
            conn.execute(table_manifests.update().values(body=body))
        elif defect == "report_scope":
            from rpb.adapters.knowledge_build_tables import graph_extractions

            r = (
                conn.execute(
                    sa.select(graph_extractions).where(
                        graph_extractions.c.validation_report["revision"].astext
                        == "partial-items-v3"
                    )
                )
                .mappings()
                .first()
            )
            report = copy.deepcopy(r["validation_report"])
            report["proposal"]["entities"] = [
                {"kind": "concept", "label": "invented", "structure_id": "invented"}
            ]
            with pytest.raises(sa.exc.ProgrammingError, match="immutable"):
                with conn.begin_nested():
                    conn.execute(
                        graph_extractions.update()
                        .where(graph_extractions.c.chunk_id == r["chunk_id"])
                        .values(validation_report=report)
                    )
        else:
            role = "graph_source" if defect == "root_range" else "vector_child"
            r = (
                conn.execute(
                    sa.select(chunks).where(chunks.c.table_structure["role"].astext == role)
                )
                .mappings()
                .first()
            )
            binding = copy.deepcopy(r["table_structure"])
            if defect == "root_range":
                changes = {"end_offset": r["end_offset"] - 1}
            else:
                binding["graph_source_ids" if defect == "note_link" else "header_ids"] = [
                    "invented"
                ]
                changes = {"table_structure": binding}
            with pytest.raises(sa.exc.ProgrammingError, match="immutable"):
                with conn.begin_nested():
                    conn.execute(chunks.update().where(chunks.c.id == r["id"]).values(**changes))
    with engine.connect() as conn:
        p = app.state.run_store.terms.project(conn, actor, project)
        if defect == "manifest":
            with pytest.raises(AccountError):
                read_published_query(
                    conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), version
                )
        else:
            assert read_published_query(
                conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), version
            ).chunks
        assert conn.scalar(sa.select(versions.c.id)) == version


def test_source_revision_change_after_embedding_exit_cannot_commit(subject, table_run, tmp_path):
    _, _, _, app, engine, _ = subject
    _, text, raw, actor, project, identity = table_run
    source, _ = reviewed_source(text, raw)

    class ChangeOnExit(FakePort):
        def __exit__(self, *args):
            source.revision += "-late"

    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
    with pytest.raises((AccountError, BuildClaimChanged)):
        builder.build_vector_view(
            app.state.run_store,
            tmp_path,
            actor,
            project,
            identity,
            UUID(run["attempt_id"]),
            ChangeOnExit,
            table_source=source,
        )
    with engine.connect() as conn:
        for table in (table_manifests, chunks, vector_views, versions):
            assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0


def test_manifest_and_graph_roots_rollback_with_vector_transaction(
    subject, table_run, tmp_path, monkeypatch
):
    from rpb.adapters.knowledge_build_tables import embeddings, vector_members

    _, _, _, app, engine, _ = subject
    _, text, raw, actor, project, identity = table_run
    source, _ = reviewed_source(text, raw)
    observed = []
    original = builder.seal_vector_view

    def fail_after_seal(conn, *args):
        original(conn, *args)
        observed.append(
            tuple(
                conn.scalar(sa.select(sa.func.count()).select_from(table))
                for table in (table_manifests, chunks, embeddings, vector_members)
            )
        )
        raise RuntimeError("controlled transaction failure after seal")

    monkeypatch.setattr(builder, "seal_vector_view", fail_after_seal)
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
    with pytest.raises(RuntimeError, match="controlled transaction failure"):
        builder.build_vector_view(
            app.state.run_store,
            tmp_path,
            actor,
            project,
            identity,
            UUID(run["attempt_id"]),
            FakePort,
            table_source=source,
        )
    assert len(observed) == 1 and observed[0][0] == 1
    assert observed[0][1] > observed[0][2] == observed[0][3] > 0
    with engine.connect() as conn:
        for table in (table_manifests, chunks, embeddings, vector_members, vector_views, versions):
            assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0
