"""Independent K3 reStructuredText original-byte, compatibility, and version probes."""

import hashlib
import json
from uuid import uuid4

import sqlalchemy as sa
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
from rpb.adapters.txt_supplements import prepare_one, uploads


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


def test_rst_literal_document_and_cross_format_duplicate(subject, tmp_path):
    c, h, root, app, engine, _ = subject
    model = setup(subject)[0]["model_selection"]
    workbench = root + "/construction-workspace"
    classify(c, h, root, view(c, workbench)["topic_source"]["source_id"])
    extra = tmp_path / "isolated-include.rst"
    extra.write_text("This separate fixture must stay outside the text input.", encoding="utf-8")
    body = (
        "Results\r\n=======\r\n\r\n"
        "The **result** was a higher reading.\r\n\r\n"
        f".. include:: {extra}\r\n\r\n"
        ".. raw:: html\r\n\r\n   <b>literal HTML</b>\r\n\r\n"
        ".. image:: https://example.invalid/isolated-fixture.png\r\n"
    )
    original = b"\xef\xbb\xbf" + body.encode()
    title = "Independent notes"
    item, proof, accepted = prepare(c, h, root, engine, "fixture.RST", original, title, str(uuid4()))
    assert accepted.status_code == 200 and not proof["risks"]
    v1, publisher = publish(c, h, root, app, tmp_path, model, item, body)
    published, = view(c, root + "/materials")["items"]
    assert published["content_format"] == "rst" and published["knowledge_version_id"] == v1
    doc = published["document_refs"][0]
    original_path = root + "/files/" + doc + "/download"
    downloaded = c.get(original_path, params={"knowledge_version_id": v1})
    assert downloaded.status_code == 200 and downloaded.content == original
    assert downloaded.headers["Content-Type"] == "text/x-rst; charset=utf-8"
    assert downloaded.headers["Content-Disposition"].endswith('.rst"')
    for extension in ("txt", "md"):
        duplicate, _, confirmed = prepare(
            c, h, root, engine, f"duplicate.{extension}", original, title.upper(), str(uuid4())
        )
        assert confirmed.status_code == 200, confirmed.text
        conflict = post(c, h, root + "/construction-runs", {
            "mode": "revision_only", "supplement_ids": [duplicate["id"]], "model_selection": model,
        }, str(uuid4()))
        assert conflict.status_code == 409, conflict.text
    revision = view(c, workbench)["revision"]
    proof = post(c, h, workbench + "/association-clear-preview", {
        "expected_revision": revision, "selection": {"scope": "all", "kind": "material"},
    }, str(uuid4())).json()["data"]
    remove = post(c, h, workbench + "/association-clear-confirm", {
        "expected_revision": revision, "confirmation_token": proof["confirmation_token"],
        "acknowledged_risk_ids": [r["id"] for r in proof["risks"]],
    }, str(uuid4()))
    assert remove.status_code == 202 and publisher.run_once()
    assert view(c, root + "/materials")["items"] == []
    old = c.get(original_path, params={"knowledge_version_id": v1})
    assert old.status_code == 200 and old.content == original
    assert old.headers["Content-Type"] == "text/x-rst; charset=utf-8"


def test_rst_cancel_and_existing_receipt_fingerprints(subject):
    c, h, root, app, engine, _ = subject
    model = setup(subject)[0]["model_selection"]
    rst = b"Cancelled notes\n===============\n\nRecorded reading.\n"
    key = "independent-rst-cancel"
    item, _, confirmed = prepare(c, h, root, engine, "notes.rst", rst, "Cancel me", key)
    assert confirmed.status_code == 200
    url = root + "/construction-runs"
    accepted = post(c, h, url, {"mode": "revision_only", "supplement_ids": [item["id"]], "model_selection": model}, str(uuid4()))
    assert accepted.status_code == 202, accepted.text
    run = accepted.json()["data"]["run"]
    cancel = post(c, h, url + "/" + run["id"] + "/cancel", {
        "expected_revision": run["revision"], "attempt_id": run["task"]["attempt_id"],
    }, str(uuid4()))
    assert cancel.status_code == 200, cancel.text
    for extension, code in (("rst", "STATE_OPERATION_NOT_ALLOWED"), ("txt", "STATE_IDEMPOTENCY_CONFLICT"), ("md", "STATE_IDEMPOTENCY_CONFLICT")):
        replay = uploaded(c, h, root, f"same.{extension}", rst, "Cancel me", key)
        assert replay.status_code == 409 and replay.json()["error"]["code"] == code, replay.text
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0
    raw = b"Prior receipt bytes"
    for extension in ("txt", "md"):
        title = f"Existing {extension.upper()} receipt"
        key = f"independent-legacy-{extension}-key"
        result = uploaded(c, h, root, f"legacy.{extension}", raw, title, key)
        assert result.status_code == 202
        basis = ["material", title, hashlib.sha256(raw).hexdigest()]
        if extension == "md":
            basis.append("md")
        expected = hashlib.sha256(json.dumps(basis).encode()).hexdigest()
        with engine.connect() as conn:
            observed = conn.scalar(sa.select(uploads.c.fingerprint).where(uploads.c.command_key == key))
        assert observed == expected
        replay = uploaded(c, h, root, f"legacy.{extension.upper()}", raw, title, key)
        assert replay.status_code == 202 and replay.json()["data"] == result.json()["data"]
        conflict = uploaded(c, h, root, "legacy.rst", raw, title, key)
        assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "STATE_IDEMPOTENCY_CONFLICT"
    assert not RunWorker(app.state.run_store, None).run_once()
