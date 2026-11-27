"""Changing the output request contract never relabels old frozen build artifacts."""

# ruff: noqa: F811
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_construction_runs import Papers
from test_ingestion_preview import FakePort
from test_paper_processing import confirm
from test_search_terms import post, subject  # noqa: F401
from test_table_publication_gate import table_run  # noqa: F401
from test_verified_table_construction import WholeSourceGraph, reviewed_source

from rpb.adapters import knowledge_vector_builder as vector
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.run_tables import runs
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.search_terms import load
from rpb.adapters.source_tables import dispatch_limits


@pytest.mark.parametrize(
    "old",
    [
        "single-slice-prompt-v5",
        "single-slice-prompt-v6",
        "single-slice-prompt-v7",
        "name-boundary-absent",
    ],
)
@pytest.mark.parametrize("published,rebuild", [(False, False), (True, False), (True, True)])
def test_old_sealed_version_reads_but_new_work_cannot_mix_output_contract(
    subject, table_run, tmp_path, monkeypatch, old, published, rebuild
):
    client, headers, root, app, engine, _ = subject
    _, text, raw, actor, project, identity = table_run
    source, _ = reviewed_source(text, raw, note=True)
    graph = WholeSourceGraph()
    worker = FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, graph, table_source=source
    )
    original = vector.vector_build_profile

    def old_profile(*args, **kwargs):
        if old == "name-boundary-absent":
            result = original(*args, **kwargs)
            result.pop("extractor_name_boundary_revision")
            return result
        result = {**original(*args, **kwargs), "extractor_prompt_revision": old}
        result.pop("extractor_correction_policy")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(vector, "vector_build_profile", old_profile)
        if published:
            assert worker.run_once()
        else:
            with engine.connect() as conn:
                run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
            vector.build_vector_view(
                app.state.run_store,
                tmp_path,
                actor,
                project,
                identity,
                UUID(run["attempt_id"]),
                FakePort,
                table_source=source,
            )
    if not published:
        assert worker.run_once()
        with engine.connect() as conn:
            assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 0
        assert graph.inputs == []
        return
    with engine.begin() as conn:
        first = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
        base = conn.scalar(sa.select(heads.c.version_id))
        assert base
        p = app.state.run_store.terms.project(conn, actor, project)
        assert read_published_query(
            conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), base
        ).chunks
        conn.execute(dispatch_limits.delete())

    class Matched(Papers):
        def search(self, *args):
            result = super().search(*args)
            result["items"][0]["title"] = first["candidates"][0]["metadata"]["title"]
            return result

    request = {
        k: first["request"][k]
        for k in ("selected_terms", "retrieval_range", "model_selection", "result_limit_per_source")
    }
    if rebuild:
        request["graph_mode"] = "rebuild"
    response = post(client, headers, root + "/construction-runs", request, str(uuid4()))
    assert response.status_code == 202
    second = UUID(response.json()["data"]["run"]["id"])
    url = root + "/construction-runs/" + str(second)
    assert RunWorker(app.state.run_store, Matched()).run_once()
    for _ in range(3):
        assert confirm(client, headers, url)[0].status_code == 200
    previous_calls = len(graph.inputs)
    assert worker.run_once()
    with engine.connect() as conn:
        current_head = conn.scalar(sa.select(heads.c.version_id))
        assert (current_head != base) if rebuild else (current_head == base)
        later = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == second))
        assert later["status"] == ("succeeded" if rebuild else "failed")
        if rebuild:
            assert (
                later["vector_build"]["profile"]["extractor_prompt_revision"]
                == "single-slice-mentions-prompt-v3"
            )
        p = app.state.run_store.terms.project(conn, actor, project)
        assert read_published_query(
            conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), base
        ).chunks
    assert (
        (len(graph.inputs) > previous_calls) if rebuild else (len(graph.inputs) == previous_calls)
    )
