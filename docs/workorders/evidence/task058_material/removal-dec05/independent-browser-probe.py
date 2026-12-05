"""Independent probe for subtracting unavailable TXT and preserving material and paper pins."""
from uuid import uuid4

import pytest
import accepted_material_browser as accepted

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import prepare_one
from test_ingestion_preview import FakePort
from test_incremental_vector_view import EmptyGraph
from test_search_terms import post


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    if item.name == "test_browser_material_publication_review":
        item.obj = probe


def probe(monkeypatch, request, tmp_path):
    context = []
    original = accepted.configured_browser

    def configured(*args, **kwargs):
        result = original(*args, **kwargs)
        context.append(result)
        return result

    monkeypatch.setattr(accepted, "configured_browser", configured)
    accepted.test_browser_material_publication_review(monkeypatch, request, tmp_path)
    _, _, app, client, headers, root = context[0]
    base = client.get(root).json()["data"]["default_knowledge_version_id"]
    cw = root + "/construction-workspace"
    worker = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())

    def materials(*, version=None, cursor=None, page_size=None):
        params = {
            key: value for key, value in {
                "knowledge_version_id": version, "cursor": cursor, "page_size": page_size
            }.items() if value is not None
        }
        response = client.get(root + "/materials", params=params)
        assert response.status_code == 200, response.text
        return response.json()

    def preview_removal(selection):
        headers["X-CSRF-Token"] = client.get("/api/v1/auth/csrf").json()["data"]["csrf_token"]
        revision = client.get(cw).json()["data"]["revision"]
        response = post(client, headers, cw + "/association-clear-preview", {
            "expected_revision": revision, "selection": selection,
        }, str(uuid4()))
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def confirm(info):
        return post(client, headers, cw + "/association-clear-confirm", {
            "expected_revision": info["subject_revision"],
            "confirmation_token": info["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in info["risks"]],
        }, str(uuid4()))

    def remove(selection, intent=None):
        info = intent or preview_removal(selection)
        response = confirm(info)
        assert response.status_code == 202, response.text
        assert worker.run_once()
        run_id = response.json()["data"]["run"]["id"]
        return client.get(root + "/construction-runs/" + run_id).json()["data"]

    original_assets = {item["title"]: item for item in materials()["data"]["items"]}
    assert set(original_assets) == {"低温观测", "后续观测"}
    unavailable = original_assets["低温观测"]
    kept = original_assets["后续观测"]
    cursor = materials(page_size=1)["meta"]["next_cursor"]
    failed = remove({"scope": "all", "kind": "paper"})
    assert failed["status"] == "failed", failed
    assert client.get(root).json()["data"]["default_knowledge_version_id"] == base
    selection = {"scope": "selected", "targets": [{"kind": "material", "id": unavailable["id"]}]}
    stale_intent = preview_removal(selection)
    assert stale_intent["conflicting_runs"] == []

    supplement_root = cw + "/supplements"
    upload = client.post(
        supplement_root + "/upload",
        headers=headers | {"Idempotency-Key": str(uuid4())},
        data={"kind": "material", "title": "并行待入库的 TXT"},
        files={"file": ("parallel.txt", b"Pending conflict.")},
    )
    assert upload.status_code == 202, upload.text
    item = upload.json()["data"]["supplement"]
    engine = request.getfixturevalue("browser_app")[2]
    assert prepare_one(engine)
    stage_url = supplement_root + "/" + item["id"]
    item = client.get(stage_url).json()["data"]
    source = root + "/material-sources/" + item["document_refs"][0] + "/classification"
    classification = client.get(source).json()["data"]
    marked = post(
        client, headers, source + "/confirm", {
            "expected_revision": classification["revision"],
            "content_revision": item["input_revision"],
            "classification": "public",
            "basis": "仅用于隔离回归的合成资料",
            "explicit_confirmation": True,
        }, str(uuid4()),
    )
    assert marked.status_code == 200, marked.text
    item = client.get(stage_url).json()["data"]
    confirmed = post(client, headers, stage_url + "/confirm", {
        "expected_revision": item["revision"],
        "acknowledged_risk_ids": [],
        "confirmation_token": item["confirmations"][0]["confirmation_token"],
    }, str(uuid4()))
    assert confirmed.status_code == 200, confirmed.text
    model = client.get("/api/v1/me/model-selection").json()["data"]["selection"]
    runs = root + "/construction-runs"
    started = post(client, headers, runs, {
        "mode": "revision_only", "supplement_ids": [item["id"]], "model_selection": model,
    }, str(uuid4()))
    assert started.status_code == 202, started.text
    append_url = runs + "/" + started.json()["data"]["run"]["id"]
    assert RunWorker(app.state.run_store, object()).run_once()
    assert client.get(append_url).json()["data"]["status"] == "waiting_user"
    assert confirm(stale_intent).status_code == 409
    assert client.get(append_url).json()["data"]["status"] == "waiting_user"
    assert client.get(stage_url).status_code == 200
    current = preview_removal(selection)
    assert len(current["conflicting_runs"]) == 1
    assert append_url.endswith(current["conflicting_runs"][0]["run_id"])
    assert item["id"] in current["conflicting_runs"][0]["reason"]
    done = remove(selection, current)
    assert client.get(append_url).json()["data"]["status"] == "cancelled"
    assert client.get(stage_url).status_code == 404
    assert done["status"] == "succeeded", done
    head = client.get(root).json()["data"]["default_knowledge_version_id"]
    assert head != base
    items = materials()["data"]["items"]
    assert len(items) == 1 and items[0]["id"] == kept["id"]
    assert items[0]["asset_revision"] == kept["asset_revision"]
    assert materials(cursor=cursor)["data"]["knowledge_version_id"] == base
    assert len(materials(version=base)["data"]["items"]) == 2
    assert len(client.get(root + "/papers").json()["data"]["items"]) == 1
    kept_bytes = client.get(root + "/files/" + kept["document_refs"][0] + "/download",
                            params={"knowledge_version_id": head})
    assert kept_bytes.content == b"Second observation."
