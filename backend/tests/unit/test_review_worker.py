import json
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
                "expanded_brief": {
                    "topic": "恒星光变",
                    "scope": "短周期",
                    "background": "测光观测",
                },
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
        assert store.result["expanded_brief"] == {
            "topic": "恒星光变",
            "scope": "短周期",
            "background": "测光观测",
        }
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


def test_chapter_assessment_with_separated_fields_never_saves_a_draft(monkeypatch, tmp_path):
    store = Store("chapter")
    execution, provider = empty(monkeypatch, tmp_path, store)
    original = provider.review_proposal

    def split_issue(config, model, secret, query, evidence, authorize, system):
        if system == g.CHAPTER_ASSESS:
            with authorize():
                provider.calls.append(system)
                return {
                    "issues": [
                        {"description": "The wording overstates the result"},
                        {"suggestion": "Qualify the estimate"},
                    ]
                }
        return original(config, model, secret, query, evidence, authorize, system)

    monkeypatch.setattr(provider, "review_proposal", split_issue)
    assert execution.run_once()
    assert provider.calls == [g.CHAPTER, g.CHAPTER_ASSESS]
    assert store.failure == "PROVIDER_RESPONSE_INVALID"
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


@pytest.mark.parametrize(
    "format_fields, marker", [({}, "[1]"), ({"citation_format": "paper_passage"}, "[1 p1]")]
)
def test_independent_review_sends_saved_body_and_original_citations_separately(
    monkeypatch, tmp_path, format_fields, marker
):
    store = Store("chapter_review")
    old_version, ref_id = UUID(int=11), UUID(int=12)
    store.job["review_subject"] = {
        **format_fields,
        "content": {"content": f"Saved human Markdown {marker}"},
        "evidence": [
            {"knowledge_version_id": str(old_version), "id": str(ref_id), "asset_id": "asset"}
        ],
    }
    execution, provider = empty(monkeypatch, tmp_path, store)

    def resolve(conn, files, project, version, identity):
        assert (project, version, identity) == (PROJECT, old_version, ref_id)
        return {"text_source_kind": "abstract_fallback", "excerpt": "Original excerpt"}

    def assess(config, model, secret, query, evidence, authorize, system):
        with authorize():
            provider.calls.append(system)
            value = json.loads(query)
            assert value["saved_markdown"] == f"Saved human Markdown {marker}"
            assert evidence == []  # The admitted new version is empty.
            assert value["original_citations"] == [
                {
                    "marker": marker,
                    "knowledge_version_id": str(old_version),
                    "text_source_kind": "abstract_fallback",
                    "excerpt": "Original excerpt",
                }
            ]
        return {
            "issues": [{"description": "Check attribution", "suggestion": "Label the abstract"}]
        }

    monkeypatch.setattr(worker, "resolve", resolve)
    monkeypatch.setattr(provider, "review_proposal", assess)
    assert execution.run_once() and store.failure is None
    assert provider.calls == [g.CHAPTER_REVIEW]
    assert store.result["review_issues"][0]["description"] == "Check attribution"
    assert not ({"markdown", "evidence"} & store.result.keys())
    assert store.result["evidence_context"]["knowledge_version_id"] == str(VERSION)


def test_packed_evidence_restriction_then_restore_blocks_real_dispatch(monkeypatch, tmp_path):
    store = Store("chapter_review")
    store.job["review_subject"] = {"content": {"content": "Saved body"}, "evidence": []}
    execution, provider = empty(monkeypatch, tmp_path, store)

    def classification(revision, kind):
        return {
            "source": {"source_id": "paper", "content_revision": "text-r1"},
            "revision": revision,
            "classification": kind,
            "confirmation_status": "confirmed",
        }

    original = {
        "policies": {},
        "sources": {"paper": {"classification": classification("r1", "public")}},
    }
    corrected = classification("r3", "public")
    restricted_then_restored = {
        "policies": {},
        "sources": {"paper": {"classification": corrected}},
        "classification_audit": [
            dict(classification("r2", "private"), access_sequence=0),
            dict(corrected, access_sequence=1),
        ],
    }
    state = original
    monkeypatch.setattr(worker, "load", lambda *args: state)
    read = worker.read_published_query

    def with_evidence(*args):
        data = read(*args)
        data.chunk_rows["chunk"] = {
            "text_revision_id": "text-r1",
            "dependencies": {"source_revisions": {"paper": "text-r1"}},
        }
        return data

    monkeypatch.setattr(worker, "read_published_query", with_evidence)
    monkeypatch.setattr(
        worker,
        "pack_ranked_evidence",
        lambda *args: SimpleNamespace(
            items=[{"evidence": {"id": "packed"}}],
            used_tokens=20,
            budget_limited=False,
        ),
    )
    monkeypatch.setattr(
        g,
        "label_passages",
        lambda *args: {
            "P1": SimpleNamespace(reference={"target": {"text_revision_id": "text-r1"}}),
        },
    )
    monkeypatch.setattr(g, "model_sources", lambda items, passages: items)

    def dispatch(config, model, secret, query, evidence, authorize, system):
        nonlocal state
        state = restricted_then_restored
        with authorize():
            pytest.fail("The formerly restricted excerpt reached the provider")

    monkeypatch.setattr(provider, "review_proposal", dispatch)
    assert execution.run_once()
    assert store.failure == "STATE_OPERATION_NOT_ALLOWED" and store.result is None


@pytest.mark.parametrize(
    "incomplete", [None, {"topic": "主题", "scope": "范围", "background": " "}]
)
def test_incomplete_generated_brief_cannot_commit_outline(monkeypatch, tmp_path, incomplete):
    store = Store("outline")
    execution, provider = empty(monkeypatch, tmp_path, store)
    original = provider.review_proposal

    def without_expansion(*args, **kwargs):
        draft = original(*args, **kwargs)
        if "expanded_brief" in draft:
            if incomplete is None:
                del draft["expanded_brief"]
            else:
                draft["expanded_brief"] = incomplete
        return draft

    monkeypatch.setattr(provider, "review_proposal", without_expansion)
    assert execution.run_once()
    assert provider.calls == [g.OUTLINE]
    assert store.failure is not None
    assert store.result is None


def test_existing_outline_review_assesses_saved_structure_without_regeneration(
    monkeypatch, tmp_path
):
    store = Store("outline_review")
    store.job["outline"]["chapters"][0].update(required=False, order=0)
    execution, provider = empty(monkeypatch, tmp_path, store)
    original = provider.review_proposal

    def assess(config, model, secret, query, evidence, authorize, system):
        assert system == g.OUTLINE_ASSESS
        plan = json.loads(query)["draft"]["chapters"][0]
        assert plan == {
            "title": "测量",
            "type": "方法",
            "key_points": ["观测"],
            "order": 0,
            "required": False,
        }
        return original(config, model, secret, query, evidence, authorize, system)

    monkeypatch.setattr(provider, "review_proposal", assess)
    assert execution.run_once() and not store.failure
    assert provider.calls == [g.OUTLINE_ASSESS]
    assert store.result["chapters"][0]["risk_codes"] == ["low_support_0"]
    assert "expanded_brief" not in store.result


@pytest.mark.parametrize("invalid_assessment", [False, True])
def test_review_uses_structured_model_calls_without_a_research_turn(
    monkeypatch, tmp_path, invalid_assessment
):
    from test_analysis_provider import config, response

    from rpb.adapters.research_provider import CapacityProof, ResearchProvider

    store = Store("chapter")
    store.job["config"] = config("openai_chat")
    execution, _ = empty(monkeypatch, tmp_path, store)
    requests = []

    class Transport:
        def request(self, host, path, secret, protocol, version, body, timeout, authorize):
            with authorize():
                requests.append(body)
            if len(requests) == 1:
                return response(protocol, '{"paragraphs":[{"text":"待验证。","passages":[]}]}')
            return response(protocol, "invalid" if invalid_assessment else '{"issues":[]}')

    def capacity(config, model):
        return CapacityProof(model, "test-bytes", 100000, 2048, 128, lambda b: len(json.dumps(b)))

    execution.provider = ResearchProvider(Transport(), capacity)
    assert execution.run_once()
    assert [request["messages"][0]["content"] for request in requests] == [
        g.CHAPTER,
        g.CHAPTER_ASSESS,
    ]
    for request in requests:
        assert request["response_format"] == {"type": "json_object"}
        assert [m["role"] for m in request["messages"]] == ["system", "user"]
        assert json.loads(request["messages"][1]["content"])["evidence"] == []
    writing, audit = [
        json.loads(json.loads(req["messages"][1]["content"])["question"]) for req in requests
    ]
    assert writing["assigned_chapter"]["key_points"] == ["观测"]
    assert writing["confirmed_outline"]["title"] == "光变"
    assert "confirmed_outline" not in audit["brief"]
    assert audit["coverage_questions"] == ["观测"]
    assert audit["chapter"]["paragraphs"] == [{"text": "待验证。", "passages": []}]
    if invalid_assessment:
        assert store.failure == "PROVIDER_RESPONSE_INVALID"
        assert store.result is None
    else:
        assert store.failure is None
        assert "待验证。" in store.result["markdown"]
        assert store.result["evidence"] == []
