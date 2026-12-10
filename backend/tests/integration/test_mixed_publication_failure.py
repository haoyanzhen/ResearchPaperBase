"""Faults in a mixed paper/material version must leave its published base readable."""

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_ingestion_preview import accepted_full_text_run as accepted_full_text_run
from test_material_analysis import MANUAL, candidate, setup_txt, view
from test_paper_analysis import manual
from test_paper_processing import confirm
from test_search_terms import post
from test_search_terms import subject as subject

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import (
    embeddings,
    graph_views,
    publication_events,
    vector_views,
)
from rpb.adapters.knowledge_object_stage import stage_objects
from rpb.adapters.knowledge_paper_tables import material_revisions, object_build_pins, objects
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.run_tables import runs, slots
from rpb.adapters.run_temporary_cleanup import process_one
from rpb.adapters.run_worker import RunWorker
from rpb.modules.account_config.application.ports import AccountError


def accept_material(client, headers, url):
    assert confirm(client, headers, url)[0].status_code == 200
    assert manual(client, headers, url, MANUAL, candidate(client, url)).status_code == 200
    for _ in range(2):
        response, *_ = confirm(client, headers, url)
        assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    ("table", "claim_key", "error"),
    [
        (object_build_pins, "publication_claim", "PUBLICATION_CLAIM_BUILD_FAILED"),
        (embeddings, "vector_build_claim", "VECTOR_BUILD_FAILED"),
        (graph_views, "graph_build_claim", "GRAPH_BUILD_FAILED"),
    ],
    ids=["file-staging-rollback", "vector-write", "graph-write"],
)
def test_mixed_publication_failure_preserves_base_and_compensates(
    subject, accepted_full_text_run, tmp_path, monkeypatch, table, claim_key, error
):
    client, headers, root, app, engine, _ = subject
    (actor, project, _, original_run), _, pdf = accepted_full_text_run
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
    assert publisher.run_once()
    assert process_one(engine, tmp_path)
    base = view(client, root)["default_knowledge_version_id"]
    old_params = {"knowledge_version_id": base}
    (original,) = client.get(root + "/papers", params=old_params).json()["data"]["items"]
    original_file = root + f"/papers/{original['id']}/file-access"
    download = client.get(
        original_file, params=old_params | {"document_asset_id": original["document_refs"][0]}
    ).json()["data"]["download_url"]
    assert client.get(download).content == pdf

    url, _, _ = setup_txt(
        client,
        headers,
        root,
        app.state.run_store,
        engine,
        original_run["request"]["model_selection"],
        classify_topic=False,
    )
    accept_material(client, headers, url)
    accepted = view(client, url)
    run_id = UUID(accepted["id"])
    attempt = UUID(accepted["task"]["attempt_id"])
    human = candidate(client, url)
    with engine.connect() as conn:
        old_manifest = conn.scalar(
            sa.select(versions.c.manifest).where(versions.c.id == UUID(base))
        )

    writes = []

    def fail_write(conn, cursor, statement, params, context, many):
        if statement.startswith(f"INSERT INTO {table.name} "):
            writes.append(statement)
            raise RuntimeError("injected failure after executing candidate write")

    sa.event.listen(engine, "after_cursor_execute", fail_write)
    try:
        assert publisher.run_once()
    finally:
        sa.event.remove(engine, "after_cursor_execute", fail_write)
    assert writes
    failed = view(client, url)
    assert failed["status"] == "failed"
    assert failed["task"]["error"]
    assert not publisher.run_once()
    assert view(client, root)["default_knowledge_version_id"] == base
    assert view(client, root + "/materials")["items"] == []
    assert client.get(download).content == pdf
    assert candidate(client, url)["analysis_basis"] == human["analysis_basis"]
    assert candidate(client, url)["analysis"] == MANUAL
    blocked = post(
        client,
        headers,
        root + "/construction-runs",
        {"rerun_of": str(run_id), "expected_revision": failed["revision"]},
        str(uuid4()),
    )
    assert blocked.status_code == 409, blocked.text
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 1
        assert conn.scalar(sa.select(sa.func.count()).select_from(publication_events)) == 1
        assert conn.scalar(sa.select(versions.c.manifest)) == old_manifest
        assert conn.scalar(sa.select(slots.c.occupant_run_id)) is None
        stored = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        assert stored["publication_claim"]["state"] == stored[claim_key]["state"] == "failed"
        assert stored["publication_claim"]["error"] == stored[claim_key]["error"] == error
        staged = set(conn.scalars(sa.select(objects.c.id).where(objects.c.attempt_id == attempt)))
    paths = sorted((tmp_path / str(project) / str(attempt)).iterdir())
    assert all(path.is_file() for path in paths)
    if table is object_build_pins:
        assert len(paths) == 1 and not staged
    else:
        assert len(paths) == 2 and {UUID(path.name) for path in paths} == staged

    cleanup = post(
        client,
        headers,
        url + "/temporary-cleanup",
        {"expected_revision": failed["revision"], "explicit_confirmation": True},
        str(uuid4()),
    )
    assert cleanup.status_code == 202, cleanup.text
    discard = ImmutableFileStore.discard
    reads = []

    def read_while_reclaiming(files, *args):
        response = client.get(download)
        reads.append(response.status_code)
        assert response.content == pdf
        discard(files, *args)

    with monkeypatch.context() as patch:
        patch.setattr(ImmutableFileStore, "discard", read_while_reclaiming)
        assert process_one(engine, tmp_path)
    assert reads == [200] * len(paths)
    assert all(not path.exists() for path in paths)
    assert view(client, url)["temporary_cleanup"]["state"] == "completed"
    assert view(client, url)["task"]["error"] == failed["task"]["error"]
    assert candidate(client, url)["analysis"] == MANUAL
    with engine.connect() as conn:
        assert (
            conn.scalar(
                sa.select(material_revisions.c.id).where(material_revisions.c.run_id == run_id)
            )
            is None
        )

    rerun = post(
        client,
        headers,
        root + "/construction-runs",
        {"rerun_of": str(run_id), "expected_revision": view(client, url)["revision"]},
        str(uuid4()),
    )
    assert rerun.status_code == 202, rerun.text
    next_url = root + "/construction-runs/" + rerun.json()["data"]["run"]["id"]
    assert RunWorker(app.state.run_store, object()).run_once()
    accept_material(client, headers, next_url)
    assert publisher.run_once()
    assert view(client, next_url)["status"] == "succeeded"
    latest = view(client, root)["default_knowledge_version_id"]
    assert latest != base
    (material,) = view(client, root + "/materials")["items"]
    assert view(client, root + "/materials/" + material["id"])["analysis"] == MANUAL
    material_access = client.get(
        root + "/materials/" + material["id"] + "/file-access",
        params={"knowledge_version_id": latest, "document_asset_id": material["document_refs"][0]},
    )
    assert material_access.status_code == 200, material_access.text
    material_download = material_access.json()["data"]["download_url"]
    source_bytes = client.get(material_download).content
    assert source_bytes
    assert process_one(engine, tmp_path)
    assert client.get(material_download).content == source_bytes
    with pytest.raises(AccountError):
        stage_objects(
            app.state.run_store, tmp_path, actor, project, run_id, attempt, UUID(human["id"])
        )
    assert all(not path.exists() for path in paths)
    assert view(client, root)["default_knowledge_version_id"] == latest
    (retained,) = view(client, root + "/papers")["items"]
    assert retained["id"] == original["id"]
    assert retained["document_refs"] == original["document_refs"]
    assert client.get(download).content == pdf


def test_mixed_publication_cancellation_fences_dispatched_graph(
    subject, accepted_full_text_run, tmp_path
):
    client, headers, root, app, engine, _ = subject
    _, _, _, first = accepted_full_text_run[0]
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
    assert publisher.run_once()
    assert process_one(engine, tmp_path)
    base = view(client, root)["default_knowledge_version_id"]
    url, _, _ = setup_txt(
        client,
        headers,
        root,
        app.state.run_store,
        engine,
        first["request"]["model_selection"],
        classify_topic=False,
    )
    accept_material(client, headers, url)
    saved = candidate(client, url)
    cancelled_revisions = []

    class CancelAfterDispatch(EmptyGraph):
        def extract(self, *args):
            outcome = super().extract(*args)
            active = view(client, url)
            cancelled = post(
                client,
                headers,
                url + "/cancel",
                {
                    "expected_revision": active["revision"],
                    "attempt_id": active["task"]["attempt_id"],
                },
                str(uuid4()),
            )
            assert cancelled.status_code == 200, cancelled.text
            cancelled_revisions.append(cancelled.json()["data"]["run"]["revision"])
            return outcome

    publisher.graph = CancelAfterDispatch()
    assert publisher.run_once()
    cancelled = view(client, url)
    assert cancelled["status"] == "cancelled"
    assert cancelled_revisions == [cancelled["revision"]]
    assert not publisher.run_once()
    assert view(client, root)["default_knowledge_version_id"] == base
    assert candidate(client, url)["analysis"] == MANUAL
    assert candidate(client, url)["analysis_basis"] == saved["analysis_basis"]
    run_id = UUID(cancelled["id"])
    with engine.connect() as conn:
        stored = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
        assert stored["publication_claim"]["state"] == "cancelled"
        assert stored["graph_build_claim"]["state"] == "cancelled"
        assert conn.scalar(sa.select(sa.func.count()).select_from(publication_events)) == 1
        assert conn.scalar(sa.select(slots.c.occupant_run_id)) is None
        assert conn.scalar(sa.select(vector_views.c.id).where(vector_views.c.run_id == run_id))
    assert process_one(engine, tmp_path)
    with engine.connect() as conn:
        assert (
            conn.scalar(sa.select(vector_views.c.id).where(vector_views.c.run_id == run_id)) is None
        )
