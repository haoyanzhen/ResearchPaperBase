"""Mention ownership survives actual publication and is checked before sealing/reading."""

# ruff: noqa: F811
import copy
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_search_terms import subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import (
    graph_edges,
    graph_extractions,
    graph_labels,
    graph_nodes,
    graph_supports,
    graph_views,
)
from rpb.adapters.knowledge_graph_read import resolve_support, verified_graph
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.run_tables import runs
from rpb.modules.knowledge.domain.graph_mentions import resolve_mentions


class MentionProvider:
    def extract_with_report(self, config, model, secret, text, metadata, authorize, **kwargs):
        with authorize():
            return resolve_mentions(
                text,
                {
                    "entities": [
                        {"id": "a", "kind": "concept", "label": text},
                        {"id": "b", "kind": "concept", "label": text},
                    ],
                    "mentions": [
                        {"id": "ma", "entity_id": "a", "quote": text},
                        {"id": "mb", "entity_id": "b", "quote": text},
                    ],
                    "claims": [
                        {
                            "source": "a",
                            "target": "b",
                            "source_mention": "ma",
                            "target_mention": "mb",
                            "predicate": "related_to",
                            "quote": text,
                        }
                    ],
                },
                structure_scopes=metadata.get("structure_scopes"),
            )


class AllTypesProvider:
    def extract_with_report(self, config, model, secret, text, metadata, authorize, **kwargs):
        assert metadata["graph_schema_revision"] == "entity-mentions-v2"
        with authorize():
            return resolve_mentions(
                text,
                {
                    "entities": [{"id": "e", "kind": "dataset", "label": text}],
                    "mentions": [{"id": "m", "entity_id": "e", "quote": text}],
                    "claims": [
                        {
                            "source": "chunk",
                            "target": "e",
                            "target_mention": "m",
                            "predicate": "mentions",
                            "quote": text,
                        }
                    ],
                },
                structure_scopes=metadata.get("structure_scopes"),
                mentions_all_kinds=True,
            )


def test_all_types_publish_seal_read_preserves_mentions_semantics(
    subject, accepted_vector_run, tmp_path
):
    _, _, _, app, engine, _ = subject
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, AllTypesProvider()
    ).run_once()
    with engine.begin() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        assert version
        v = conn.execute(sa.select(versions).where(versions.c.id == version)).mappings().one()
        files = ImmutableFileStore(tmp_path)
        _, nodes, labels, edges, supports, _, _ = verified_graph(
            conn, files, v["project_id"], version
        )
        semantic = [e for e in edges if e["endpoint_mentions"] is not None]
        assert semantic
        for e in semantic:
            assert e["extractor_revision"] == "entity-mentions-v2"
            assert e["predicate"] == "mentions"
            support = next(s for s in supports if s["edge_id"] == e["id"])
            r = resolve_support(conn, files, v["project_id"], version, support["id"])
            assert len(r["endpoint_mentions"]) == 1
            assert r["endpoint_mentions"][0]["endpoint"] == "target"
            assert r["endpoint_mentions"][0]["entity_id"] == str(e["target_id"])
        reports = conn.execute(sa.select(graph_extractions.c.validation_report)).scalars().all()
        assert reports and all(r["revision"] == "entity-mentions-v2" for r in reports)


def test_mentions_publish_read_and_same_label_remains_distinct(
    subject, accepted_vector_run, tmp_path
):
    _, _, _, app, engine, _ = subject
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, MentionProvider()
    ).run_once()
    with engine.begin() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        assert version
        v = conn.execute(sa.select(versions).where(versions.c.id == version)).mappings().one()
        project = v["project_id"]
        files = ImmutableFileStore(tmp_path)
        record, nodes, labels, edges, supports, _, _ = verified_graph(conn, files, project, version)
        semantic = [e for e in edges if e["endpoint_mentions"] is not None]
        assert semantic
        for e in semantic:
            assert e["source_id"] != e["target_id"]
            support = next(s for s in supports if s["edge_id"] == e["id"])
            r = resolve_support(conn, files, project, version, support["id"])
            assert r["target"]["kind"] == "text"
            assert r["graph_node_ids"] == []
            assert r["target"]["graph_view_id"] is None
            assert r["target"]["graph_edge_ids"] == []
            assert r["locator"]["kind"] == "text_range"
            assert r["excerpt"]
            assert len(r["endpoint_mentions"]) == 2
            assert {m["entity_id"] for m in r["endpoint_mentions"]} == {
                str(e["source_id"]),
                str(e["target_id"]),
            }
            assert all(
                m["identity_status"] == "model_asserted_local" for m in r["endpoint_mentions"]
            )
        reports = conn.execute(sa.select(graph_extractions.c.validation_report)).scalars().all()
        assert all(r["accepted_mentions"] == 2 for r in reports)


@pytest.mark.parametrize(
    "tamper", ["owner", "span", "missing_binding", "replay_claim", "extra_node", "legacy_edge"]
)
def test_mention_tamper_prevents_publication(
    subject, accepted_vector_run, tmp_path, monkeypatch, tamper
):
    _, _, _, app, engine, _ = subject
    import rpb.adapters.knowledge_graph_builder as builder

    original = builder.seal_graph_view
    reached = []

    def corrupt(conn, project, view, *args, **kwargs):
        edge = (
            conn.execute(sa.select(graph_edges).where(graph_edges.c.endpoint_mentions.is_not(None)))
            .mappings()
            .first()
        )
        assert edge
        binding = copy.deepcopy(edge["endpoint_mentions"])
        if tamper == "owner":
            binding["target"] = binding["source"]
            conn.execute(
                graph_edges.update()
                .where(graph_edges.c.id == edge["id"])
                .values(endpoint_mentions=binding)
            )
        elif tamper == "missing_binding":
            conn.execute(
                graph_edges.update()
                .where(graph_edges.c.id == edge["id"])
                .values(endpoint_mentions=None)
            )
        elif tamper == "span":
            mid = UUID(binding["target"])
            label = (
                conn.execute(sa.select(graph_labels).where(graph_labels.c.id == mid))
                .mappings()
                .one()
            )
            src = copy.deepcopy(label["source"])
            src["start_offset"] += 1
            conn.execute(graph_labels.update().where(graph_labels.c.id == mid).values(source=src))
        elif tamper == "extra_node":
            original_node = (
                conn.execute(sa.select(graph_nodes).where(graph_nodes.c.id == edge["target_id"]))
                .mappings()
                .one()
            )
            new_id = uuid4()
            conn.execute(
                graph_nodes.insert().values(
                    **(
                        dict(original_node)
                        | {"id": new_id, "identity_key": "mention-entity:unaudited"}
                    )
                )
            )
            original_label = (
                conn.execute(
                    sa.select(graph_labels).where(graph_labels.c.id == UUID(binding["target"]))
                )
                .mappings()
                .one()
            )
            conn.execute(
                graph_labels.insert().values(
                    **(dict(original_label) | {"id": uuid4(), "node_id": new_id})
                )
            )
        elif tamper == "legacy_edge":
            new_id = uuid4()
            conn.execute(
                graph_edges.insert().values(
                    **(
                        dict(edge)
                        | {
                            "id": new_id,
                            "extractor_revision": "single-slice-partial-v1",
                            "endpoint_mentions": None,
                        }
                    )
                )
            )
            support = (
                conn.execute(
                    sa.select(graph_supports).where(graph_supports.c.edge_id == edge["id"])
                )
                .mappings()
                .one()
            )
            conn.execute(
                graph_supports.insert().values(
                    **(dict(support) | {"id": uuid4(), "edge_id": new_id})
                )
            )
        else:
            conn.execute(
                graph_edges.update()
                .where(graph_edges.c.id == edge["id"])
                .values(predicate="mentions")
            )
        reached.append(True)
        return original(conn, project, view, *args, **kwargs)

    monkeypatch.setattr(builder, "seal_graph_view", corrupt)
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, MentionProvider()
    ).run_once()
    if tamper in {"extra_node", "legacy_edge"}:
        assert reached == [True]
    with engine.connect() as conn:
        assert conn.scalar(sa.select(runs.c.payload))["status"] == "failed"
        for t in (heads, versions, graph_views, graph_extractions):
            assert conn.scalar(sa.select(sa.func.count()).select_from(t)) == 0


def test_mentions_inherit_with_original_bindings(subject, accepted_vector_run, tmp_path):
    from test_incremental_vector_view import published_baseline_and_second_run

    from rpb.adapters.knowledge_query_reader import read_published_query
    from rpb.adapters.search_terms import load

    _, _, _, app, engine, _ = subject
    base, manifest, second = published_baseline_and_second_run(
        subject, accepted_vector_run, tmp_path, MentionProvider()
    )
    with engine.connect() as conn:
        old = list(
            conn.execute(
                sa.select(graph_edges).where(
                    graph_edges.c.view_id == UUID(manifest["graph_view_id"])
                )
            ).mappings()
        )
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, MentionProvider()
    ).run_once()
    with engine.begin() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        assert version != base
        m = conn.scalar(sa.select(versions.c.manifest).where(versions.c.id == version))
        view = UUID(m["graph_view_id"])
        new = list(
            conn.execute(sa.select(graph_edges).where(graph_edges.c.view_id == view)).mappings()
        )
        assert all(dict(r) | {"view_id": view} in new for r in old)
        actor, project, _, _ = accepted_vector_run
        p = app.state.run_store.terms.project(conn, actor, project)
        data = read_published_query(
            conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), version
        )
        assert any(e.endpoint_mentions for e in data.edges)
        assert verified_graph(conn, ImmutableFileStore(tmp_path), project, base)


def test_mention_downgrade_refuses_evidence_loss(subject, accepted_vector_run, tmp_path, storage):
    from alembic import command

    _, _, _, app, engine, _ = subject
    _, cfg = storage
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, MentionProvider()
    ).run_once()
    with pytest.raises(RuntimeError, match="endpoint evidence exists"):
        with engine.begin() as conn:
            cfg.attributes["connection"] = conn
            command.downgrade(cfg, "0024_table_manifests")
    with engine.connect() as conn:
        assert (
            conn.scalar(
                sa.select(sa.func.count())
                .select_from(graph_edges)
                .where(graph_edges.c.endpoint_mentions.is_not(None))
            )
            > 0
        )


def test_revoked_source_removes_its_endpoint_mentions_before_reading(
    subject, accepted_vector_run, tmp_path
):
    from uuid import uuid4

    from rpb.adapters.knowledge_query_scope import read_scope
    from rpb.adapters.search_terms import load

    _, _, _, app, engine, _ = subject
    actor, project, _, _ = accepted_vector_run
    assert FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, MentionProvider()
    ).run_once()
    with engine.begin() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
        manifest = conn.scalar(sa.select(versions.c.manifest).where(versions.c.id == version))
        view = UUID(manifest["graph_view_id"])
        vector = UUID(manifest["vector_view_id"])
        p = app.state.run_store.terms.project(conn, actor, project)
        state = load(conn, p)
        full = read_scope(conn, p, actor, state, vector, view)
        edge = (
            conn.execute(
                sa.select(graph_edges).where(
                    graph_edges.c.view_id == view, graph_edges.c.endpoint_mentions.is_not(None)
                )
            )
            .mappings()
            .first()
        )
        assert edge["id"] in full.edge_ids
        mid = UUID(edge["endpoint_mentions"]["target"])
        deps = conn.scalar(sa.select(graph_labels.c.dependencies).where(graph_labels.c.id == mid))
        sid = deps["source_ids"][0]
        denied = copy.deepcopy(state)
        denied["sources"][sid]["classification"].update(
            confirmation_status="unconfirmed", revision=str(uuid4())
        )
        limited = read_scope(conn, p, actor, denied, vector, view)
        assert (
            mid not in limited.label_ids
            and edge["id"] not in limited.edge_ids
            and limited.digest != full.digest
        )
