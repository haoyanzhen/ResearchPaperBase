from uuid import uuid4

from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_material_analysis import MANUAL
from test_mixed_material_retrieval import catalog as catalog
from test_mixed_material_retrieval import request_confirmation, source, start, worker
from test_paper_analysis import manual
from test_paper_deduplication import candidates
from test_paper_processing import confirm
from test_paper_screening import classify, edit
from test_paper_supplements import ingest, read
from test_search_terms import post
from test_search_terms import subject as subject

from rpb.adapters import retrieved_material_import
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.txt_supplements import prepare_one


def test_catalog_import_publishes_confirmed_source_with_partial_failure(
    subject, catalog, monkeypatch, tmp_path
):
    c, h, root, app, engine, _ = subject
    body, term = setup(subject)
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
    configured = source(c, h, catalog[0])
    catalog[2]["resources"] = [
        {"id": "valid", "name": "Calibrations", "url": "https://docs.example/notes.txt"},
        {"id": "failed", "name": "Tables", "url": "https://docs.example/other.txt"},
    ]
    hits = []

    def download(http, link, authorize, *, response_format):
        assert response_format == "material_file"
        with authorize():
            hits.append(link)
        if link.endswith("other.txt"):
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")
        return b"Measurements fit the calibration curve."

    monkeypatch.setattr(retrieved_material_import, "download_public_file", download)
    url = start(c, h, root, body)
    assert worker(app, catalog).run_once()
    assert hits == []
    assert confirm(c, h, url)[0].status_code == 200
    items = candidates(c, url)
    paper = next(item for item in items if item["kind"] == "paper")
    assert edit(c, h, url, paper, valid=True).status_code == 200
    stale_path, stale_proof = request_confirmation(read(c, url), url)
    imported = {}
    for item in (i for i in items if i["kind"] == "material"):
        route = f"{url}/candidates/{item['id']}/import-material"
        payload = {"expected_revision": item["revision"], "explicit_confirmation": True}
        stale = post(c, h, route, payload | {"expected_revision": str(uuid4())}, str(uuid4()))
        assert stale.status_code == 412
        invalid = post(c, h, route, payload | {"url": "https://example.invalid/"}, str(uuid4()))
        assert invalid.status_code == 422
        accepted = post(c, h, route, payload, str(uuid4()))
        assert accepted.status_code == 202, accepted.text
        again = post(c, h, route, payload, str(uuid4()))
        assert again.json()["data"]["task"]["task_id"] == accepted.json()["data"]["task"]["task_id"]
        imported[item["title"]] = accepted.json()["data"]["supplement_id"]
    assert hits == []
    assert post(c, h, stale_path, stale_proof, str(uuid4())).status_code == 412
    assert prepare_one(engine)
    assert prepare_one(engine)
    assert prepare_one(engine)
    assert sorted(hits) == ["https://docs.example/notes.txt", "https://docs.example/other.txt"]
    paper = next(i for i in candidates(c, url) if i["kind"] == "paper")
    assert edit(c, h, url, paper, valid=False).status_code == 200
    assert confirm(c, h, url)[0].status_code == 409
    workspace = root + "/construction-workspace"
    supplement_path = f"{workspace}/supplements/{imported['Calibrations']}"
    good = read(c, supplement_path)
    bad = read(c, f"{workspace}/supplements/{imported['Tables']}")
    assert good["processing"]["status"] == "available"
    assert bad["processing"]["status"] == "failed"
    assert good["source"]["source_kind"] == "provider"
    assert good["source"]["url"] == "https://docs.example/notes.txt"
    assert good["source"]["search_term_id"] == term["id"]
    assert good["source"]["provider_config_ref"] == {
        "source": "user",
        "config_id": configured["id"],
    }
    classify(c, h, root, good["document_refs"][0])
    classify(c, h, root, read(c, workspace)["topic_source"]["source_id"])
    accepted = post(
        c,
        h,
        supplement_path + "/confirm",
        {
            "expected_revision": good["revision"],
            "confirmation_token": good["confirmations"][0]["confirmation_token"],
            "acknowledged_risk_ids": [],
        },
        str(uuid4()),
    )
    assert accepted.status_code == 200, accepted.text
    assert confirm(c, h, url)[0].status_code == 200
    assert confirm(c, h, url)[0].status_code == 200
    selected = next(
        item
        for item in candidates(c, url)
        if item["kind"] == "material" and item.get("source_supplement_id") == good["id"]
    )
    assert manual(c, h, url, MANUAL, selected).status_code == 200
    paper = next(i for i in candidates(c, url) if i["kind"] == "paper")
    assert edit(c, h, url, paper, valid=False, score=3).status_code == 200
    assert read(c, url)["phase"] == "screening"
    assert confirm(c, h, url)[0].status_code == 200
    assert confirm(c, h, url)[0].status_code == 200
    assert next(i for i in candidates(c, url) if i["id"] == selected["id"])["analysis"] == MANUAL
    assert confirm(c, h, url)[0].status_code == 200
    preview = ingest(c, h, url)
    assert preview["valid_materials"] == [selected["id"]]
    assert preview["valid_papers"] == []
    assert [entry["reason"] for entry in preview["failed"]] == ["source_unavailable"]
    assert publisher.run_once()
    assert read(c, url)["status"] == "succeeded"
    version = read(c, root)["default_knowledge_version_id"]
    (asset,) = read(c, f"{root}/materials?knowledge_version_id={version}")["items"]
    assert asset["primary_source"] == good["source"]


def test_catalog_import_disposes_download_when_cancelled_before_parser(
    subject, catalog, monkeypatch
):
    c, h, root, app, engine, _ = subject
    body, _ = setup(subject)
    source(c, h, catalog[0])
    catalog[2]["resources"] = [
        {"id": "valid", "name": "Calibrations", "url": "https://docs.example/notes.txt"}
    ]

    def download(http, link, authorize, *, response_format):
        with authorize():
            return b"Unpublished measurements."

    monkeypatch.setattr(retrieved_material_import, "download_public_file", download)
    url = start(c, h, root, body)
    assert worker(app, catalog).run_once()
    assert confirm(c, h, url)[0].status_code == 200
    item = next(i for i in candidates(c, url) if i["kind"] == "material")
    registered = post(
        c,
        h,
        f"{url}/candidates/{item['id']}/import-material",
        {"expected_revision": item["revision"], "explicit_confirmation": True},
        str(uuid4()),
    )
    assert registered.status_code == 202, registered.text
    supplement = (
        root + "/construction-workspace/supplements/" + registered.json()["data"]["supplement_id"]
    )
    assert prepare_one(engine)
    assert read(c, supplement)["document_refs"]
    assert read(c, supplement)["processing"]["status"] == "pending"
    active = read(c, url)
    assert (
        post(
            c,
            h,
            url + "/cancel",
            {"expected_revision": active["revision"], "attempt_id": active["task"]["attempt_id"]},
            str(uuid4()),
        ).status_code
        == 200
    )
    assert not prepare_one(engine)
    assert c.get(supplement).status_code == 404
    assert read(c, root)["default_knowledge_version_id"] is None
