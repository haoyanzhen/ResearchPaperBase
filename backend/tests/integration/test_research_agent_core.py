# ruff: noqa: F811
"""Real publications, attempts and dispatch fences, with a controlled E model."""

import json
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_incremental_vector_view import EmptyGraph, published_baseline_and_second_run
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_paper_screening import classify
from test_project_maintenance import archive, confirmed, preview
from test_research_turns import send, setup_turns
from test_research_worker import QueryPort, research
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_tables import heads
from rpb.adapters.research_provider import CapacityProof, ResearchProvider
from rpb.adapters.research_turn_tables import receipts, turns
from rpb.adapters.research_worker import ResearchWorker

FREE_TARIFF = {"generation": 0, "count": 0, "metadata": 0, "embedding": 0, "limit": 0}


@pytest.fixture(autouse=True)
def controlled_tariff(monkeypatch):
    monkeypatch.setenv("RPB_RESEARCH_TARIFF", json.dumps(FREE_TARIFF))
    monkeypatch.delenv("RPB_RESEARCH_AGENT_DISABLED", raising=False)


def proof(config, model):
    return CapacityProof(
        model,
        "controlled-wire-bytes-v1",
        100000,
        1024,
        128,
        lambda body: len(json.dumps(body).encode()),
    )


class Interrupted(BaseException):
    """The worker disappears without invoking its exception handler."""


class AgentHTTP:
    def __init__(self, *, before=None, after=None, fault=None, search=False):
        self.before, self.after, self.fault, self.search = before, after, fault, search
        self.sent = []
        self.answer = None

    def request(self, base, path, secret, protocol, version, body, timeout, authorize):
        if self.before:
            self.before()
        with authorize():
            self.sent.append(body["messages"])
            if self.fault == "wire_crash":
                raise Interrupted()
        if self.after:
            self.after()
        if self.fault == "timeout":
            raise TimeoutError()
        if self.fault == "crash":
            raise Interrupted()
        system = body["messages"][0]["content"]
        packet = json.loads(body["messages"][-1]["content"])
        if not packet["evidence"]:
            self.answer = "No project evidence is available."
            return {"choices": [{"message": {"content": self.answer}, "finish_reason": "stop"}]}
        if system.startswith("Decide whether to search"):
            result = {"query": None}
        elif system.startswith("Plan project research"):
            first = packet["evidence"][0]
            search = self.search and len(self.sent) == 1
            result = {
                "questions": [
                    {"id": "q1", "need": "Reported result", "gap": "More details" if search else ""}
                ],
                "links": [
                    {
                        "qid": "q1",
                        "claim": first["excerpt"].strip().splitlines()[0][:128],
                        "span": "s1",
                        "role": "supports",
                    }
                ]
                if not self.search or search
                else [],
                "action": {"kind": "search", "query": "alternate query"}
                if search
                else {"kind": "finish"},
            }
            if self.fault == "foreign":
                result["links"][0]["span"] = "s999"
            if self.fault == "extra":
                result["action"]["project_id"] = str(uuid4())
        elif system.startswith("Synthesize project research"):
            source = next(item for item in packet["evidence"] if item["span"] == "s1")
            self.answer = source["excerpt"].strip().splitlines()[0]
            result = {
                "claims": [
                    {
                        "qid": "q1",
                        "kind": "direct",
                        "text": self.answer,
                        "sources": [{"span": "s1", "quote": self.answer}],
                    }
                ]
            }
        elif system.startswith("Audit project research"):
            result = {} if self.fault == "audit" else {"issues": []}
        else:
            pytest.fail(f"unexpected E request: {system[:45]}")
        return {"choices": [{"message": {"content": json.dumps(result)}, "finish_reason": "stop"}]}


def worker(subject, tmp_path, http, tokenizer=proof):
    return ResearchWorker(
        subject[3].state.research_store, tmp_path, QueryPort, ResearchProvider(http, tokenizer)
    )


def read_attempt(subject, value):
    with subject[4].connect() as conn:
        return (
            conn.execute(sa.select(turns).where(turns.c.attempt_id == UUID(value["attempt_id"])))
            .mappings()
            .one()
        )


@pytest.fixture
def queued(subject, accepted_vector_run, tmp_path, monkeypatch):
    c, h, *_ = subject
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    url, selection = research(subject, accepted_vector_run, tmp_path)
    rev = c.get(url).json()["data"]["revision"]
    value = send(subject, url, selection).json()["data"]
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "B")
    replay = post(
        c,
        h,
        url + "/messages",
        {"expected_revision": rev, "text": "question", "model_selection": selection},
        "send-research-message",
    )
    assert replay.json()["data"]["attempt_id"] == value["attempt_id"]
    assert read_attempt(subject, value)["payload"]["research_strategy"] == "E"
    return url + "/attempts/" + value["attempt_id"], value


def test_agent_frozen_replay_settled_calls_and_cited_output(subject, queued, tmp_path):
    path, value = queued
    http = AgentHTTP(search=True)
    runner = worker(subject, tmp_path, http)
    assert runner.run_once() and not runner.run_once()
    saved = subject[0].get(path).json()["data"]
    assert saved["status"] == "succeeded", saved
    assert saved["accepted_text"] == http.answer + " [1]"
    assert saved["research_report"] == {
        "searches": 1,
        "questions": 1,
        "unresolved": 0,
        "stop": "stop",
    }
    assert len(saved["evidence"]) == 1
    assert [msgs[0]["content"].split()[0] for msgs in http.sent] == [
        "Plan",
        "Plan",
        "Synthesize",
        "Audit",
        "Audit",
    ]
    data = read_attempt(subject, value)["payload"]
    calls = [item for item in data["agent_calls"] if item["kind"] == "generation"]
    assert len(calls) == len(http.sent) == len({item["call_id"] for item in calls})
    assert all(item["status"] == "settled" and item["request_digest"] for item in calls)
    embedded = [item for item in data["agent_calls"] if item["kind"] == "embedding"]
    assert len(embedded) == 2 and all(item["status"] == "settled" for item in embedded)
    summary = data["retrieval_trace"]["agent_summary"]
    assert summary["steps"] == 2 and summary["stop"] == "stop"
    assert "alternate query" not in json.dumps(data["agent_calls"])
    snapshot = subject[0].get(value["task"]["status_url"] + "/output").json()["data"]
    assert snapshot["text"] == saved["accepted_text"] and snapshot["citations"] == saved["evidence"]
    events = subject[0].get(value["task"]["events_url"]).text
    assert events.count("event: done") == 1 and "event: delta" in events
    stages = [
        e["event_payload"]["stage"] for e in data["events"] if e.get("event_type") == "status"
    ]
    assert list(dict.fromkeys(stages)) == [
        "retrieval",
        "packing",
        "planning",
        "followup",
        "synthesis",
        "reviewing",
    ]
    assert "alternate query" not in events and "agent_calls" not in events


@pytest.mark.parametrize("action", ["cancel", "archive"])
@pytest.mark.parametrize("timing", ["before", "after"])
def test_agent_dispatch_races_do_not_publish(subject, queued, tmp_path, action, timing):
    path, value = queued
    c, h, root, *_ = subject

    def revoke():
        if action == "cancel":
            revision = c.get(path).json()["data"]["revision"]
            response = post(c, h, path + "/cancel", {"expected_revision": revision}, str(uuid4()))
        else:
            project = c.get(root).json()["data"]
            confirmation = preview(c, h, root, project, "archive").json()["data"]
            response = archive(c, h, root, confirmed(confirmation))
        assert response.status_code == 200, response.text

    http = AgentHTTP(**{timing: revoke})
    runner = worker(subject, tmp_path, http)
    assert runner.run_once() and not runner.run_once()
    row = read_attempt(subject, value)
    assert row["status"] == "cancelled"
    assert len(http.sent) == int(timing == "after")
    assert not row["payload"].get("accepted_text")
    assert not row["payload"].get("partial_text") and not row["payload"].get("evidence")
    assert not any(e.get("event_type") in {"delta", "citation"} for e in row["payload"]["events"])


@pytest.mark.parametrize(
    "fault", ["foreign", "extra", "timeout", "audit", "count", "crash", "wire_crash"]
)
def test_agent_rejects_invalid_or_uncertain_work_without_retry(subject, queued, tmp_path, fault):
    _, value = queued
    http = AgentHTTP(fault=fault)

    def bad_count(config, model):
        raise ValueError("unavailable tokenizer")

    runner = worker(subject, tmp_path, http, bad_count if fault == "count" else proof)
    if fault in ("crash", "wire_crash"):
        with pytest.raises(Interrupted):
            runner.run_once()
        stale = read_attempt(subject, value)
        assert stale["status"] == "running"
        expired = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
        with subject[4].begin() as conn:
            conn.execute(
                turns.update()
                .where(turns.c.id == stale["id"])
                .values(payload={**stale["payload"], "lease_until": expired})
            )
    assert runner.run_once() and not runner.run_once()
    row = read_attempt(subject, value)
    assert row["status"] == "failed" and row["text"] == "question"
    assert len(http.sent) == {"count": 0, "audit": 3}.get(fault, 1)
    assert not row["payload"].get("accepted_text")
    assert not row["payload"].get("partial_text") and not row["payload"].get("evidence")
    assert not any(e.get("event_type") in {"delta", "citation"} for e in row["payload"]["events"])
    if fault in ("timeout", "crash", "wire_crash"):
        calls = [c for c in row["payload"]["agent_calls"] if c["kind"] == "generation"]
        assert [c["status"] for c in calls] == ["unknown"]


def test_agent_stale_execution_cannot_commit_or_dispatch_again(subject, queued, tmp_path):
    _, value = queued
    new_execution = str(uuid4())

    def replace_generation():
        stale = read_attempt(subject, value)
        with subject[4].begin() as conn:
            conn.execute(
                turns.update()
                .where(turns.c.id == stale["id"])
                .values(payload={**stale["payload"], "execution_attempt_id": new_execution})
            )

    http = AgentHTTP(after=replace_generation)
    assert worker(subject, tmp_path, http).run_once()
    current = read_attempt(subject, value)
    assert len(http.sent) == 1
    assert current["payload"]["execution_attempt_id"] == new_execution
    assert current["status"] == "running" and not current["payload"].get("accepted_text")


def test_agent_published_head_changes_preserve_admission_and_followup_history(
    subject, accepted_vector_run, tmp_path, monkeypatch
):
    c, h, root, app, engine, _ = subject
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    base, _, _ = published_baseline_and_second_run(
        subject, accepted_vector_run, tmp_path, EmptyGraph()
    )
    url = post(c, h, root + "/research-sessions", {}, str(uuid4())).headers["location"]
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    selection = accepted_vector_run[3]["request"]["model_selection"]
    prior = send(subject, url, selection, "first question").json()["data"]
    prior_path = url + "/attempts/" + prior["attempt_id"]

    def publish_once():
        if len(first.sent) == 1:
            assert FirstPublicationWorker(
                app.state.run_store, tmp_path, FakePort, EmptyGraph()
            ).run_once()

    first = AgentHTTP(after=publish_once, search=True)
    assert worker(subject, tmp_path, first).run_once()
    saved = c.get(prior_path).json()["data"]
    assert saved["status"] == "succeeded", saved
    assert saved["task"]["knowledge_version_id"] == str(base)
    assert read_attempt(subject, prior)["knowledge_version_id"] == base
    with engine.connect() as conn:
        latest = conn.scalar(sa.select(heads.c.version_id))
    assert latest != base
    classify(c, h, root, prior["turn"]["user_message"]["id"])
    followup = send(subject, url, selection, "second question", str(uuid4())).json()["data"]
    second = AgentHTTP()
    assert worker(subject, tmp_path, second).run_once()
    current = read_attempt(subject, followup)
    assert current["status"] == "succeeded" and current["knowledge_version_id"] == latest
    assert [m["content"] for m in second.sent[0][1:-1]] == [
        "first question",
        saved["accepted_text"],
    ]
    prior_row = read_attempt(subject, prior)
    assert (
        prior_row["payload"]["input_dependencies"]["source_revisions"].items()
        <= current["payload"]["input_dependencies"]["source_revisions"].items()
    )
    assert c.get(prior_path).json()["data"]["evidence"] == saved["evidence"]
    resolution = c.get(
        root + "/evidence/" + saved["evidence"][0]["id"], params={"knowledge_version_id": str(base)}
    )
    assert resolution.json()["data"]["resolution"]["integrity"] == "verified"


@pytest.mark.parametrize("selected,expected", [(None, "B"), ("B+", "B+"), ("E", "E")])
def test_agent_strategy_is_frozen_on_acceptance(subject, monkeypatch, selected, expected):
    if selected is None:
        monkeypatch.delenv("RPB_RESEARCH_STRATEGY", raising=False)
    else:
        monkeypatch.setenv("RPB_RESEARCH_STRATEGY", selected)
    url, selection, _ = setup_turns(subject)
    value = send(subject, url, selection).json()["data"]
    assert read_attempt(subject, value)["payload"]["research_strategy"] == expected


@pytest.fixture
def waiting_empty(subject, queued, tmp_path):
    from rpb.adapters.project import projects
    from rpb.adapters.search_terms import load, save

    path, value = queued
    c, h, _, _, engine, _ = subject
    with engine.begin() as conn:
        project = conn.execute(sa.select(projects)).mappings().one()
        state = load(conn, project)
        for source in state["sources"].values():
            source["classification"]["confirmation_status"] = "unconfirmed"
        save(conn, project, state)
    http = AgentHTTP()
    runner = worker(subject, tmp_path, http)
    assert runner.run_once()
    waiting = c.get(path).json()["data"]
    assert waiting["status"] == "waiting_user"
    confirm = {
        "expected_revision": waiting["revision"],
        "confirmation_token": waiting["confirmations"][0]["confirmation_token"],
        "acknowledged_risk_ids": ["no_project_evidence"],
    }

    assert not http.sent
    return path, value, confirm, runner, http


@pytest.mark.parametrize("cancel_first", [False, True])
def test_agent_empty_confirmation_and_cancel_never_dispatch(subject, waiting_empty, cancel_first):
    c, h, *_ = subject
    path, value, confirm, runner, http = waiting_empty

    def cancel():
        revision = c.get(path).json()["data"]["revision"]
        result = post(c, h, path + "/cancel", {"expected_revision": revision}, str(uuid4()))
        assert result.status_code == 200

    if cancel_first:
        cancel()
    result = post(c, h, path + "/continue-without-evidence", confirm, str(uuid4()))
    if cancel_first:
        assert result.status_code == 412, result.text
        assert result.json()["error"]["code"] == "STATE_REVISION_CONFLICT"
    else:
        assert result.status_code == 202, result.text
        cancel()
    assert not runner.run_once() and not http.sent
    assert read_attempt(subject, value)["status"] == "cancelled"


def test_b_plus_keeps_query_protocol_and_uses_reviewed_synthesis(
    subject, accepted_vector_run, tmp_path, monkeypatch
):
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "B+")
    url, selection = research(subject, accepted_vector_run, tmp_path)
    value = send(subject, url, selection).json()["data"]
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    http = AgentHTTP()
    assert worker(subject, tmp_path, http).run_once()
    saved = read_attempt(subject, value)
    assert saved["status"] == "succeeded"
    assert [m[0]["content"].split()[0] for m in http.sent] == [
        "Decide",
        "Synthesize",
        "Audit",
        "Audit",
    ]
    assert saved["payload"]["accepted_text"] == http.answer + " [1]"


def test_agent_changed_payload_rejected_before_handoff(subject, queued, tmp_path):
    _, value = queued

    class ChangedWire(AgentHTTP):
        def request(self, base, path, secret, protocol, version, body, timeout, authorize):
            body["messages"][-1]["content"] = "substituted"
            return super().request(base, path, secret, protocol, version, body, timeout, authorize)

    http = ChangedWire()
    runner = worker(subject, tmp_path, http)
    assert runner.run_once() and not runner.run_once()
    row = read_attempt(subject, value)
    assert not http.sent and row["status"] == "failed"
    assert not row["payload"].get("accepted_text")


def test_agent_lost_receipt_expires_once_and_late_settlement_cannot_resume(
    subject, queued, tmp_path, monkeypatch
):
    from rpb.adapters.research_dispatch import Dispatch

    _, value = queued
    interrupted = []
    settle = Dispatch._settle

    def disconnect(dispatch, call_id, status, response):
        if not http.sent:
            return settle(dispatch, call_id, status, response)
        interrupted.append((dispatch, call_id, status, response))
        raise Interrupted()

    monkeypatch.setattr(Dispatch, "_settle", disconnect)
    http = AgentHTTP()
    runner = worker(subject, tmp_path, http)
    with pytest.raises(Interrupted):
        runner.run_once()
    stale = read_attempt(subject, value)
    assert len(http.sent) == 1 and stale["status"] == "running"
    assert stale["payload"]["agent_calls"][-1]["status"] == "sending"
    expired = (datetime.now(UTC) - timedelta(seconds=1)).isoformat()
    with subject[4].begin() as conn:
        conn.execute(
            turns.update()
            .where(turns.c.id == stale["id"])
            .values(payload={**stale["payload"], "lease_until": expired})
        )
    assert runner.run_once() and not runner.run_once()
    failed = read_attempt(subject, value)
    assert failed["status"] == "failed"
    assert failed["payload"]["agent_calls"][-1]["status"] == "unknown"
    (receipt,) = interrupted
    settle(*receipt)
    after = read_attempt(subject, value)
    settle(*receipt)
    assert read_attempt(subject, value) == after
    assert after["status"] == "failed" and not after["payload"].get("accepted_text")
    (call,) = [item for item in after["payload"]["agent_calls"] if item["kind"] == "generation"]
    assert call["status"] == "settled" and call["call_id"] == receipt[1]
    assert after["payload"]["events"] == failed["payload"]["events"]
    assert len(http.sent) == 1 and not runner.run_once()


@pytest.mark.parametrize("limit", [None, 0, 21])
def test_agent_admission_requires_bounded_tariff(subject, monkeypatch, limit):
    c, _, _, _, engine, _ = subject
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    if limit is None:
        monkeypatch.delenv("RPB_RESEARCH_TARIFF")
    else:
        monkeypatch.setenv(
            "RPB_RESEARCH_TARIFF", json.dumps({**FREE_TARIFF, "generation": 1, "limit": limit})
        )
    url, selection, _ = setup_turns(subject)
    before = c.get(url).json()["data"]["revision"]
    result = send(subject, url, selection)
    assert result.status_code == 409, result.text
    assert result.json()["error"]["code"] == "STATE_OPERATION_NOT_ALLOWED"
    assert c.get(url).json()["data"]["revision"] == before
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(turns)) == 0
        assert conn.scalar(sa.select(sa.func.count()).select_from(receipts)) == 0


@pytest.mark.parametrize("disabled", [False, True])
def test_agent_confirmed_empty_generation_remains_gated_and_metered(
    subject, waiting_empty, monkeypatch, disabled
):
    c, h, *_ = subject
    path, value, confirm, runner, http = waiting_empty
    result = post(c, h, path + "/continue-without-evidence", confirm, str(uuid4()))
    assert result.status_code == 202, result.text
    if disabled:
        monkeypatch.setenv("RPB_RESEARCH_AGENT_DISABLED", "1")
    assert runner.run_once() and not runner.run_once()
    row = read_attempt(subject, value)
    calls = row["payload"].get("agent_calls", [])
    assert not any(item["kind"] == "embedding" for item in calls)
    if disabled:
        assert not http.sent and row["status"] == "failed"
        assert not row["payload"].get("accepted_text")
    else:
        assert len(http.sent) == 1 and row["status"] == "succeeded"
        assert row["payload"]["accepted_text"] == http.answer
        assert not row["payload"].get("evidence") and row["payload"]["no_evidence"]
        (call,) = [item for item in calls if item["kind"] == "generation"]
        assert call["status"] == "settled" and call["request_digest"]


def test_agent_exact_generation_budget_and_tariff_stay_frozen(
    subject, accepted_vector_run, tmp_path, monkeypatch
):
    tariff = {**FREE_TARIFF, "generation": 1, "limit": 22}
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    monkeypatch.setenv("RPB_RESEARCH_TARIFF", json.dumps(tariff))
    url, selection = research(subject, accepted_vector_run, tmp_path)
    result = send(subject, url, selection)
    assert result.status_code == 202, result.text
    monkeypatch.setenv("RPB_RESEARCH_TARIFF", json.dumps(FREE_TARIFF))
    http = AgentHTTP()
    assert worker(subject, tmp_path, http).run_once()
    row = read_attempt(subject, result.json()["data"])
    assert row["status"] == "succeeded" and row["payload"]["agent_tariff"] == tariff
    calls = row["payload"]["agent_calls"]
    assert all(
        call["fee_bound"] == tariff[call["kind"]] and call["status"] == "settled" for call in calls
    )
    assert sum(call["fee_bound"] for call in calls) == len(http.sent) == 4


@pytest.mark.parametrize(
    "mode", ["audit", "length", "no_refs", "rewrite", "plan", "legacy", "paragraphs"]
)
def test_advisory_frozen_delivery(subject, accepted_vector_run, tmp_path, monkeypatch, mode):
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    monkeypatch.setenv("RPB_RESEARCH_DELIVERY", "advisory")
    url, selection = research(subject, accepted_vector_run, tmp_path)
    c, h, *_ = subject
    value = post(
        c,
        h,
        url + "/messages",
        {
            "expected_revision": c.get(url).json()["data"]["revision"],
            "text": "question",
            "model_selection": selection,
            "agent_constraint": "strict",
        },
    ).json()["data"]
    monkeypatch.delenv("RPB_RESEARCH_DELIVERY")

    if mode == "legacy":
        old = read_attempt(subject, value)
        payload = dict(old["payload"])
        del payload["agent_constraint"]
        with subject[4].begin() as conn:
            conn.execute(turns.update().where(turns.c.id == old["id"]).values(payload=payload))

    class AdvisoryHTTP(AgentHTTP):
        def request(self, base, path, secret, protocol, version, body, timeout, authorize):
            system = body["messages"][0]["content"]
            if system.startswith("Plan") and mode != "plan":
                return super().request(
                    base, path, secret, protocol, version, body, timeout, authorize
                )
            with authorize():
                self.sent.append(body["messages"])
            finish = "stop"
            if system.startswith("Write"):
                assert "response_format" not in body
                content = "Useful answer. " + ("[s999:1]" if mode == "no_refs" else "[s1:1]")
                if mode == "paragraphs":
                    content += "\nSecond paragraph. [s1:1]"
                if mode == "length":
                    finish = "length"
            elif system.startswith("Review"):
                content = {
                    "audit": "bad",
                    "rewrite": json.dumps(
                        {"issues": [{"line": 1, "reason": "check", "evidence": "s1:1"}]}
                    ),
                }.get(mode, '{"issues":[]}')
            else:
                assert system.startswith(("Plan", "Correct"))
                content = "bad"
            return {"choices": [{"message": {"content": content}, "finish_reason": finish}]}

    http = AdvisoryHTTP()
    assert worker(subject, tmp_path, http).run_once()
    saved = read_attempt(subject, value)
    data = saved["payload"]
    assert saved["status"] == "succeeded" and data["delivery_mode"] == "advisory"
    assert data["accepted_text"].startswith("Useful answer.")
    assert ("截断" in data["accepted_text"]) == (mode == "length")
    assert ("复核未完成" in data["accepted_text"]) == (mode in ("audit", "rewrite"))
    assert len(data["evidence"]) == int(mode != "no_refs")
    assert "s999" not in data["accepted_text"]
    assert all(c["status"] == "settled" for c in data["agent_calls"])
    assert len(http.sent) == 3 + int(mode == "rewrite")
    deltas = [e["event_payload"]["text"] for e in data["events"] if e.get("event_type") == "delta"]
    if mode == "paragraphs":
        assert deltas == ["Useful answer. [1]", "\nSecond paragraph. [1]"]
    else:
        assert deltas == [data["accepted_text"]]
    assert "".join(deltas) == data["accepted_text"]


def test_constraint_admission_replay_and_unavailable(subject, monkeypatch):
    c, h, *_ = subject
    url, selection, _ = setup_turns(subject)
    body = dict(
        expected_revision=c.get(url).json()["data"]["revision"],
        text="compare",
        model_selection=selection,
    )
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "B")
    monkeypatch.setenv("RPB_RESEARCH_DELIVERY", "advisory")
    assert not c.get(url + "/turns").json()["data"].get("agent_constraint_available")
    for value in ["other", None, "free"]:
        response = post(c, h, url + "/messages", dict(body, agent_constraint=value), str(uuid4()))
        assert (
            response.status_code in (400, 422) if value != "free" else response.status_code == 409
        )
    assert c.get(url + "/turns").json()["data"]["items"] == []
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    assert c.get(url + "/turns").json()["data"]["agent_constraint_available"]
    key = str(uuid4())
    retired = post(c, h, url + "/messages", dict(body, agent_constraint="guided"), key)
    assert retired.status_code == 409
    assert c.get(url + "/turns").json()["data"]["items"] == []
    assert c.get(url).json()["data"]["revision"] == body["expected_revision"]
    first = post(c, h, url + "/messages", body, key)
    assert first.status_code == 202
    value = first.json()["data"]
    assert read_attempt(subject, value)["payload"]["agent_constraint"] == "free"
    monkeypatch.delenv("RPB_RESEARCH_DELIVERY")
    assert post(c, h, url + "/messages", body, key).json()["data"] == value
    assert (
        post(c, h, url + "/messages", dict(body, agent_constraint="strict"), key).status_code == 409
    )


def test_guided_only_replays_an_existing_receipt(
    subject, accepted_vector_run, tmp_path, monkeypatch
):
    monkeypatch.setenv("RPB_RESEARCH_STRATEGY", "E")
    monkeypatch.setenv("RPB_RESEARCH_DELIVERY", "advisory")
    c, h, *_ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    body = dict(
        expected_revision=c.get(url).json()["data"]["revision"],
        text="old question",
        model_selection=selection,
        agent_constraint="guided",
    )
    key = str(uuid4())
    # Simulate the previous release accepting the task, then upgrade before execution.
    with monkeypatch.context() as old:
        old.setattr("rpb.adapters.research_turns.NEW_CONSTRAINTS", ("free", "guided", "strict"))
        response = post(c, h, url + "/messages", body, key)
        assert response.status_code == 202
        original = response.json()["data"]
    assert post(c, h, url + "/messages", body, key).json()["data"] == original
    assert (
        post(c, h, url + "/messages", dict(body, agent_constraint="free"), key).status_code == 409
    )
    assert post(c, h, url + "/messages", body, str(uuid4())).status_code == 409

    class FrozenHTTP(AgentHTTP):
        def request(self, base, path, secret, protocol, version, body, timeout, authorize):
            if body["messages"][0]["content"].startswith("Plan"):
                return super().request(
                    base, path, secret, protocol, version, body, timeout, authorize
                )
            with authorize():
                self.sent.append(body["messages"])
            return {
                "choices": [{"message": {"content": "Answer. [s1:1]"}, "finish_reason": "stop"}]
            }

    http = FrozenHTTP(search=True)
    runner = worker(subject, tmp_path, http)
    assert runner.run_once()
    assert not runner.run_once()
    assert [m[0]["content"].split()[0] for m in http.sent] == ["Plan", "Write"]
    items = c.get(url + "/turns").json()["data"]["items"]
    assert len(items) == 1
    attempt = items[0]["attempts"][0]
    assert attempt["agent_constraint"] == "guided" and attempt["status"] == "succeeded"
    assert len(attempt["evidence"]) == 1
    assert post(c, h, url + "/messages", body, key).json()["data"] == original
    assert not runner.run_once()
