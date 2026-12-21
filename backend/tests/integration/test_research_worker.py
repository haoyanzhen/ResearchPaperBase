# ruff: noqa: F811
"""Real publication, research commits and fences with controlled model ports."""

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort, accepted_full_text_run, accepted_vector_run  # noqa: F401
from test_paper_screening import classify
from test_research_turns import send
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.research_worker import ResearchWorker
from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity


class QueryPort(FakePort):
    query_length = FakePort.passage_length
    embed_query_window = FakePort.embed


class Reply:
    def __init__(self, before=None, after=None, capacity_error=False, text="A controlled answer."):
        self.calls = []
        self.text = text
        self.before, self.after, self.capacity_error = before, after, capacity_error

    def capacity(self, config, model, history, query, **kwargs):
        if self.capacity_error:
            raise ValueError("unknown exact tokenizer")

        # Explicit controlled model whose tokenizer is one Unicode code point
        # per token, including its entire deterministic fixture request wrapper.
        def count(items):
            return len(
                json.dumps(
                    {"history": [m.text for m in history], "query": query, "evidence": items},
                    ensure_ascii=False,
                )
            )

        return GenerationCapacity(model, "controlled-codepoint-v1", 65536, 1024, 128, count)

    def generate(
        self, config, model, secret, history, query, evidence, authorize, publish, **kwargs
    ):
        if self.before:
            self.before()
        with authorize():
            self.calls.append((history, query, evidence))
        publish(self.text[:2])
        publish(self.text[2:])
        if self.after:
            self.after()
        return self.text


def research(subject, accepted_vector_run, tmp_path):
    c, h, root, app, _, _ = subject
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    response = post(c, h, root + "/research-sessions", {}, str(uuid4()))
    assert response.status_code == 201, response.text
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    selection = accepted_vector_run[3]["request"]["model_selection"]
    return response.headers["location"], selection


def test_research_worker_accepts_evidence_and_history_only_after_policy(
    subject, accepted_vector_run, tmp_path
):
    c, h, root, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    first = send(subject, url, selection).json()["data"]
    provider = Reply()
    worker = ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider)
    assert worker.run_once()
    attempt = c.get(url + "/attempts/" + first["attempt_id"]).json()["data"]
    assert attempt["status"] == "succeeded", attempt
    assert attempt["accepted_text"] == "A controlled answer." and attempt["evidence"]
    assert attempt["retrieval_status"] == "found" and not attempt["no_evidence"]
    assert provider.calls[0][0] == () and provider.calls[0][1] == "question"
    with engine.connect() as conn:
        row = conn.execute(sa.select(turns)).mappings().one()
        assert row["payload"]["input_dependencies"]["source_revisions"][
            str(row["user_message_id"])
        ] == str(row["user_message_id"])
    failed = send(subject, url, selection, "second", str(uuid4())).json()["data"]
    assert worker.run_once()
    assert c.get(url + "/attempts/" + failed["attempt_id"]).json()["data"]["status"] == "failed"
    assert len(provider.calls) == 1
    for question in (first, failed):
        classify(c, h, root, question["turn"]["user_message"]["id"])
    third = send(subject, url, selection, "third", str(uuid4())).json()["data"]
    assert worker.run_once()
    result = c.get(url + "/attempts/" + third["attempt_id"]).json()["data"]
    assert result["status"] == "succeeded", result
    assert [m.text for m in provider.calls[-1][0]] == ["question", "A controlled answer.", "second"]
    assert provider.calls[-1][1] == "third"


@pytest.mark.parametrize("timing", ["before", "after", "capacity"])
def test_research_worker_cancel_and_unknown_capacity_cannot_accept(
    subject, accepted_vector_run, tmp_path, timing
):
    c, h, _, app, _, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    value = send(subject, url, selection).json()["data"]
    path = url + "/attempts/" + value["attempt_id"]

    def cancel():
        current = c.get(path).json()["data"]
        result = post(
            c, h, path + "/cancel", {"expected_revision": current["revision"]}, str(uuid4())
        )
        assert result.status_code == 200

    provider = Reply(
        before=cancel if timing == "before" else None,
        after=cancel if timing == "after" else None,
        capacity_error=timing == "capacity",
    )
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider).run_once()
    result = c.get(path).json()["data"]
    assert result["status"] == ("failed" if timing == "capacity" else "cancelled"), result
    assert result["accepted_text"] is None
    assert len(provider.calls) == (1 if timing == "after" else 0)
    if timing == "capacity":
        assert result["retrieval_status"] == "found"


def test_research_worker_expired_execution_never_automatically_replays(
    subject, accepted_vector_run, tmp_path
):
    c, _, _, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    value = send(subject, url, selection).json()["data"]
    with engine.begin() as conn:
        row = conn.execute(sa.select(turns)).mappings().one()
        conn.execute(
            turns.update()
            .where(turns.c.id == row["id"])
            .values(
                status="running",
                payload={
                    **row["payload"],
                    "lease_until": (datetime.now(UTC) - timedelta(seconds=1)).isoformat(),
                },
            )
        )
    provider = Reply()
    worker = ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider)
    assert worker.run_once() and not worker.run_once()
    assert provider.calls == []
    assert c.get(url + "/attempts/" + value["attempt_id"]).json()["data"]["status"] == "failed"


def test_research_stream_snapshot_and_replay_use_one_attempt_version(
    subject, accepted_vector_run, tmp_path
):
    c, _, _, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    value = send(subject, url, selection).json()["data"]
    task = value["task"]
    assert c.get(task["status_url"] + "/output").status_code == 404
    provider = Reply(text="研😀 reply")
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider).run_once()
    snapshot = c.get(task["status_url"] + "/output").json()["data"]
    assert snapshot["text"] == "研😀 reply" and snapshot["text_length_chars"] == 8
    assert snapshot["execution_status"] == "succeeded"
    assert snapshot["attempt_id"] == task["attempt_id"]
    assert snapshot["citations"] and snapshot["result_refs"]
    response = c.get(task["events_url"])
    assert response.status_code == 200
    events = []
    for frame in response.text.strip().split("\n\n"):
        fields = dict(line.split(": ", 1) for line in frame.splitlines())
        events.append((fields["event"], json.loads(fields["data"])))
    assert (
        "".join(e["payload"]["text"] for kind, e in events if kind == "delta") == snapshot["text"]
    )
    assert all(
        e["attempt_id"] == task["attempt_id"]
        and e["knowledge_version_id"] == task["knowledge_version_id"]
        for _, e in events
    )
    assert events[-1][0] == "done" and events[-1][1]["event_id"] == snapshot["event_cursor"]
    assert [e["sequence"] for _, e in events] == list(range(1, len(events) + 1))
    cursor = events[-2][1]["event_id"]
    replay = c.get(task["events_url"], headers={"Last-Event-ID": cursor})
    assert replay.text.count("event: done") == 1 and "event: delta" not in replay.text
    assert c.get(task["events_url"], headers={"Last-Event-ID": str(uuid4())}).status_code == 400
    assert len(provider.calls) == 1
    with engine.begin() as conn:
        row = conn.execute(sa.select(turns)).mappings().one()
        payload = dict(row["payload"])
        payload["events"][0]["occurred_at"] = (datetime.now(UTC) - timedelta(hours=25)).isoformat()
        conn.execute(turns.update().where(turns.c.id == row["id"]).values(payload=payload))
    expired = c.get(task["events_url"], headers={"Last-Event-ID": events[0][1]["event_id"]})
    assert expired.status_code == 409
    assert c.get(task["status_url"] + "/output").json()["data"] == snapshot


def test_research_empty_requires_explicit_bound_confirmation(
    subject, accepted_vector_run, tmp_path
):
    from rpb.adapters.project import projects
    from rpb.adapters.search_terms import load, save

    c, h, _, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    value = send(subject, url, selection).json()["data"]
    with engine.begin() as conn:
        project = conn.execute(sa.select(projects)).mappings().one()
        state = load(conn, project)
        for source in state["sources"].values():
            source["classification"]["confirmation_status"] = "unconfirmed"
        save(conn, project, state)

    def no_embedding(_):
        pytest.fail("empty allowed view must not invoke embedding")

    provider = Reply()
    worker = ResearchWorker(app.state.research_store, tmp_path, no_embedding, provider)
    assert worker.run_once() and not worker.run_once()
    path = url + "/attempts/" + value["attempt_id"]
    attempt = c.get(path).json()["data"]
    assert attempt["status"] == "waiting_user" and attempt["retrieval_status"] == "empty"
    assert provider.calls == [] and attempt["task"]["waiting_items"][0]["kind"] == "research_empty"
    preview = attempt["confirmations"][0]
    body = {
        "expected_revision": attempt["revision"],
        "confirmation_token": preview["confirmation_token"],
        "acknowledged_risk_ids": ["no_project_evidence"],
    }
    assert (
        post(
            c,
            h,
            path + "/continue-without-evidence",
            {**body, "confirmation_token": "wrong"},
            str(uuid4()),
        ).status_code
        == 409
    )
    assert (
        post(
            c,
            h,
            path + "/continue-without-evidence",
            {**body, "acknowledged_risk_ids": []},
            str(uuid4()),
        ).status_code
        == 422
    )
    from rpb.adapters.research_confirmation import signature

    expired = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    with engine.connect() as conn:
        row = (
            conn.execute(sa.select(turns).where(turns.c.attempt_id == UUID(value["attempt_id"])))
            .mappings()
            .one()
        )
        expired_token = expired + "." + signature(row, expired)
    stale = post(
        c,
        h,
        path + "/continue-without-evidence",
        {**body, "confirmation_token": expired_token},
        str(uuid4()),
    )
    assert stale.status_code == 409
    assert c.get(path).json()["data"]["status"] == "waiting_user" and provider.calls == []
    key = str(uuid4())
    continued = post(c, h, path + "/continue-without-evidence", body, key)
    assert continued.status_code == 202, continued.text
    assert (
        post(c, h, path + "/continue-without-evidence", body, key).json()["data"]
        == continued.json()["data"]
    )
    assert worker.run_once()
    result = c.get(path).json()["data"]
    assert result["status"] == "succeeded" and result["no_evidence"] and result["evidence"] == []
    assert len(provider.calls) == 1 and provider.calls[0][2] == ()
    assert result["task"]["attempt_id"] == value["task"]["attempt_id"]


def test_research_evidence_immutable_resolution_keeps_original_published_version(
    subject, accepted_full_text_run, tmp_path
):
    from sqlalchemy.exc import DBAPIError
    from test_incremental_vector_view import published_baseline_and_second_run
    from test_project_commands import create
    from test_project_maintenance import confirmed, delete, preview

    from rpb.adapters.account import accounts
    from rpb.adapters.knowledge_build_tables import chunks
    from rpb.adapters.knowledge_evidence_tables import evidence
    from rpb.adapters.knowledge_paper_tables import objects
    from rpb.adapters.knowledge_tables import heads

    c, h, root, app, engine, _ = subject
    baseline, _, original_pdf = accepted_full_text_run
    base, _, _ = published_baseline_and_second_run(subject, baseline, tmp_path, EmptyGraph())
    response = post(c, h, root + "/research-sessions", {}, str(uuid4()))
    url = response.headers["location"]
    selection = baseline[3]["request"]["model_selection"]
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    value = send(subject, url, selection).json()["data"]
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, Reply()).run_once()
    attempt = c.get(url + "/attempts/" + value["attempt_id"]).json()["data"]
    assert attempt["status"] == "succeeded", attempt
    reference = attempt["evidence"][0]
    path = root + "/evidence/" + reference["id"]
    result = c.get(path, params={"knowledge_version_id": str(base)})
    assert result.status_code == 200, result.text
    assert result.json()["data"]["resolution"]["integrity"] == "verified"
    assert "excerpt" not in reference
    with engine.connect() as conn:
        packed = conn.scalar(sa.select(turns.c.payload))["evidence_items"]
    assert result.json()["data"]["excerpt"] == packed[0]["excerpt"]
    asset = c.get(
        root + "/papers/" + reference["asset_id"], params={"knowledge_version_id": str(base)}
    )
    assert (
        asset.status_code == 200
        and asset.json()["data"]["asset_revision"] == reference["asset_revision"]
    )
    (document,) = asset.json()["data"]["document_refs"]
    file_access = c.get(
        root + "/papers/" + reference["asset_id"] + "/file-access",
        params={"knowledge_version_id": str(base), "document_asset_id": document},
    )
    assert file_access.status_code == 200, file_access.text
    download_url = file_access.json()["data"]["download_url"]
    assert c.get(download_url).content == original_pdf
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    with engine.connect() as conn:
        latest = conn.scalar(sa.select(heads.c.version_id))
    assert latest != base
    assert c.get(path, params={"knowledge_version_id": str(base)}).json()["data"][
        "knowledge_version_id"
    ] == str(base)
    assert c.get(path, params={"knowledge_version_id": str(latest)}).status_code == 404
    assert c.get(path).status_code == 422
    assert c.get(download_url).content == original_pdf
    other = create(c, h, key=str(uuid4())).json()["data"]["id"]
    other_root = f"/api/v1/projects/{other}"
    cross_project = other_root + f"/evidence/{reference['id']}"
    denied = c.get(cross_project, params={"knowledge_version_id": str(base)})
    assert denied.status_code == 404
    assert denied.json()["error"]["code"] == "PERMISSION_RESOURCE_UNAVAILABLE"
    assert c.get(download_url.replace(root, other_root)).status_code == 404
    with pytest.raises(DBAPIError, match="immutable"):
        with engine.begin() as conn:
            conn.execute(evidence.update().values(body={}))

    text_revision = UUID(reference["target"]["text_revision_id"])
    with engine.connect() as conn:
        obj = conn.execute(sa.select(objects).where(objects.c.id == text_revision)).mappings().one()
        assert (
            conn.scalar(
                sa.select(sa.func.count())
                .select_from(chunks)
                .where(chunks.c.text_revision_id == text_revision)
            )
            > 0
        )
    asset_file = tmp_path / str(obj["project_id"]) / str(obj["attempt_id"]) / str(text_revision)
    original = asset_file.read_bytes()
    asset_file.unlink()
    missing = c.get(path, params={"knowledge_version_id": str(base)})
    assert missing.status_code == 410
    assert missing.json()["error"]["code"] == "STORAGE_FILE_UNAVAILABLE"
    asset_file.write_bytes(original)
    assert c.get(path, params={"knowledge_version_id": str(base)}).status_code == 200
    with engine.connect() as conn:
        attachment = (
            conn.execute(sa.select(objects).where(objects.c.id == UUID(document))).mappings().one()
        )
    original_path = (
        tmp_path / str(attachment["project_id"]) / str(attachment["attempt_id"]) / document
    )
    original_path.unlink()
    unavailable = c.get(download_url)
    assert unavailable.status_code == 410
    assert unavailable.json()["error"]["code"] == "STORAGE_FILE_UNAVAILABLE"
    original_path.write_bytes(original_pdf)
    assert c.get(download_url).content == original_pdf

    project = c.get(root).json()["data"]
    delete_preview = preview(c, h, root, project, "delete")
    assert delete_preview.status_code == 200
    deleted = delete(c, h, root, confirmed(delete_preview.json()["data"]))
    assert deleted.status_code == 204, deleted.text
    assert c.get(other_root).status_code == 200
    assert c.get(path, params={"knowledge_version_id": str(base)}).status_code == 404
    assert c.get(download_url).status_code == 404

    with engine.begin() as conn:
        conn.execute(accounts.update().where(accounts.c.id == baseline[0]).values(enabled=False))
    revoked = c.get(path, params={"knowledge_version_id": str(base)})
    assert revoked.status_code == 401
    assert revoked.json()["error"]["code"] == "AUTH_ACCOUNT_DISABLED"


@pytest.mark.parametrize("suffix", ["", "/output", "/events", "/result"])
def test_research_task_invalid_id_is_client_error(subject, suffix):
    c, *_ = subject
    result = c.get("/api/v1/tasks/not-a-uuid" + suffix)
    assert result.status_code == 400, result.text
    assert result.json()["error"]["code"] == "VALIDATION_BAD_REQUEST"


@pytest.mark.parametrize("answers_previous_question", [False, True])
def test_research_B_actual_local_http_bytes_include_failed_cancelled_questions(
    subject, accepted_vector_run, tmp_path, answers_previous_question
):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    from rpb.adapters.llm_provider import HTTPProvider
    from rpb.adapters.llm_tables import configs
    from rpb.adapters.research_provider import CapacityProof, ResearchProvider

    c, h, root, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)

    def current():
        return c.get(url + "/turns").json()["data"]["items"][-1]["attempts"][0]

    first = send(subject, url, selection, "U1", str(uuid4())).json()["data"]
    assert ResearchWorker(
        app.state.research_store, tmp_path, QueryPort, Reply(text="A1")
    ).run_once()
    classify(c, h, root, first["turn"]["user_message"]["id"])
    second = send(subject, url, selection, "U2 failed", str(uuid4())).json()["data"]

    def disconnect():
        raise RuntimeError("controlled disconnect")

    assert ResearchWorker(
        app.state.research_store, tmp_path, QueryPort, Reply(text="F2", after=disconnect)
    ).run_once()
    assert current()["status"] == "failed"
    classify(c, h, root, second["turn"]["user_message"]["id"])
    third = send(subject, url, selection, "U3 cancelled", str(uuid4())).json()["data"]
    assert (
        post(
            c,
            h,
            url + "/attempts/" + third["attempt_id"] + "/cancel",
            {"expected_revision": current()["revision"]},
            str(uuid4()),
        ).status_code
        == 200
    )
    classify(c, h, root, third["turn"]["user_message"]["id"])
    received = []

    class Model(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            received.append(raw)
            messages = json.loads(raw)["messages"]
            current_input = json.loads(messages[-1]["content"])
            question = current_input["question"]
            evidence = current_input["evidence"]
            if messages[0]["content"].startswith("Decide whether to search"):
                reply = '{"query":null}'
            elif evidence[0]["evidence"]["id"] == "source-passages":
                if answers_previous_question:
                    assert question["original_question"] == "U4 current"
                    assert "This answers U1 instead of U4." in question["issues"]
                reply = json.dumps([{"answer": "A4", "passage": "P1"}])
            elif isinstance(question, dict) and ("draft" in question or "claims" in question):
                draft = question.get("draft", "")
                findings = ["This answers U1 instead of U4."] if draft.startswith("A1 ") else []
                reply = json.dumps({"issues": findings})
            else:
                item = evidence[0]
                claim = "A1" if answers_previous_question else "A4"
                reply = f"{claim} [{item['evidence']['id']}] «{item['excerpt']}»"
            data = json.dumps(
                {"choices": [{"message": {"content": reply}, "finish_reason": "stop"}]}
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Model)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        with engine.begin() as conn:
            row = conn.execute(sa.select(configs)).mappings().one()
            conn.execute(
                configs.update()
                .where(configs.c.id == row["id"])
                .values(data={**row["data"], "base_url": f"http://{host}:{port}"})
            )
        fourth = send(subject, url, selection, "U4 current", str(uuid4()))
        assert fourth.status_code == 202, fourth.text

        def proof(cfg, model):
            return CapacityProof(
                model,
                "controlled-wire-bytes-v1",
                100000,
                1024,
                128,
                lambda b: len(json.dumps(b).encode()),
            )

        provider = ResearchProvider(HTTPProvider(allowed_internal={(host, port)}), proof)
        assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider).run_once()
        assert current()["status"] == "succeeded", current()
        with engine.connect() as conn:
            attempt = (
                conn.execute(
                    sa.select(turns).where(
                        turns.c.attempt_id == UUID(fourth.json()["data"]["attempt_id"])
                    )
                )
                .mappings()
                .one()
            )
            audit = attempt["payload"]["retrieval_trace"]["generation_capacity"]
            assert audit["stage"] == "final" and audit["status"] == "allowed"
            decision = json.loads(received[0])["messages"]
            assert decision[0]["content"].startswith("Decide whether to search")
            assert audit["input_tokens"] == len(received[1])
            assert audit["output_reserve"] > 0
        saved = current()
        assert saved["accepted_text"] == "A4 [1]"
        assert len(saved["evidence"]) == 1
        snapshot = c.get(fourth.json()["data"]["task"]["status_url"] + "/output").json()["data"]
        assert (
            snapshot["text"] == saved["accepted_text"]
            and snapshot["citations"] == saved["evidence"]
        )
        checks = [
            json.loads(json.loads(raw)["messages"][-1]["content"])["question"]
            for raw in received[1:]
        ]
        drafts = [check for check in checks if isinstance(check, dict) and "draft" in check]
        assert drafts and all(check["original_question"] == "U4 current" for check in drafts)
        if answers_previous_question:
            assert any(check["draft"].startswith("A1 ") for check in drafts)
        body = json.loads(received[1])
        messages = body["messages"]
        assert [m["content"] for m in messages[1:-1]] == ["U1", "A1", "U2 failed", "U3 cancelled"]
        assert json.loads(messages[-1]["content"])["question"] == "U4 current"
        assert decision[1:-1] == messages[1:-1]
        assert all("F2" not in raw.decode() for raw in received[:2])
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)


@pytest.mark.parametrize("timing", ["before_count", "after_count"])
def test_remote_count_permission_fence_prevents_cancelled_generation(
    subject, accepted_vector_run, tmp_path, timing
):
    c, h, _, app, _, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    value = send(subject, url, selection).json()["data"]
    path = url + "/attempts/" + value["attempt_id"]
    counted = []

    def cancel():
        current = c.get(path).json()["data"]
        result = post(
            c, h, path + "/cancel", {"expected_revision": current["revision"]}, str(uuid4())
        )
        assert result.status_code == 200

    class RemoteReply(Reply):
        def capacity(self, config, model, history, query, *, secret, authorize, **kwargs):
            original = super().capacity(config, model, history, query)
            first = True

            def count(items):
                nonlocal first
                if first and timing == "before_count":
                    cancel()
                with authorize():
                    counted.append(items)
                if first and timing == "after_count":
                    cancel()
                first = False
                return original.count_request(items)

            return GenerationCapacity(model, "remote-test", 65536, 1024, 128, count)

    provider = RemoteReply()
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider).run_once()
    result = c.get(path).json()["data"]
    assert result["status"] == "cancelled"
    assert result["accepted_text"] is None
    assert provider.calls == []
    assert len(counted) == (0 if timing == "before_count" else 1)


@pytest.mark.parametrize("stage", ["preparation", "packing"])
def test_failed_count_audit_is_persisted_before_generation(
    subject, accepted_vector_run, tmp_path, stage
):
    from rpb.adapters.llm_provider import ProviderFailure

    c, _, _, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    value = send(subject, url, selection).json()["data"]

    class FailingCounter(Reply):
        def capacity(self, config, model, history, query, **kwargs):
            kwargs["record_capacity"]({"count_revision": "official-test", "context_limit": 10000})
            if stage == "preparation":
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID")

            def count(items):
                raise ProviderFailure("PROVIDER_RATE_LIMITED")

            return GenerationCapacity(model, "official-test", 10000, 2048, 1024, count, 4096)

    provider = FailingCounter()
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider).run_once()
    with engine.connect() as conn:
        row = (
            conn.execute(sa.select(turns).where(turns.c.attempt_id == UUID(value["attempt_id"])))
            .mappings()
            .one()
        )
        audit = row["payload"]["retrieval_trace"]["generation_capacity"]
        assert row["status"] == "failed"
        assert audit["stage"] == stage and audit["status"] == "rejected"
        assert audit["count_revision"] == "official-test" and audit["context_limit"] == 10000
        assert audit["reason"] == (
            "PROVIDER_RESPONSE_INVALID" if stage == "preparation" else "PROVIDER_RATE_LIMITED"
        )
    assert provider.calls == []


def test_numbered_citation_persists_and_resolves_only_its_original_range(
    subject, accepted_vector_run, tmp_path
):
    from rpb.adapters.research_provider import visible_answer

    c, _, root, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    turn = send(subject, url, selection).json()["data"]

    class CitingReply(Reply):
        def generate(
            self, config, model, secret, history, query, evidence, authorize, publish, **kw
        ):
            with authorize():
                self.item = evidence[0]
            # The fixture's exact excerpt, extended only as far as needed to be unique.
            text = self.item["excerpt"]
            end = next(n for n in range(1, len(text) + 1) if text.rfind(text[:n]) == 0)
            self.quote = text[:end]
            draft = f"Conclusion [{self.item['evidence']['id']}] «{self.quote}»"
            result = visible_answer(draft, evidence)
            publish(result)
            return result

    provider = CitingReply()
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider).run_once()
    attempt = c.get(url + "/attempts/" + turn["attempt_id"]).json()["data"]
    assert attempt["status"] == "succeeded", attempt
    assert attempt["accepted_text"] == "Conclusion [1]"
    (ref,) = attempt["evidence"]
    parent = provider.item["evidence"]
    assert ref["origin_evidence_id"] == parent["id"] and ref["id"] != parent["id"]
    start = parent["locator"]["start_offset"]
    assert ref["locator"] == {**parent["locator"], "end_offset": start + len(provider.quote)}
    args = {"knowledge_version_id": parent["knowledge_version_id"]}
    path = root + "/evidence/" + ref["id"]
    verified = c.get(path, params=args).json()["data"]
    assert (
        verified["resolution"]["integrity"] == "verified" and verified["excerpt"] == provider.quote
    )
    assert c.get(path, params={"knowledge_version_id": str(uuid4())}).status_code == 404
    with engine.connect() as conn:
        payload = conn.execute(sa.select(turns.c.payload)).scalar_one()
    assert payload["partial_text"] == attempt["accepted_text"]
    assert any(item["evidence"]["id"] == parent["id"] for item in payload["evidence_items"])


def test_full_text_fallback_is_private_and_resolves_original_pdf_wrap(
    subject, tmp_path, monkeypatch
):
    from test_paper_processing import pdf
    from test_table_publication_gate import prepare_table_run

    from rpb.adapters.research_provider import visible_answer
    from rpb.adapters.research_scientific_review import resolve_anchor

    c, h, root, app, engine, _ = subject
    source = "The observations measure bright-\nness. An independent brightness is available."
    from rpb.adapters.run_tables import runs

    _, _, _, _, _, run_id = prepare_table_run(subject, source, pdf())

    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == run_id))
    # The mock covers a word the static rule declines. Its decision controls
    # only the separator; the serving path still validates position and revision.
    url, selection = research(subject, (None, None, None, run), tmp_path)
    turn = send(subject, url, selection).json()["data"]
    calls = []

    def breaks(pages):
        calls.append(pages)
        pos = pages[0].index("-\n")
        return (((pos, pos + 2),),)

    monkeypatch.setattr("rpb.adapters.research_citation_sources.document_breaks", breaks)

    class FullTextReply(Reply):
        def generate(
            self, config, model, secret, history, query, evidence, authorize, publish, **kw
        ):
            with authorize():
                item = next(x for x in evidence if source in x["excerpt"])
            quote = "measure brightness."
            assert resolve_anchor(dict(item), quote) is None
            assert item["excerpt"] == json.loads(json.dumps(item))["excerpt"]
            result = visible_answer(
                f"Brightness was observed [{item['evidence']['id']}] «{quote}»", evidence
            )
            publish(result)
            return result

    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, FullTextReply()).run_once()
    attempt = c.get(url + "/attempts/" + turn["attempt_id"]).json()["data"]
    assert attempt["status"] == "succeeded", attempt
    assert len(calls) == 1
    assert attempt["accepted_text"] == "Brightness was observed [1]"
    (ref,) = attempt["evidence"]
    verified = c.get(
        root + "/evidence/" + ref["id"],
        params={"knowledge_version_id": ref["knowledge_version_id"]},
    ).json()["data"]
    assert verified["excerpt"] == "measure bright-\nness."
    with engine.connect() as conn:
        saved = conn.execute(sa.select(turns.c.payload)).scalar_one()
    assert all("citation_join_ranges" not in item for item in saved["evidence_items"])


def test_no_relevant_fallback_clears_answer_refs_in_stream_snapshot_and_result(
    subject, accepted_vector_run, tmp_path
):
    from rpb.adapters.research_provider import visible_answer

    c, _, _, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    turn = send(subject, url, selection).json()["data"]
    task = turn["task"]

    class Insufficient(Reply):
        def generate(
            self, config, model, secret, history, query, evidence, authorize, publish, **kw
        ):
            with authorize():
                assert evidence
            result = visible_answer("rejected", evidence, fallback=())
            publish(result)
            return result

    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, Insufficient()).run_once()
    attempt = c.get(url + "/attempts/" + turn["attempt_id"]).json()["data"]
    snapshot = c.get(task["status_url"] + "/output").json()["data"]
    assert attempt["evidence"] == snapshot["citations"] == []
    assert "证据不足" in attempt["accepted_text"] == snapshot["text"]
    frames = c.get(task["events_url"]).text.strip().split("\n\n")
    deltas = [
        json.loads(line[6:])["payload"]
        for frame in frames
        if "event: delta\n" in frame
        for line in frame.splitlines()
        if line.startswith("data: ")
    ]
    assert [event["answer_citations"] for event in deltas] == [[]]
    with engine.connect() as conn:
        payload = conn.execute(sa.select(turns.c.payload)).scalar_one()
    assert payload["evidence_items"]


def test_research_member_worker_queue(subject, accepted_vector_run, tmp_path, monkeypatch):
    import importlib.util
    from pathlib import Path
    from threading import Event

    script = Path(__file__).resolve().parents[3] / "scripts/run_member_research.py"
    spec = importlib.util.spec_from_file_location("member_research", script)
    member = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(member)
    files = tmp_path / "knowledge-files"
    files.mkdir()
    url, selection = research(subject, accepted_vector_run, files)
    client, _, _, _, engine, key = subject
    private = tmp_path / "private"
    private.mkdir(mode=0o700)
    config = private / "db.env"
    config.write_text("RPB_DATABASE_URL=" + engine.url.render_as_string(hide_password=False))
    config.chmod(0o600)
    secret = private / "llm-demo.key"
    secret.write_bytes(key)
    secret.chmod(0o600)
    monkeypatch.setenv("RPB_DATABASE_URL", "forbidden-fallback")
    database = engine.url.database
    attempt = send(subject, url, selection).json()["data"]["attempt_id"]

    def status():
        return client.get(url + "/attempts/" + attempt).json()["data"]["status"]

    provider = Reply()
    monkeypatch.setattr(member, "ResearchProvider", lambda: provider)
    with pytest.raises(ValueError, match="socket"):
        member.run(tmp_path, "another_database", "once", Event())
    other = tmp_path / "other"
    other.mkdir()
    (other / "private").symlink_to(private)
    with pytest.raises(ValueError, match="Private"):
        member.run(other, database, "once", Event())
    bad = tmp_path / "invalid-socket"
    bad.mkdir()
    bad.chmod(0o755)
    original = config.read_text()
    invalid = engine.url.set(query={"host": str(bad)})
    config.write_text("RPB_DATABASE_URL=" + invalid.render_as_string(hide_password=False))
    with pytest.raises(ValueError, match="socket"):
        member.run(tmp_path, database, "once", Event())
    config.write_text(original)
    secret.chmod(0o644)
    with pytest.raises(ValueError, match="Private"):
        member.run(tmp_path, database, "once", Event())
    secret.chmod(0o600)
    secret.write_bytes(b"")
    with pytest.raises(ValueError, match="encryption key"):
        member.run(tmp_path, database, "once", Event())
    secret.write_bytes(key)
    monkeypatch.delenv("RPB_EMBEDDING_PYTHON", raising=False)
    monkeypatch.delenv("RPB_EMBEDDING_MODEL_DIR", raising=False)
    with pytest.raises(KeyError):
        member.run(tmp_path, database, "once", Event())
    monkeypatch.setattr(member, "embedding", QueryPort)
    member.run(tmp_path, database, "check", Event())
    stopped = Event()
    stopped.set()
    member.run(tmp_path, database, "serve", stopped)
    assert status() == "queued" and not provider.calls
    member.run(tmp_path, database, "once", Event())
    assert status() == "succeeded" and len(provider.calls) == 1
    member.run(tmp_path, database, "once", Event())
    assert len(provider.calls) == 1


@pytest.mark.parametrize("timing", ["before", "after"])
def test_unpublished_classified_document_does_not_invalidate_dispatched_turn(
    subject, accepted_vector_run, tmp_path, timing
):
    c, h, root, app, _, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    first = send(subject, url, selection).json()["data"]
    new_docs = []

    def classify_unpublished():
        result = c.post(
            root + "/construction-workspace/supplements/upload",
            headers=h | {"Idempotency-Key": str(uuid4())},
            data={"kind": "material", "title": "New unrelated note"},
            files={"file": ("later.txt", b"Unpublished extra material.", "text/plain")},
        )
        assert result.is_success, result.text
        source = result.json()["data"]["supplement"]["document_refs"][0]
        classify(c, h, root, source)
        new_docs.append(source)

    provider = Reply(**{timing: classify_unpublished})
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider).run_once()
    result = c.get(url + "/attempts/" + first["attempt_id"]).json()["data"]
    assert result["status"] == "succeeded", result
    assert result["accepted_text"] == provider.text
    assert len(new_docs) == len(provider.calls) == 1
    assert result["evidence"] and new_docs[0] not in json.dumps(result["evidence"])
    assert "Unpublished extra material" not in json.dumps(provider.calls[0][2])


@pytest.mark.parametrize("cancel", [False, True])
def test_research_live_paragraph_snapshot_fences(subject, accepted_vector_run, tmp_path, cancel):
    from rpb.adapters.research_provider import CitedAnswer, visible_answer

    c, h, _, app, _, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    turn = send(subject, url, selection).json()["data"]
    path = url + "/attempts/" + turn["attempt_id"]
    output = turn["task"]["status_url"] + "/output"
    snapshots = []

    class Live(Reply):
        def generate(
            self, config, model, secret, history, query, evidence, authorize, publish, **kw
        ):
            with authorize():
                item = evidence[0]
            first = visible_answer(
                f"First [{item['evidence']['id']}] «{item['excerpt']}»", evidence
            )
            publish(first)
            snapshots.append(c.get(output).json()["data"])
            if cancel:
                revision = c.get(path).json()["data"]["revision"]
                post(c, h, path + "/cancel", {"expected_revision": revision}, str(uuid4()))
            publish(CitedAnswer("\nNext [1]", first.citations))
            return str(first) + "\nNext [1]"

    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, Live()).run_once()
    assert snapshots[0]["execution_status"] == "running"
    assert snapshots[0]["text"] == "First [1]"
    assert len(snapshots[0]["citations"]) == 1
    attempt = c.get(path).json()["data"]
    assert attempt["status"] == ("cancelled" if cancel else "succeeded")
    assert attempt["accepted_text"] == (None if cancel else "First [1]\nNext [1]")
    final = c.get(output).json()["data"]
    assert final["text"] == ("First [1]" if cancel else attempt["accepted_text"])
    assert final["citations"] == snapshots[0]["citations"]


def test_research_stream_owner_boundary_and_revocation(subject, accepted_vector_run, tmp_path):
    from fastapi.testclient import TestClient
    from test_account_auth import ORIGIN, csrf, login, register

    from rpb.adapters.account import accounts

    c, _, _, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    task = send(subject, url, selection).json()["data"]["task"]
    owner = UUID(c.get("/api/v1/me").json()["data"]["id"])
    other = TestClient(app, base_url=ORIGIN)
    assert register(other, csrf(other), "Bob", "bob@example.invalid").status_code == 201
    login(other, csrf(other), "Bob")
    seen = []

    class Fence(Reply):
        def generate(
            self, config, model, secret, history, query, evidence, authorize, publish, **kw
        ):
            with authorize():
                pass
            publish("visible to owner")
            for path in [
                task["status_url"],
                task["events_url"],
                task["status_url"] + "/output",
                url + "/turns",
            ]:
                response = other.get(path)
                assert response.status_code == 404 and "visible to owner" not in response.text
                seen.append(path)
            with engine.begin() as conn:
                conn.execute(accounts.update().where(accounts.c.id == owner).values(enabled=False))
            publish("late")
            return "visible to ownerlate"

    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, Fence()).run_once()
    assert len(seen) == 4
    with engine.connect() as conn:
        row = conn.execute(sa.select(turns)).mappings().one()
        assert row["status"] != "succeeded"
        assert row["payload"]["partial_text"] == "visible to owner"
    assert c.get(task["status_url"] + "/output").status_code == 401
