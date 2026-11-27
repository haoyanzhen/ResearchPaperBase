"""Real committed build with five overlapping controlled graph requests."""

# ruff: noqa: F811
from threading import Barrier, Lock

import pytest
import sqlalchemy as sa
from test_ingestion_preview import FakePort, accepted_vector_run  # noqa: F401
from test_search_terms import subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.knowledge_build_tables import graph_extractions, graph_views
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.llm_provider import ProviderFailure


@pytest.fixture(autouse=True)
def many_chunks(monkeypatch):
    from test_paper_deduplication import RepeatedPapers

    original = RepeatedPapers.search

    def search(self, *args):
        result = original(self, *args)
        for item in result["items"]:
            item["abstract"] = "Alpha is a method. " * 130
        return result

    monkeypatch.setattr(RepeatedPapers, "search", search)


@pytest.mark.parametrize("fail", [False, True])
def test_five_overlap_and_failure_drains_without_publication(
    subject, accepted_vector_run, tmp_path, fail
):
    _, _, _, app, engine, _ = subject
    barrier, lock = Barrier(5, timeout=20), Lock()
    state = {"active": 0, "peak": 0, "calls": 0}

    class Graph:
        def extract(self, config, model, secret, text, metadata, authorize):
            with authorize():
                with lock:
                    state["calls"] += 1
                    number = state["calls"]
                    state["active"] += 1
                    state["peak"] = max(state["peak"], state["active"])
            try:
                if number <= 5:
                    barrier.wait()
                if fail and number == 3:
                    raise ProviderFailure("PROVIDER_TIMEOUT")
                return [], []
            finally:
                with lock:
                    state["active"] -= 1

    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, Graph()).run_once()
    assert state["peak"] == 5
    assert state["active"] == 0
    with engine.connect() as conn:
        if fail:
            assert state["calls"] == 5
            for table in (versions, graph_views, graph_extractions):
                assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0
        else:
            assert state["calls"] > 5
            assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 1
            assert (
                conn.scalar(sa.select(sa.func.count()).select_from(graph_extractions))
                == state["calls"]
            )
