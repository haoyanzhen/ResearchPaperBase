"""Partial graph provenance across seal, publication, inheritance and migration."""

# ruff: noqa: F811
import copy
from uuid import UUID

import pytest
import sqlalchemy as sa
from alembic import command
from test_incremental_vector_view import EmptyGraph, published_baseline_and_second_run
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_search_terms import subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import graph_extractions, graph_views
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.run_tables import runs
from rpb.modules.knowledge.domain.graph_partial import resolve_partial


class PartialProvider:
    def extract_with_report(self, config, model, secret, text, metadata, authorize):
        with authorize():
            return resolve_partial(
                text,
                {
                    "entities": [
                        {"kind": "method", "label": "NOT-IN-SOURCE"},
                        {"kind": "concept", "label": text[0], "suffix": text[1:]},
                    ],
                    "claims": [
                        {"source": "chunk", "target": 1, "predicate": "mentions", "quote": text},
                        {"source": "asset", "target": 0, "predicate": "uses_method", "quote": text},
                    ],
                },
            )


@pytest.mark.parametrize("tamper", ["report", "accepted_digest"])
def test_partial_seal_rejects_report_or_accepted_result_tampering(
    subject, accepted_vector_run, tmp_path, monkeypatch, tamper
):
    _, _, _, app, engine, _ = subject
    import rpb.adapters.knowledge_graph_builder as builder

    original = builder.seal_graph_view

    def corrupt(conn, project, view, *args, **kwargs):
        row = (
            conn.execute(sa.select(graph_extractions).where(graph_extractions.c.view_id == view))
            .mappings()
            .first()
        )
        if tamper == "report":
            report = copy.deepcopy(row["validation_report"])
            report["accepted_entities"] += 1
            changes = {"validation_report": report}
        else:
            changes = {"result_digest": "0" * 64}
        conn.execute(
            graph_extractions.update().where(graph_extractions.c.view_id == view).values(**changes)
        )
        return original(conn, project, view, *args, **kwargs)

    monkeypatch.setattr(builder, "seal_graph_view", corrupt)
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, PartialProvider()
    ).run_once()
    with engine.connect() as conn:
        assert conn.scalar(sa.select(runs.c.payload))["status"] == "failed"
        for table in (versions, heads, graph_views, graph_extractions):
            assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0


def test_partial_report_is_inherited_and_old_version_quality_is_unchanged(
    subject, accepted_vector_run, tmp_path
):
    client, _, root, app, engine, _ = subject
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    base, manifest, second = published_baseline_and_second_run(
        subject, accepted_vector_run, tmp_path, PartialProvider()
    )
    with engine.connect() as conn:
        before = list(
            conn.execute(
                sa.select(graph_extractions).where(
                    graph_extractions.c.view_id == UUID(manifest["graph_view_id"])
                )
            ).mappings()
        )
    old_quality = client.get(root + "/graph", params={"knowledge_version_id": str(base)}).json()[
        "data"
    ]["quality"]
    assert old_quality["status"] == "partial"
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, PartialProvider()
    ).run_once()
    with engine.connect() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        assert version != base
        new_manifest = conn.scalar(sa.select(versions.c.manifest).where(versions.c.id == version))
        new_view = UUID(new_manifest["graph_view_id"])
        after = list(
            conn.execute(
                sa.select(graph_extractions).where(graph_extractions.c.view_id == new_view)
            ).mappings()
        )
        assert all(dict(row) | {"view_id": new_view} in after for row in before)
    new_quality = client.get(root + "/graph", params={"knowledge_version_id": str(version)}).json()[
        "data"
    ]["quality"]
    assert new_quality["status"] == "partial" and new_quality["affected_chunks"] == len(after)
    assert (
        client.get(root + "/graph", params={"knowledge_version_id": str(base)}).json()["data"][
            "quality"
        ]
        == old_quality
    )


def test_legacy_null_report_seal_survives_column_migration(
    subject, accepted_vector_run, tmp_path, storage
):
    client, _, root, app, engine, _ = subject
    _, cfg = storage
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    with engine.connect() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        digest = conn.scalar(sa.select(graph_views.c.digest))
        assert conn.execute(sa.select(graph_extractions.c.validation_report)).scalars().all() == [
            None
        ]
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0022_research_evidence")
        assert "validation_report" not in {
            c["name"] for c in sa.inspect(conn).get_columns("knowledge_graph_extractions")
        }
        command.upgrade(cfg, "head")
    response = client.get(root + "/graph", params={"knowledge_version_id": str(version)})
    assert response.status_code == 200, response.text
    assert response.json()["data"]["quality"]["status"] == "legacy"
    with engine.connect() as conn:
        assert conn.scalar(sa.select(graph_views.c.digest)) == digest


def test_partial_reports_prevent_destructive_migration_downgrade(
    subject, accepted_vector_run, tmp_path, storage
):
    _, _, _, app, engine, _ = subject
    _, cfg = storage
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, PartialProvider()
    ).run_once()
    with pytest.raises(RuntimeError, match="validation reports exist"):
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.downgrade(cfg, "0022_research_evidence")
    with engine.connect() as conn:
        assert conn.scalar(sa.select(graph_extractions.c.validation_report))["status"] == "partial"


@pytest.mark.parametrize("revision", ["partial-items-v1", "partial-items-v2"])
def test_sealed_reports_replay_their_own_context_rules(
    subject, accepted_vector_run, tmp_path, revision
):
    class ContextProvider:
        def extract_with_report(self, config, model, secret, text, metadata, authorize):
            with authorize():
                return resolve_partial(
                    text,
                    {
                        "entities": [
                            {"kind": "concept", "label": text},
                            {"kind": "concept", "label": text, "prefix": "NOT-IN-SOURCE"},
                        ],
                        "claims": [],
                    },
                    revision=revision,
                )

    client, _, root, app, engine, _ = subject
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, ContextProvider()
    ).run_once()
    with engine.connect() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        assert version is not None
        report = conn.scalar(sa.select(graph_extractions.c.validation_report))
        assert report["revision"] == revision
        assert report["accepted_entities"] == (1 if revision == "partial-items-v1" else 2)
    response = client.get(root + "/graph", params={"knowledge_version_id": str(version)})
    assert response.status_code == 200, response.text
    assert response.json()["data"]["quality"]["status"] == (
        "partial" if revision == "partial-items-v1" else "complete"
    )
