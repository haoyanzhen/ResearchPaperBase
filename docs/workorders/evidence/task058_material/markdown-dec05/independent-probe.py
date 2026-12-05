"""Independent K3 Markdown original-byte, compatibility, and version probes."""

import hashlib
import json
from uuid import UUID, uuid4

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
from rpb.adapters.run_tables import commands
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


def test_cross_format_reimport_preserves_version_and_authority(subject, tmp_path):
    c, h, root, app, engine, _ = subject
    model = setup(subject)[0]["model_selection"]
    workbench = root + "/construction-workspace"
    classify(c, h, root, view(c, workbench)["topic_source"]["source_id"])
    md = b"\xef\xbb\xbf# Experimental\r\n\r\n**90 samples** and [guide](https://example.invalid/raw).\r\n"
    before, proof, confirmed = prepare(c, h, root, engine, "heading.MD", md, "Report.md", str(uuid4()))
    assert confirmed.status_code == 200 and not proof["risks"]
    v1, publisher = publish(c, h, root, app, tmp_path, model, before, md.decode("utf-8-sig"))
    old = view(c, root + "/materials")["items"][0]
    assert old["content_format"] == "md" and old["knowledge_version_id"] == v1
    doc = old["document_refs"][0]
    old_url = root + "/files/" + doc + "/download"
    raw = c.get(old_url, params={"knowledge_version_id": v1})
    assert raw.content == md
    assert raw.headers["Content-Type"] == "text/markdown; charset=utf-8"
    assert raw.headers["Content-Disposition"].endswith('.md"')
    assert raw.headers["Cache-Control"] == "no-store"
    assert raw.headers["X-Content-Type-Options"] == "nosniff"

    same, _, pending = prepare(c, h, root, engine, "same.txt", md, "Report.txt", str(uuid4()))
    assert pending.status_code == 200
    conflict = post(c, h, root + "/construction-runs", {
        "mode": "revision_only", "supplement_ids": [same["id"]], "model_selection": model,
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
    assert remove.status_code == 202, remove.text
    assert publisher.run_once()
    assert view(c, root + "/materials")["items"] == []
    # A previously confirmed TXT duplicate cannot inherit a new removal acknowledgment.
    stale = post(c, h, root + "/construction-runs", {
        "mode": "revision_only", "supplement_ids": [same["id"]], "model_selection": model,
    }, str(uuid4()))
    assert stale.status_code == 409, stale.text
    # Retire the old pending duplicate request via a correction so changed source text
    # can meet the title conflict guard for another independent supplement.
    old_supp = workbench + "/supplements/" + same["id"]
    current = view(c, old_supp)
    assert c.patch(old_supp, json={"expected_revision": current["revision"], "title": "Spare"}, headers=h | {"Idempotency-Key":str(uuid4())}).status_code == 200
    new_body = b"Recollected plain text."
    after, proof, refused = prepare(c, h, root, engine, "replacement.txt", new_body, "REPORT", str(uuid4()), ack=False)
    assert refused.status_code == 409 and proof["risks"]
    new_supp = workbench + "/supplements/" + after["id"]
    approved = post(c, h, new_supp + "/confirm", {
        "expected_revision": after["revision"], "confirmation_token": proof["confirmation_token"],
        "acknowledged_risk_ids": [r["id"] for r in proof["risks"]],
    }, str(uuid4()))
    assert approved.status_code == 200, approved.text
    v3, _ = publish(c, h, root, app, tmp_path, model, after, new_body.decode())
    current, = view(c, root + "/materials")["items"]
    assert current["id"] == old["id"] and current["asset_revision"] != old["asset_revision"]
    assert current["content_format"] == "txt" and current["knowledge_version_id"] == v3
    assert c.get(old_url, params={"knowledge_version_id": v1}).content == md
    assert c.get(old_url, params={"knowledge_version_id": v3}).status_code == 409


def test_markdown_cancel_and_old_txt_receipt_compatibility(subject):
    c, h, root, app, engine, _ = subject
    model = setup(subject)[0]["model_selection"]
    md = b"# Cancelled notes\n\ntext"
    key = "probe-markdown-cancel"
    item, _, confirmed = prepare(c, h, root, engine, "notes.md", md, "cancel me", key)
    assert confirmed.status_code == 200
    url = root + "/construction-runs"
    accepted = post(c, h, url, {"mode":"revision_only", "supplement_ids":[item["id"]], "model_selection":model}, str(uuid4()))
    assert accepted.status_code == 202, accepted.text
    run = accepted.json()["data"]["run"]
    cancel = post(c, h, url + "/" + run["id"] + "/cancel", {"expected_revision":run["revision"],"attempt_id":run["task"]["attempt_id"]}, str(uuid4()))
    assert cancel.status_code == 200, cancel.text
    assert c.get(root + "/construction-workspace/supplements/" + item["id"]).status_code == 404
    assert uploaded(c,h,root,"same.md",md,"cancel me",key).status_code == 409
    assert uploaded(c,h,root,"same.txt",md,"cancel me",key).json()["error"]["code"] == "STATE_IDEMPOTENCY_CONFLICT"
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0
    data = b"Old corpus note"
    old_key = "probe-legacy-txt-key"
    result = uploaded(c,h,root,"legacy.txt",data,"Legacy",old_key)
    assert result.status_code == 202
    with engine.connect() as conn:
        digest = conn.scalar(sa.select(uploads.c.fingerprint).where(uploads.c.command_key == old_key))
    # The production formula before Markdown was added.
    assert digest == hashlib.sha256(json.dumps(["material", "Legacy", hashlib.sha256(data).hexdigest()]).encode()).hexdigest()
    assert uploaded(c,h,root,"legacy.TXT",data,"Legacy",old_key).json()["data"] == result.json()["data"]
    assert uploaded(c,h,root,"legacy.md",data,"Legacy",old_key).status_code == 409
    assert not RunWorker(app.state.run_store, None).run_once()
