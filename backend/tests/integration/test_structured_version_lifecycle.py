"""Structured table baselines obey existing version reuse and exclusion contracts."""

# ruff: noqa: F811
from uuid import uuid4

import pytest
import sqlalchemy as sa
import test_no_change_completion as no_change_tests
from test_ingestion_preview import FakePort
from test_search_terms import post, subject  # noqa: F401
from test_table_publication_gate import table_run  # noqa: F401
from test_verified_table_construction import WholeSourceGraph, reviewed_source

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_query_reader import read_published_query
from rpb.adapters.knowledge_tables import heads, versions
from rpb.adapters.run_tables import runs
from rpb.adapters.search_terms import load


@pytest.mark.parametrize("case", ["rebuild_equal", "zero", "profile_change", "late_file"])
def test_table_baseline_no_change_reuses_or_rejects(
    subject, table_run, tmp_path, monkeypatch, case
):
    _, text, raw, actor, project, identity = table_run
    source, _ = reviewed_source(text, raw, note=True)
    engine = subject[4]
    with engine.connect() as conn:
        first = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
    accepted = ((actor, project, identity, first), first["candidates"][0], raw)
    monkeypatch.setattr(
        no_change_tests,
        "FirstPublicationWorker",
        lambda *a, **kw: FirstPublicationWorker(*a, **kw, table_source=source),
    )
    no_change_tests.test_no_change_completion(subject, accepted, tmp_path, monkeypatch, case)


def test_remove_all_tables_preserves_original_version_evidence(subject, table_run, tmp_path):
    client, headers, root, app, engine, _ = subject
    _, text, raw, actor, project, _ = table_run
    source, _ = reviewed_source(text, raw, note=True)
    worker = FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, WholeSourceGraph(), table_source=source
    )
    assert worker.run_once()
    with engine.connect() as conn:
        base = conn.scalar(sa.select(heads.c.version_id))
        assert base
    cw = root + "/construction-workspace"
    ws = client.get(cw).json()["data"]
    preview = post(
        client,
        headers,
        cw + "/association-clear-preview",
        {"expected_revision": ws["revision"], "selection": {"scope": "all", "kind": "all"}},
    )
    assert preview.status_code == 200, preview.text
    info = preview.json()["data"]
    accepted = post(
        client,
        headers,
        cw + "/association-clear-confirm",
        {
            "expected_revision": ws["revision"],
            "confirmation_token": info["confirmation_token"],
            "acknowledged_risk_ids": [r["id"] for r in info["risks"]],
        },
        str(uuid4()),
    )
    assert accepted.status_code == 202, accepted.text
    assert worker.run_once()
    with engine.connect() as conn:
        new = conn.scalar(sa.select(heads.c.version_id))
        assert new != base
        manifest = conn.scalar(sa.select(versions.c.manifest).where(versions.c.id == new))
        assert manifest["papers"] == []
        p = app.state.run_store.terms.project(conn, actor, project)
        old = read_published_query(
            conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), base
        )
        assert old.chunks and any(
            r["table_structure"] and r["table_structure"]["role"] == "graph_source"
            for r in old.chunk_rows.values()
        )
        assert not read_published_query(
            conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), new
        ).chunks


def test_matched_table_baseline_completes_without_new_vectors(subject, table_run, tmp_path):
    from uuid import UUID

    from test_construction_runs import Papers
    from test_paper_processing import confirm

    from rpb.adapters.run_worker import RunWorker
    from rpb.adapters.source_tables import dispatch_limits

    client, headers, root, app, engine, _ = subject
    _, text, raw, actor, project, identity = table_run
    source, _ = reviewed_source(text, raw, note=True)
    worker = FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, WholeSourceGraph(), table_source=source
    )
    assert worker.run_once()
    with engine.begin() as conn:
        first = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
        base = conn.scalar(sa.select(heads.c.version_id))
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
    response = post(client, headers, root + "/construction-runs", request, str(uuid4()))
    assert response.status_code == 202
    second = UUID(response.json()["data"]["run"]["id"])
    url = root + "/construction-runs/" + str(second)
    assert RunWorker(app.state.run_store, Matched()).run_once()
    for _ in range(3):
        assert confirm(client, headers, url)[0].status_code == 200

    class VerifyOnly(FakePort):
        def embed(self, text):
            pytest.fail("no-change created an embedding")

    worker.embedding = VerifyOnly
    assert worker.run_once()
    with engine.connect() as conn:
        assert conn.scalar(sa.select(heads.c.version_id)) == base
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == second))
        assert run["status"] == "succeeded" and run["completion"]["outcome"] == "no_change"


@pytest.mark.parametrize("mode", ["incremental", "rebuild"])
def test_second_table_version_and_partial_removal(subject, table_run, tmp_path, monkeypatch, mode):
    import test_incremental_vector_view as inc
    from test_paper_deduplication import candidates
    from test_paper_screening import classify

    client, headers, root, app, engine, _ = subject
    _, text, raw, actor, project, identity = table_run
    source, _ = reviewed_source(text, raw, note=True)
    graph = WholeSourceGraph()
    worker = FirstPublicationWorker(
        app.state.run_store, tmp_path, FakePort, graph, table_source=source
    )
    assert worker.run_once()
    with engine.connect() as conn:
        first = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == identity))
        base = conn.scalar(sa.select(heads.c.version_id))

    class FullText(inc.Prepared):
        def prepare(self, sources, authorize):
            return {
                **super().prepare(sources, authorize),
                "raw": raw,
                "text": text,
                "kind": "full_text",
                "segments": [{"page": 18, "start_offset": 0, "end_offset": len(text)}],
            }

    original_generate = inc.generate

    def generate(c, h, url):
        for candidate in candidates(c, url):
            classify(c, h, root, candidate["processing"]["basis"]["document_asset_id"])
        return original_generate(c, h, url)

    monkeypatch.setattr(inc, "Prepared", FullText)
    monkeypatch.setattr(inc, "generate", generate)
    request = {
        k: first["request"][k]
        for k in ("selected_terms", "retrieval_range", "model_selection", "result_limit_per_source")
    }
    request["graph_mode"] = mode
    url, second = inc.second_preview(client, headers, root, app.state.run_store, engine, request)
    wait = client.get(url + "/ingestion-preview").json()["data"]["waiting_item"]
    body = {
        k: wait["confirmation"][k]
        for k in ("subject_revision", "candidate_revision", "confirmation_token")
    }
    body.update(expected_revision=wait["revision"], acknowledged_risk_ids=[])
    response = post(
        client, headers, url + "/waiting-items/" + wait["id"] + "/confirm", body, str(uuid4())
    )
    assert response.status_code == 200, response.text
    assert worker.run_once()
    with engine.connect() as conn:
        new = conn.scalar(sa.select(heads.c.version_id))
        assert new != base
        manifest = conn.scalar(sa.select(versions.c.manifest).where(versions.c.id == new))
        assert len(manifest["papers"]) == 2
    cw = root + "/construction-workspace"
    ws = client.get(cw).json()["data"]
    info = post(
        client,
        headers,
        cw + "/association-clear-preview",
        {
            "expected_revision": ws["revision"],
            "selection": {
                "scope": "selected",
                "targets": [{"kind": "paper", "id": manifest["papers"][0]["project_paper_id"]}],
            },
        },
    ).json()["data"]
    response = post(
        client,
        headers,
        cw + "/association-clear-confirm",
        {
            "expected_revision": ws["revision"],
            "confirmation_token": info["confirmation_token"],
            "acknowledged_risk_ids": [r["id"] for r in info["risks"]],
        },
        str(uuid4()),
    )
    assert response.status_code == 202, response.text
    assert worker.run_once()
    with engine.connect() as conn:
        latest = conn.scalar(sa.select(heads.c.version_id))
        assert latest != new
        p = app.state.run_store.terms.project(conn, actor, project)
        retained = {manifest["papers"][1]["project_paper_id"]}
        for version, count in [(base, 4), (new, 8), (latest, 4)]:
            data = read_published_query(
                conn, ImmutableFileStore(tmp_path), p, actor, load(conn, p), version
            )
            if version == latest:
                assert {str(row["asset_id"]) for row in data.chunk_rows.values()} == retained
                note_rows = [
                    row
                    for row in data.chunk_rows.values()
                    if row["table_structure"]
                    and row["table_structure"].get("structure_id") == "external-note"
                ]
                assert note_rows and all(
                    (row["start_offset"], row["end_offset"]) == (0, 35) for row in note_rows
                )
            assert (
                sum(
                    bool(row["table_structure"])
                    and row["table_structure"]["role"] == "graph_source"
                    for row in data.chunk_rows.values()
                )
                == count
            )
