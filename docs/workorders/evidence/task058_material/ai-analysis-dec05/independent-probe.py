from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_search_terms import ready, subject

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_paper_tables import material_revisions
from rpb.adapters.paper_analysis_worker import AnalysisWorker
from rpb.adapters.run_tables import runs, slots
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import prepare_one

EXPECTED_TEXT = "数值 42 来自隔离样本。\r\n另一段证据。"
RESULT = {"important_summary": "模型草稿", "relevance_points": ["观测吻合"], "tags": ["样本"]}


@pytest.mark.parametrize("scenario", ["publish", "permission", "late_cancel", "publish_revoked"])
def test_k3_ai_review_independent(subject, tmp_path, scenario):
    checked, headers, root, app, engine, _ = subject
    selection = ready(subject, materials=False)
    c = TestClient(app, base_url=checked.base_url, cookies=checked.cookies)
    cw = root + "/construction-workspace"
    uploads = cw + "/supplements"

    def send(method, path, body, status=200):
        response = c.request(method, path, json=body, headers=headers | {"Idempotency-Key": str(uuid4())})
        assert response.status_code == status, (response.status_code, response.json().get("error", {}).get("code"))
        return response.json().get("data")

    def classify(source_id, flag="public"):
        path = root + "/material-sources/" + source_id + "/classification"
        state = c.get(path).json()["data"]
        action = "confirm" if state["confirmation_status"] == "unconfirmed" else "correct"
        send("POST", path + "/" + action, {"expected_revision": state["revision"],
            "content_revision": state["source"]["content_revision"], "classification": flag,
            "basis": "independent synthetic test", "explicit_confirmation": True})

    topic_source = c.get(cw).json()["data"]["topic_source"]["source_id"]
    classify(topic_source)
    encoded = b"\xef\xbb\xbf" + EXPECTED_TEXT.encode()
    upload = c.post(uploads + "/upload", data={"kind": "material", "title": "独立样本"},
                   files={"file": ("sample.txt", encoded)},
                   headers=headers | {"Idempotency-Key": str(uuid4())})
    assert upload.status_code == 202
    item = upload.json()["data"]["supplement"]
    classify(item["document_refs"][0])
    assert prepare_one(engine)
    path = uploads + "/" + item["id"]
    view = c.get(path).json()["data"]
    send("POST", path + "/confirm", {"expected_revision": view["revision"],
         "confirmation_token": view["confirmations"][0]["confirmation_token"], "acknowledged_risk_ids": []})

    run_start = send("POST", root + "/construction-runs", {"mode": "revision_only",
        "supplement_ids": [item["id"]], "model_selection": selection}, 202)
    url = root + "/construction-runs/" + run_start["run"]["id"]
    assert RunWorker(app.state.run_store, object()).run_once()
    current = lambda: c.get(url).json()["data"]
    candidate = lambda: current()["material_candidates"][0]
    action = url + "/candidates/" + candidate()["id"]
    generation = action + "/analysis/generate"
    preview = action + "/analysis/action-preview"

    def confirm_step(wait=None, code=200):
        wait = wait or current()["waiting_items"][0]
        token = wait["confirmation"]
        return send("POST", url + "/waiting-items/" + wait["id"] + "/confirm", {
            "expected_revision": wait["revision"], "subject_revision": token["subject_revision"],
            "candidate_revision": token["candidate_revision"], "confirmation_token": token["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in token["risks"]],
        }, code)

    def generate(status=202, proof=None):
        value = {"expected_revision": candidate()["revision"], "acknowledged_risk_ids": []}
        if proof:
            value.update(confirmation_token=proof["confirmation_token"],
                         acknowledged_risk_ids=[risk["id"] for risk in proof["risks"]])
        return send("POST", generation, value, status)

    assert current()["phase"] == "processing"
    generate(409)
    confirm_step()
    assert current()["phase"] == "analysis"
    assert current()["waiting_items"][0]["confirmation"] is None

    class Provider:
        def __init__(self, response=RESULT, after=None):
            self.response, self.after, self.calls = response, after, 0

        def generate(self, config, model, secret, inputs, authorize):
            with authorize():
                self.calls += 1
                assert inputs["text"] == EXPECTED_TEXT and inputs["text_source_kind"] == "material_text"
                assert inputs["title"] == "独立样本"
            if self.after:
                self.after()
            return self.response

    if scenario == "permission":
        generate()
        p = Provider(after=lambda: classify(topic_source, "private"))
        assert AnalysisWorker(app.state.run_store, p).run_once()
        assert p.calls == 1 and not candidate()["analysis"]
        assert current()["analysis_tasks"][-1]["execution_status"] == "failed"
        classify(topic_source)
        generate()
        assert AnalysisWorker(app.state.run_store, Provider()).run_once()
        classify(topic_source, "private")
        confirm_step(code=409)
        assert current()["phase"] == "analysis"
        return

    def edit(summary, status=200):
        send("PATCH", action, {"expected_revision": candidate()["revision"],
             "analysis": {"important_summary": summary, "relevance_points": ["已人工审查"]}}, status)

    if scenario == "publish":
        generate()
        p = Provider(response={"important_summary": "缺了必填字段", "type": "unexpected"})
        assert AnalysisWorker(app.state.run_store, p).run_once()
        assert p.calls == 1 and not candidate()["analysis"]
        assert current()["analysis_tasks"][-1]["execution_status"] == "failed"

    edit("人工旧稿")
    generate(409)
    proof = send("POST", preview, {"expected_revision": candidate()["revision"], "action": "generate"})
    assert [r["id"] for r in proof["risks"]] == ["replace_analysis"]
    task = generate(proof=proof)
    assert "text" not in c.get(task["status_url"]).json()["data"]
    edit("繁忙时不得覆盖", 409)

    if scenario == "late_cancel":
        def cancel():
            run = current()
            send("POST", url + "/cancel", {"expected_revision": run["revision"],
                 "attempt_id": run["task"]["attempt_id"]})
        p = Provider(after=cancel)
        assert AnalysisWorker(app.state.run_store, p).run_once()
        assert current()["status"] == "cancelled"
        assert candidate()["analysis"]["important_summary"] == "人工旧稿"
        with engine.connect() as conn:
            assert conn.scalar(sa.select(slots.c.occupant_run_id)) is None
        return

    if scenario == "publish":
        p = Provider(response={"important_summary": "未通过校验"})
        assert AnalysisWorker(app.state.run_store, p).run_once() and p.calls == 1
        assert candidate()["analysis"]["important_summary"] == "人工旧稿"
        assert current()["analysis_tasks"][-1]["execution_status"] == "failed"
        proof = send("POST", preview, {"expected_revision": candidate()["revision"], "action": "generate"})
        task = generate(proof=proof)

    p = Provider()
    assert AnalysisWorker(app.state.run_store, p).run_once() and p.calls == 1
    assert candidate()["analysis"] == RESULT and candidate()["analysis_state"] == "agent_draft"
    assert candidate()["analysis_confirmed_revision"] is None
    assert current()["phase"] == "analysis"
    store = app.state.run_store
    with engine.connect() as conn:
        original = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == UUID(run_start["run"]["id"])))
        assert "text" not in original["analysis_jobs"][task["task_id"]]["input"]
        lineage = original["analysis_lineage"][candidate()["analysis_basis"]["analysis_revision"]]["dependencies"]
        assert {a["boundary"] for a in lineage["material_audit"] if a["permitted"]} == {"read", "dispatch", "commit"}
        assert conn.scalar(sa.select(sa.func.count()).select_from(material_revisions)) == 0

    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    confirm_step()
    assert current()["phase"] == "ingestion_preview"
    confirm_step(c.get(url + "/ingestion-preview").json()["data"]["waiting_item"])
    generate(409)
    if scenario == "publish_revoked":
        classify(topic_source, "private")
        assert publisher.run_once()
        assert current()["status"] == "failed"
        assert c.get(root).json()["data"]["default_knowledge_version_id"] is None
        return
    assert publisher.run_once()
    final = current()
    assert final["status"] == "succeeded", final["task"]["error"]
    material = c.get(root + "/materials").json()["data"]["items"][0]
    assert material["analysis"] == RESULT
    detail = c.get(root + "/materials/" + material["id"]).json()["data"]
    assert "analysis_lineage" not in detail and detail["analysis"] == RESULT
