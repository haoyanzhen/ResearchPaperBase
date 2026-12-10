"""Both new input kinds must publish atomically from one confirmed Construction Run."""

from uuid import uuid4

import pytest
import sqlalchemy as sa
from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_material_analysis import MANUAL, confirmed_material
from test_paper_analysis import Generated, generate, manual, output
from test_paper_deduplication import candidates
from test_paper_processing import confirm
from test_paper_screening import classify, edit
from test_paper_supplements import confirm_metadata, document, ingest, prepared_upload, read
from test_search_terms import post
from test_search_terms import subject as subject

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import embeddings, graph_views, publication_events
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.paper_analysis_worker import AnalysisWorker
from rpb.adapters.paper_processing import ProcessingWorker
from rpb.adapters.pdf_processing import PDFProvider
from rpb.adapters.run_tables import slots
from rpb.adapters.run_temporary_cleanup import process_one
from rpb.adapters.run_worker import RunWorker


@pytest.mark.parametrize(
    "failure",
    [None, embeddings, graph_views, "cancel"],
    ids=["success", "vector", "graph", "late-cancelled"],
)
def test_new_paper_and_material_publish_from_one_run(subject, tmp_path, failure):
    c, h, root, app, engine, _ = subject
    request, _ = setup(subject)
    supplements = root + "/construction-workspace/supplements"
    original_pdf = document("Joint publication manuscript", full=True)
    paper = prepared_upload(c, h, supplements, engine, original_pdf)
    confirmed = confirm_metadata(c, h, supplements, paper)
    assert confirmed.status_code == 200, confirmed.text
    original_txt = b"Calibration measurements for the joint publication."
    material, _ = confirmed_material(c, h, root, engine, raw=original_txt)

    store = app.state.run_store
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    response = post(
        c,
        h,
        root + "/construction-runs",
        {
            "mode": "revision_only",
            "supplement_ids": [material["id"], paper["id"]],
            "model_selection": request["model_selection"],
        },
        str(uuid4()),
    )
    assert response.status_code == 202, response.text
    assert RunWorker(store, object()).run_once()
    run_id = response.json()["data"]["run"]["id"]
    url = root + "/construction-runs/" + run_id
    assert read(c, url)["phase"] == "screening"
    assert {i["kind"] for i in candidates(c, url)} == {"paper", "material"}
    (paper_candidate,) = [i for i in candidates(c, url) if i["kind"] == "paper"]
    (material_candidate,) = [i for i in candidates(c, url) if i["kind"] == "material"]
    assert edit(c, h, url, paper_candidate, valid=True).status_code == 200
    assert confirm(c, h, url)[0].status_code == 200
    assert ProcessingWorker(store, PDFProvider()).run_once()
    (paper_candidate,) = [i for i in candidates(c, url) if i["kind"] == "paper"]
    assert paper_candidate["processing"]["text_source_kind"] == "full_text"
    for source_id in {
        paper_candidate["processing"]["basis"]["document_asset_id"],
        paper_candidate["processing"]["selected_source_id"],
    }:
        classify(c, h, root, source_id)
    assert confirm(c, h, url)[0].status_code == 200

    queued = generate(c, h, url, paper_candidate)
    assert queued.status_code == 202, queued.text
    assert AnalysisWorker(store, Generated()).run_once()
    (paper_candidate,) = [i for i in candidates(c, url) if i["kind"] == "paper"]
    before_material = manual(c, h, url, MANUAL, material_candidate)
    assert before_material.status_code == 200, before_material.text
    before_paper = manual(c, h, url, output(), paper_candidate)
    assert before_paper.status_code == 200, before_paper.text
    accepted, *_ = confirm(c, h, url)
    assert accepted.status_code == 200, accepted.text
    proposed = ingest(c, h, url)
    assert proposed["valid_papers"] == [paper_candidate["id"]]
    assert proposed["valid_materials"] == [material_candidate["id"]]
    assert read(c, root)["default_knowledge_version_id"] is None

    injected = []
    if failure == "cancel":

        class CancelAfterDispatch(EmptyGraph):
            def extract(self, *args):
                outcome = super().extract(*args)
                active = read(c, url)
                cancelled = post(
                    c,
                    h,
                    url + "/cancel",
                    {
                        "expected_revision": active["revision"],
                        "attempt_id": active["task"]["attempt_id"],
                    },
                    str(uuid4()),
                )
                assert cancelled.status_code == 200, cancelled.text
                injected.append(True)
                return outcome

        publisher.graph = CancelAfterDispatch()

    def fail(conn, cursor, statement, parameters, context, executemany):
        if isinstance(failure, sa.Table) and statement.startswith(f"INSERT INTO {failure.name} "):
            injected.append(True)
            raise RuntimeError("controlled publication write failure")

    sa.event.listen(engine, "after_cursor_execute", fail)
    try:
        assert publisher.run_once()
    finally:
        sa.event.remove(engine, "after_cursor_execute", fail)
    closed = read(c, url)
    expected = (
        "cancelled" if failure == "cancel" else "failed" if failure is not None else "succeeded"
    )
    assert closed["status"] == expected, closed
    with engine.connect() as conn:
        assert conn.scalar(sa.select(slots.c.occupant_run_id)) is None
        assert conn.scalar(sa.select(sa.func.count()).select_from(publication_events)) == (
            0 if failure is not None else 1
        )
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == (
            0 if failure is not None else 1
        )
    retained = {i["id"]: i["analysis"] for i in candidates(c, url)}
    assert retained == {material_candidate["id"]: MANUAL, paper_candidate["id"]: output()}
    if failure is not None:
        assert injected and read(c, root)["default_knowledge_version_id"] is None
        if failure != "cancel":
            cleaned = post(
                c,
                h,
                url + "/temporary-cleanup",
                {"expected_revision": closed["revision"], "explicit_confirmation": True},
                str(uuid4()),
            )
            assert cleaned.status_code == 202, cleaned.text
        assert process_one(engine, tmp_path)
        assert read(c, url)["temporary_cleanup"]["state"] == "completed"
        material_result = c.get(supplements + "/" + material["id"])
        if failure == "cancel":
            assert material_result.status_code == 404
            assert not publisher.run_once()
        else:
            assert material_result.json()["data"]["inclusion_status"] == "pending"
        assert {i["id"]: i["analysis"] for i in candidates(c, url)} == retained
        return

    version = read(c, root)["default_knowledge_version_id"]
    for collection, raw, original in (
        ("papers", original_pdf, paper),
        ("materials", original_txt, material),
    ):
        (asset,) = read(c, f"{root}/{collection}?knowledge_version_id={version}")["items"]
        (document_id,) = asset["document_refs"]
        access = c.get(
            f"{root}/{collection}/{asset['id']}/file-access",
            params={"knowledge_version_id": version, "document_asset_id": document_id},
        )
        assert access.status_code == 200, access.text
        assert c.get(access.json()["data"]["download_url"]).content == raw
        assert read(c, supplements + "/" + original["id"])["published_version_id"] == version
