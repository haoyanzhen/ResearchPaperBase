from contextlib import contextmanager
from types import SimpleNamespace
from uuid import UUID

import pytest

from rpb.adapters import review_generation as g
from rpb.adapters import review_worker as worker
from rpb.adapters.llm_provider import ProviderFailure
from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity

PROJECT = UUID(int=1)
OWNER = UUID(int=2)
VERSION = UUID(int=3)


class Store:
    def __init__(self, operation="outline"):
        self.job = {
            "id": "job",
            "project_id": str(PROJECT),
            "owner_id": str(OWNER),
            "knowledge_version_id": str(VERSION),
            "model_selection": {"model_id": "test"},
            "config": {},
            "topic": "光变",
            "scope": "",
            "requirements": "",
            "operation": operation,
            "input_dependencies": {"source_revisions": {"brief": "r1"}},
            "submission_source_ids": ["brief"] if operation == "outline" else [],
            "chapter_id": "chapter",
            "outline": {
                "title": "光变",
                "abstract_prompt": "测量方法",
                "chapters": [
                    {"id": "chapter", "title": "测量", "type": "方法", "key_points": ["观测"]}
                ],
            },
        }
        self.result = None
        self.failure = None
        self.can_read_derived = True
        self.can_commit = True

    def claim(self):
        return self.job

    @contextmanager
    def permit(self, job, *, include_submission=False):
        if include_submission and not self.can_read_derived:
            raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
        yield None, {"id": PROJECT}, "secret"

    def finish(self, job, proposal, *, validate):
        if not self.can_commit:
            raise ProviderFailure("STATE_REVISION_CONFLICT")
        validate(None, {"id": PROJECT})
        self.result = proposal

    def fail(self, job, code):
        self.failure = code


class Provider:
    def __init__(self):
        self.calls = []

    def capacity(self, config, model, history, query, *, secret, authorize, system):
        with authorize():
            return GenerationCapacity("test", "verified", 4096, 256, 128, lambda items: 100)

    def review_proposal(self, config, model, secret, query, evidence, authorize, system):
        with authorize():
            self.calls.append(system)
        if system == g.OUTLINE:
            return {
                "title": "主题",
                "abstract_prompt": "根据现有材料分析范围",
                "chapters": [
                    {
                        "title": "本次范围",
                        "type": "背景",
                        "required": True,
                        "key_points": ["资料缺口"],
                    }
                ],
            }
        if system == g.OUTLINE_ASSESS:
            return {
                "chapters": [
                    {
                        "support_summary": "支撑有限",
                        "suggestion": "收集独立观测",
                        "low_support": True,
                    }
                ],
                "issues": [],
            }
        if system == g.CHAPTER:
            return {"paragraphs": [{"text": "研究设想仍待观测。", "passages": []}]}
        return {"issues": []}


def empty(monkeypatch, tmp_path, store):
    def read(conn, files, project, actor, state, version):
        assert version == VERSION
        scope = SimpleNamespace(
            limited=False,
            chunk_ids=set(),
            node_ids=set(),
            edge_ids=set(),
            label_ids=set(),
            support_ids=set(),
        )
        return SimpleNamespace(
            manifest_digest="frozen-manifest",
            edges=(),
            chunks=(),
            chunk_rows={},
            citation_documents={},
            vector_view="v",
            graph_view="g",
            scope=scope,
        )

    def no_embedding(_):
        pytest.fail("empty pinned membership should not invoke the embedder")

    provider = Provider()
    monkeypatch.setattr(worker, "load", lambda *args: {})
    monkeypatch.setattr(worker, "read_published_query", read)
    monkeypatch.setattr(
        worker, "read_scope", lambda *args: read(None, None, None, None, None, VERSION).scope
    )
    monkeypatch.setattr(worker, "dependency_allowed", lambda *args: store.can_read_derived)
    monkeypatch.setattr(
        worker,
        "register",
        lambda conn, pid, vid, items: None if not items else pytest.fail("invented refs"),
    )
    return worker.ReviewWorker(store, tmp_path, no_embedding, provider), provider


@pytest.mark.parametrize("operation", ["outline", "chapter"])
def test_empty_version_is_a_valid_writing_input(monkeypatch, tmp_path, operation):
    store = Store(operation)
    execution, provider = empty(monkeypatch, tmp_path, store)
    assert execution.run_once()
    assert store.failure is None
    if operation == "outline":
        assert provider.calls == [g.OUTLINE, g.OUTLINE_ASSESS]
        assert store.result["chapters"][0]["risk_codes"]
    else:
        assert provider.calls == [g.CHAPTER, g.CHAPTER_ASSESS]
        assert store.result["evidence"] == []
        assert "没有可用的项目证据" in store.result["markdown"]
    assert store.result["input_dependencies"] == {
        "source_ids": ["brief"],
        "source_revisions": {"brief": "r1"},
    }


def test_initial_submission_exception_does_not_authorize_reuse_of_derived_draft(
    monkeypatch, tmp_path
):
    store = Store()
    store.can_read_derived = False
    execution, provider = empty(monkeypatch, tmp_path, store)
    assert execution.run_once()
    assert provider.calls == [g.OUTLINE]
    assert store.failure == "STATE_OPERATION_NOT_ALLOWED"
    assert store.result is None


def test_fenced_result_is_rejected_after_provider_completed(monkeypatch, tmp_path):
    store = Store("chapter")
    store.can_commit = False
    execution, provider = empty(monkeypatch, tmp_path, store)
    assert execution.run_once()
    assert provider.calls == [g.CHAPTER, g.CHAPTER_ASSESS]
    assert store.failure == "STATE_REVISION_CONFLICT"
    assert store.result is None


def test_invalid_pinned_version_never_dispatches_model(monkeypatch, tmp_path):
    store = Store()
    execution, provider = empty(monkeypatch, tmp_path, store)

    def invalid(*args):
        raise ProviderFailure("STORAGE_FILE_UNAVAILABLE")

    monkeypatch.setattr(worker, "read_published_query", invalid)
    assert execution.run_once()
    assert store.failure == "STORAGE_FILE_UNAVAILABLE" and store.result is None
    assert provider.calls == []
