# ruff: noqa: F811
"""Controlled follow-up searches on real published project versions."""

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_incremental_vector_view import EmptyGraph, published_baseline_and_second_run
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_project_maintenance import archive, confirmed, preview
from test_research_turns import send
from test_research_worker import QueryPort, Reply, research
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters import research_worker
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_tables import heads
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.research_worker import ResearchWorker


class Planner(Reply):
    def __init__(self, decisions, after_send=None):
        super().__init__()
        self.decisions = iter(decisions)
        self.requests = []
        self.after_send = after_send

    def followup(self, config, model, secret, history, query, evidence, authorize, record_capacity):
        with authorize():
            self.requests.append((query, evidence))
        if self.after_send:
            self.after_send()
        return next(self.decisions)


@pytest.mark.parametrize("advance_head", [True, False])
def test_followup_reads_bound_view_and_merges_new_hits(
    subject, accepted_vector_run, tmp_path, monkeypatch, advance_head
):
    c, h, root, app, engine, _ = subject
    base, _, _ = published_baseline_and_second_run(
        subject, accepted_vector_run, tmp_path, EmptyGraph()
    )

    def publish():
        assert FirstPublicationWorker(
            app.state.run_store, tmp_path, FakePort, EmptyGraph()
        ).run_once()

    if not advance_head:
        publish()
    url = post(c, h, root + "/research-sessions", {}, str(uuid4())).headers["location"]
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    selection = accepted_vector_run[3]["request"]["model_selection"]
    attempt = send(subject, url, selection, "zzoriginal", str(uuid4())).json()["data"]
    vectors = research_worker.vector_candidates
    views = []

    def single_hit(conn, project, vector_view, profile, scope, query_vector):
        hits = vectors(conn, project, vector_view, profile, scope, query_vector)
        views.append(vector_view)
        return hits[:1] if len(views) == 1 else hits[-1:]

    monkeypatch.setattr(research_worker, "vector_candidates", single_hit)
    provider = Planner(
        ["zzalternate", "zzthird"], lambda: publish() if advance_head and len(views) == 1 else None
    )
    assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, provider).run_once()
    saved = c.get(url + "/attempts/" + attempt["attempt_id"]).json()["data"]
    assert saved["status"] == "succeeded", saved
    assert len(views) == 3 and len(set(views)) == 1
    assert [q for q, _ in provider.requests] == ["zzoriginal", "zzoriginal"]
    assert len(provider.requests[0][1]) == 1
    assert len(provider.requests[1][1]) == len(saved["evidence"]) == (1 if advance_head else 2)
    assert len(provider.calls) == 1 and provider.calls[0][1] == "zzoriginal"
    with engine.connect() as conn:
        current = conn.scalar(sa.select(heads.c.version_id))
        row = conn.execute(sa.select(turns)).mappings().one()
    assert current != base and row["knowledge_version_id"] == (base if advance_head else current)
    trace = row["payload"]["retrieval_trace"]
    assert trace["followup_decisions"] == trace["followup_searches"] == 2


@pytest.mark.parametrize(
    "action", ["cancel", "archive", "invalid", "scope_changed", "repeat", "stop"]
)
def test_followup_stop_and_dispatch_fences(subject, accepted_vector_run, tmp_path, action):
    c, h, root, app, engine, _ = subject
    url, selection = research(subject, accepted_vector_run, tmp_path)
    attempt = send(subject, url, selection).json()["data"]
    path = url + "/attempts/" + attempt["attempt_id"]
    embedded = []

    class CountingPort(QueryPort):
        def embed_query_window(self, text):
            vector = super().embed_query_window(text)
            embedded.append(text)
            return vector

    def interrupt():
        if action == "cancel":
            rev = c.get(path).json()["data"]["revision"]
            assert (
                post(c, h, path + "/cancel", {"expected_revision": rev}, str(uuid4())).status_code
                == 200
            )
        elif action == "archive":
            project = c.get(root).json()["data"]
            proof = preview(c, h, root, project, "archive").json()["data"]
            assert archive(c, h, root, confirmed(proof)).status_code == 200
        elif action == "scope_changed":
            raise research_worker.ScopeChanged()
        elif action == "invalid":
            raise ProviderFailure("PROVIDER_RESPONSE_INVALID")

    query = {"repeat": "question", "stop": None}.get(action, "new terms")
    provider = Planner([query], interrupt)
    assert ResearchWorker(app.state.research_store, tmp_path, CountingPort, provider).run_once()
    assert len(provider.requests) == 1 and embedded == ["question"]
    with engine.connect() as conn:
        row = conn.execute(sa.select(turns)).mappings().one()
    assert row["attempt_id"] == UUID(attempt["attempt_id"])
    if action in ("repeat", "stop"):
        assert row["status"] == "succeeded" and len(provider.calls) == 1
    else:
        assert row["status"] == ("cancelled" if action in ("cancel", "archive") else "failed")
        assert not provider.calls and not row["payload"].get("accepted_text")
