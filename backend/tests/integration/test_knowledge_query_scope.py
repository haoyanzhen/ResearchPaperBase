# ruff: noqa: F811
"""A09 allowed-set SQL on a real sealed publication; external models are fake."""

from copy import deepcopy
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_search_terms import subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import chunks
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_query_scope import dependency_allowed, read_scope, vector_candidates
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.project import projects
from rpb.adapters.search_terms import load


def test_query_scope_before_vector_ranking_and_plaintext(subject, accepted_vector_run, tmp_path):
    _, _, _, app, engine, _ = subject
    actor, project_id, _, _ = accepted_vector_run
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    with engine.begin() as conn:
        project = (
            conn.execute(sa.select(projects).where(projects.c.id == project_id).with_for_update())
            .mappings()
            .one()
        )
        version = conn.scalar(sa.select(heads.c.version_id).where(heads.c.project_id == project_id))
        manifest = conn.scalar(sa.select(versions.c.manifest).where(versions.c.id == version))
        state = load(conn, project)
        vector, graph = UUID(manifest["vector_view_id"]), UUID(manifest["graph_view_id"])
        sa.event.listen(conn, "before_cursor_execute", capture)
        scope = read_scope(conn, project, actor, state, vector, graph)
        assert scope.chunk_ids and scope.node_ids and scope.edge_ids
        assert all("knowledge_graph_labels.label" not in statement for statement in statements)
        statements.clear()
        ranked = vector_candidates(
            conn,
            project_id,
            vector,
            manifest["build_profile"]["embedding"]["profile_id"],
            scope,
            [1.0] + [0.0] * 767,
        )
        assert set(ranked) == set(map(str, scope.chunk_ids))
        assert "AS MATERIALIZED" in statements[0] and "<=>" in statements[0]
        assert statements[0].index("chunk_id IN") < statements[0].index("ORDER BY")
        # Revoking one dependency removes the entire dependent item, including
        # its graph support; no text or labels are loaded to make this decision.
        denied = deepcopy(state)
        deps = conn.scalar(
            sa.select(chunks.c.dependencies).where(chunks.c.id.in_(scope.chunk_ids)).limit(1)
        )
        sid = deps["source_ids"][0]
        denied["sources"][sid]["classification"].update(
            confirmation_status="unconfirmed", revision=str(uuid4())
        )
        restricted = read_scope(conn, project, actor, denied, vector, graph)
        assert restricted.chunk_ids < scope.chunk_ids
        assert restricted.limited and restricted.digest != scope.digest
        assert set(
            vector_candidates(
                conn,
                project_id,
                vector,
                manifest["build_profile"]["embedding"]["profile_id"],
                restricted,
                [1.0] + [0.0] * 767,
            )
        ) <= set(map(str, restricted.chunk_ids))
        assert restricted.edge_ids <= scope.edge_ids
        reads = []

        class GuardedFiles(ImmutableFileStore):
            def read(self, project, attempt, object_id, expected_digest):
                reads.append(object_id)
                return super().read(project, attempt, object_id, expected_digest)

        full = read_published_query(conn, GuardedFiles(tmp_path), project, actor, state, version)
        assert {chunk.id for chunk in full.chunks} == set(map(str, scope.chunk_ids))
        assert reads and full.nodes and full.edges
        reads.clear()
        subset = read_published_query(conn, GuardedFiles(tmp_path), project, actor, denied, version)
        assert {chunk.id for chunk in subset.chunks} == set(map(str, restricted.chunk_ids))
        assert set(reads) == {row["text_revision_id"] for row in subset.chunk_rows.values()}
        from rpb.modules.account_config.application.ports import AccountError

        with pytest.raises(AccountError):
            read_published_query(conn, GuardedFiles(tmp_path), project, actor, state, uuid4())
        stale = deepcopy(state)
        stale["sources"][sid]["classification"]["source"]["content_revision"] = str(uuid4())
        with pytest.raises(AccountError):
            read_published_query(conn, GuardedFiles(tmp_path), project, actor, stale, version)

        class BrokenFiles(ImmutableFileStore):
            def read(self, *args):
                raise OSError("simulated pinned artifact loss")

        with pytest.raises(AccountError):
            read_published_query(conn, BrokenFiles(tmp_path), project, actor, state, version)
        restored = read_scope(conn, project, actor, state, vector, graph)
        assert restored == scope


@pytest.mark.parametrize(
    "lineage",
    [
        None,
        {},
        {"source_ids": [], "source_revisions": {}},
        {"source_ids": ["a"], "source_revisions": {}},
        {"source_ids": ["a", "a"], "source_revisions": {"a": "v"}},
    ],
)
def test_query_scope_incomplete_dependency_is_failure_not_empty(lineage):
    with pytest.raises(ValueError, match="dependenc"):
        dependency_allowed(lineage, {}, uuid4(), {"id": uuid4()})


def test_query_real_graph_shared_entity_reaches_other_paper(subject, accepted_vector_run, tmp_path):
    from test_incremental_graph_view import Extractor
    from test_incremental_vector_view import published_baseline_and_second_run

    from rpb.modules.knowledge.domain.retrieval import retrieve_graph

    _, _, _, app, engine, _ = subject
    actor, pid, _, _ = accepted_vector_run
    published_baseline_and_second_run(subject, accepted_vector_run, tmp_path, Extractor())
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, Extractor()).run_once()
    with engine.begin() as conn:
        project = (
            conn.execute(sa.select(projects).where(projects.c.id == pid).with_for_update())
            .mappings()
            .one()
        )
        version = conn.scalar(sa.select(heads.c.version_id).where(heads.c.project_id == pid))
        data = read_published_query(
            conn, ImmutableFileStore(tmp_path), project, actor, load(conn, project), version
        )
    assets = {chunk.asset_id for chunk in data.chunks}
    assert len(assets) >= 2
    vector = [chunk.id for chunk in data.chunks]
    ranked, trace = retrieve_graph(
        "unmatched-query-xyz", data.chunks, vector, data.nodes, data.edges
    )
    supported_ids = {hit.id for hit in ranked if hit.paths}
    graph_assets = {row.asset_id for row in data.chunks if row.id in supported_ids}
    assert graph_assets == assets
    paths = [path for hit in ranked for path in hit.paths if path.text_supported]
    assert paths and all(path.supports and 1 <= len(path.edges) <= 2 for path in paths)
    by_edge = {edge.id: edge for edge in data.edges}
    assert any(by_edge[path.edges[-1]].target == path.nodes[-2] for path in paths)
    for path in paths:
        for index, eid in enumerate(path.edges):
            edge = by_edge[eid]
            assert {path.nodes[index], path.nodes[index + 1]} == {edge.source, edge.target}
    without, _ = retrieve_graph("unmatched-query-xyz", data.chunks, vector, data.nodes, ())
    assert [(h.id, h.score) for h in ranked] == [(h.id, h.score) for h in without]
    assert not any(hit.paths for hit in without)
    assert trace["graph_edge_count"] > 0
