"""Independent K3 HTML/HTM original-byte, compatibility, and version probes."""

from uuid import uuid4

from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_material_analysis import Model, candidate, view
from test_paper_analysis import generate
from test_paper_processing import confirm
from test_paper_screening import classify
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.paper_analysis_worker import AnalysisWorker
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import prepare_one


def uploaded(c, h, root, filename, raw, title, key):
    return c.post(
        root + "/construction-workspace/supplements/upload",
        headers=h | {"Idempotency-Key": key},
        files={"file": (filename, raw, "application/octet-stream")},
        data={"kind": "material", "title": title},
    )


def prepare(c, h, root, engine, filename, raw, title, key, ack=True):
    upload = uploaded(c, h, root, filename, raw, title, key)
    assert upload.status_code == 202, upload.text
    item = upload.json()["data"]["supplement"]
    classify(c, h, root, item["document_refs"][0])
    assert prepare_one(engine)
    detail = root + "/construction-workspace/supplements/" + item["id"]
    item = view(c, detail)
    proof = item["confirmations"][0]
    acked = post(c, h, detail + "/confirm", {
        "expected_revision": item["revision"], "confirmation_token": proof["confirmation_token"],
        "acknowledged_risk_ids": [r["id"] for r in proof["risks"]] if ack else [],
    }, str(uuid4()))
    return item, proof, acked


def publish(c, h, root, app, tmp_path, model, item, text):
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    url = root + "/construction-runs"
    created = post(c, h, url, {"mode": "revision_only", "supplement_ids": [item["id"]], "model_selection": model}, str(uuid4()))
    assert created.status_code == 202, created.text
    url += "/" + created.json()["data"]["run"]["id"]
    assert RunWorker(app.state.run_store, None).run_once()
    assert generate(c, h, url, candidate(c, url)).status_code == 409
    assert confirm(c, h, url)[0].status_code == 200
    accepted = generate(c, h, url, candidate(c, url))
    assert accepted.status_code == 202, accepted.text
    provider = Model()
    assert AnalysisWorker(app.state.run_store, provider).run_once()
    assert provider.calls[0]["text"] == text
    assert confirm(c, h, url)[0].status_code == 200
    ingestion = c.get(url + "/ingestion-preview").json()["data"]
    waiting = ingestion["waiting_item"]
    proof = waiting["confirmation"]
    assert post(c, h, url + "/waiting-items/" + waiting["id"] + "/confirm", {
        "expected_revision": waiting["revision"], "subject_revision": proof["subject_revision"],
        "candidate_revision": proof["candidate_revision"], "confirmation_token": proof["confirmation_token"],
        "acknowledged_risk_ids": [risk["id"] for risk in proof["risks"]],
    }, str(uuid4())).status_code == 200
    assert publisher.run_once()
    published = view(c, url)
    assert published["status"] == "succeeded", published["steps"]
    return published["published_knowledge_version_id"], publisher


def test_html_group_decides_identity_across_real_versions(subject, tmp_path):
    c, h, root, app, engine, _ = subject
    model = setup(subject)[0]["model_selection"]
    cw = root + "/construction-workspace"
    classify(c, h, root, view(c, cw)["topic_source"]["source_id"])
    html = b'\xef\xbb\xbf<!doctype html>\r\n<p>Visible &amp; measured.</p><template>Skip this</template>'
    item, proof, accepted = prepare(c, h, root, engine, "report.HTML", html, "Lab results.HTML", str(uuid4()))
    assert accepted.status_code == 200 and not proof["risks"]
    v1, publisher = publish(c, h, root, app, tmp_path, model, item, "Visible & measured.")
    before, = view(c, root + "/materials")["items"]
    assert before["content_format"] == "html"
    old_download = root + "/files/" + before["document_refs"][0] + "/download"
    download = c.get(old_download, params={"knowledge_version_id": v1})
    assert download.status_code == 200 and download.content == html
    assert download.headers["Content-Type"] == "text/html; charset=utf-8"
    assert download.headers["Content-Disposition"].endswith('.html"')
    assert download.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"
    assert download.headers["Cache-Control"] == "no-store"
    assert download.headers["X-Content-Type-Options"] == "nosniff"

    other_html = b"<section>Visible &amp; measured.</section>"
    same, _, accepted = prepare(c, h, root, engine, "equivalent.htm", other_html, "LAB RESULTS.htm", str(uuid4()))
    assert accepted.status_code == 200
    duplicate = post(c, h, root + "/construction-runs", {
        "mode": "revision_only", "supplement_ids": [same["id"]], "model_selection": model,
    }, str(uuid4()))
    assert duplicate.status_code == 409, duplicate.text
    assert view(c, root)["default_knowledge_version_id"] == v1

    plain = b"Different text may share this title across groups."
    sibling, proof, accepted = prepare(c, h, root, engine, "report.txt", plain, "lab results.TXT", str(uuid4()))
    assert accepted.status_code == 200 and not proof["risks"]
    _, _ = publish(c, h, root, app, tmp_path, model, sibling, plain.decode())
    siblings = {i["content_format"]: i for i in view(c, root + "/materials")["items"]}
    assert set(siblings) == {"html", "txt"}
    assert siblings["html"]["id"] != siblings["txt"]["id"]

    revision = view(c, cw)["revision"]
    proof = post(c, h, cw + "/association-clear-preview", {
        "expected_revision": revision, "selection": {"scope": "all", "kind": "material"},
    }, str(uuid4())).json()["data"]
    removal = post(c, h, cw + "/association-clear-confirm", {
        "expected_revision": revision, "confirmation_token": proof["confirmation_token"],
        "acknowledged_risk_ids": [risk["id"] for risk in proof["risks"]],
    }, str(uuid4()))
    assert removal.status_code == 202, removal.text
    assert publisher.run_once()
    assert view(c, root + "/materials")["items"] == []

    duplicate_url = cw + "/supplements/" + same["id"]
    existing = view(c, duplicate_url)
    patch = c.patch(duplicate_url, headers=h | {"Idempotency-Key": str(uuid4())}, json={
        "expected_revision": existing["revision"], "title": "Independent reference copy",
    })
    assert patch.status_code == 200, patch.text

    updated = b"<p>More measurements.</p>"
    pending, proof, denied = prepare(c, h, root, engine, "new.HTM", updated, "LAB RESULTS", str(uuid4()), ack=False)
    assert pending["reimport_target"]["asset_id"] == before["id"]
    assert denied.status_code == 409 and [r["id"] for r in proof["risks"]] == ["REIMPORT_REMOVED_MATERIAL"]
    confirmed = post(c, h, cw + "/supplements/" + pending["id"] + "/confirm", {
        "expected_revision": pending["revision"], "confirmation_token": proof["confirmation_token"],
        "acknowledged_risk_ids": [risk["id"] for risk in proof["risks"]],
    }, str(uuid4()))
    assert confirmed.status_code == 200, confirmed.text
    head, _ = publish(c, h, root, app, tmp_path, model, pending, "More measurements.")
    after, = view(c, root + "/materials")["items"]
    assert after["id"] == before["id"] and after["asset_revision"] != before["asset_revision"]
    assert after["content_format"] == "htm"
    restored = c.get(old_download, params={"knowledge_version_id": v1})
    assert restored.status_code == 200 and restored.content == html
    assert c.get(old_download, params={"knowledge_version_id": head}).status_code == 409
    latest_url = root + "/files/" + after["document_refs"][0] + "/download"
    latest_download = c.get(latest_url, params={"knowledge_version_id": head})
    assert latest_download.status_code == 200 and latest_download.content == updated
    assert latest_download.headers["Content-Disposition"].endswith('.htm"')
    assert latest_download.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"
