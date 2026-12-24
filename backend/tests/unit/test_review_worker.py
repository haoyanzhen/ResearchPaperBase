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


def test_separated_fields_never_become_advice_but_keep_the_valid_draft(monkeypatch, tmp_path):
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
    assert store.failure is None
    assert "研究设想仍待观测。" in store.result["markdown"]
    assert store.result["review_incomplete"] is True
    assert store.result["review_issues"] == []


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


@pytest.mark.parametrize(
    ("reply", "finish", "incomplete"),
    [
        ('{"issues":[]}', "stop", False),
        ("[]", "stop", False),
        ("invalid", "stop", True),
        ('{"issues":[]}', "length", True),
        pytest.param('{"issues":[  ' + " " * 8192, "length", True, id="whitespace-limit"),
        ('{"issues":[],"issues":[]}', "stop", True),
        ('[{"description":"a","suggestion":"b","omitted_passages":["P999"]}]', "stop", True),
        ('[{"description":"a","suggestion":"b","extra":true}]', "stop", True),
    ],
)
def test_review_uses_structured_model_calls_without_a_research_turn(
    monkeypatch, tmp_path, reply, finish, incomplete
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
            result = response(protocol, reply)
            result["choices"][0]["finish_reason"] = finish
            return result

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
    assert store.failure is None
    assert "待验证。" in store.result["markdown"]
    assert store.result["evidence"] == []
    assert store.result["review_issues"] == []
    assert store.result.get("review_incomplete", False) is incomplete


@pytest.mark.parametrize(
    "system",
    [g.CHAPTER_ASSESS, g.CHAPTER_REVIEW, g.CHAPTER, g.OUTLINE_ASSESS, g.FINAL_REVIEW],
    ids=["auto", "manual", "draft", "outline", "final"],
)
def test_only_chapter_advice_accepts_complete_arrays(monkeypatch, system):
    from rpb.adapters.research_provider import ResearchProvider

    provider = ResearchProvider()
    issues = [{"description": "第 1 段残句", "suggestion": "补全句子"}]
    monkeypatch.setattr(provider, "_complete", lambda *args: json.dumps(issues))
    args = ({}, "model", "", "", [], None, system)
    if system in (g.CHAPTER_ASSESS, g.CHAPTER_REVIEW):
        assert provider.review_proposal(*args) == {"issues": issues}
    else:
        with pytest.raises(ProviderFailure):
            provider.review_proposal(*args)


@pytest.mark.parametrize(
    ("code", "save"),
    [
        ("PROVIDER_TIMEOUT", True),
        ("PROVIDER_RATE_LIMITED", True),
        ("CONFIG_CONNECTION_FAILED", True),
        ("CONFIG_SECRET_UNAVAILABLE", False),
        ("STATE_OPERATION_NOT_ALLOWED", False),
        ("STATE_REVISION_CONFLICT", False),
    ],
)
def test_only_recoverable_self_review_errors_preserve_draft(monkeypatch, tmp_path, code, save):
    store = Store("chapter")
    execution, provider = empty(monkeypatch, tmp_path, store)
    original = provider.review_proposal

    def fail_assessment(*args):
        if args[-1] == g.CHAPTER_ASSESS:
            raise ProviderFailure(code)
        return original(*args)

    monkeypatch.setattr(provider, "review_proposal", fail_assessment)
    assert execution.run_once()
    if save:
        assert store.failure is None
        assert store.result["review_incomplete"] and store.result["review_issues"] == []
        store.can_commit = False
        store.result = None
        assert execution.run_once()
        assert store.failure == "STATE_REVISION_CONFLICT"
    else:
        assert store.failure == code
    assert store.result is None


def test_draft_fits_but_self_review_exceeds_context(monkeypatch, tmp_path):
    from test_analysis_provider import config, response

    from rpb.adapters.research_provider import CapacityProof, ResearchProvider

    store = Store("chapter")
    store.job["config"] = config("openai_chat")
    execution, _ = empty(monkeypatch, tmp_path, store)
    calls = []

    class Transport:
        def request(self, host, path, secret, protocol, version, body, timeout, authorize):
            with authorize():
                calls.append(body["messages"][0]["content"])
            return response(protocol, '{"paragraphs":[{"text":"有效原稿。","passages":[]}]}')

    def capacity(config, model):
        def count(body):
            return 4100 if body["messages"][0]["content"] == g.CHAPTER_ASSESS else 500

        return CapacityProof(model, "test", 5000, 2048, 128, count)

    execution.provider = ResearchProvider(Transport(), capacity)
    assert execution.run_once()
    assert calls == [g.CHAPTER]
    assert store.failure is None
    assert "有效原稿。" in store.result["markdown"]
    assert store.result["review_incomplete"] and not store.result["review_issues"]


def test_paged_history_retains_only_unresolved_incomplete_status():
    from rpb.adapters.review import chapter_history_summary

    ok = {"content_revision": "v1", "issues": []}
    failed = dict(ok, incomplete=True)
    chapter = {"revision": "v1", "review_history": [ok] * 20 + [failed]}
    assert chapter_history_summary(chapter)["review_history"] == [failed]
    chapter["review_history"].append(ok)
    assert chapter_history_summary(chapter)["review_history"] == []
    assert chapter["review_history"][-2] is failed


@pytest.mark.parametrize("operation", ["chapter", "chapter_review"])
def test_cannot_fall_back_on_bad_body_or_failed_independent_review(
    monkeypatch, tmp_path, operation
):
    store = Store(operation)
    human = {"content": {"content": "人工原稿"}, "evidence": []}
    store.job["review_subject"] = human
    execution, provider = empty(monkeypatch, tmp_path, store)

    def invalid(*args):
        with args[-2]():
            provider.calls.append(args[-1])
        if operation == "chapter":
            return {"paragraphs": [{"text": "错误引用。", "passages": ["P999"]}]}
        raise ProviderFailure("PROVIDER_TIMEOUT")

    monkeypatch.setattr(provider, "review_proposal", invalid)
    assert execution.run_once()
    assert provider.calls == [g.CHAPTER if operation == "chapter" else g.CHAPTER_REVIEW]
    assert store.result is None
    assert store.failure == (
        "PROVIDER_RESPONSE_INVALID" if operation == "chapter" else "PROVIDER_TIMEOUT"
    )
    assert human["content"]["content"] == "人工原稿"


def test_chapter_prompts_cover_observed_scientific_review_errors():
    assert "Finish every sentence" in g.CHAPTER
    for prompt in (g.CHAPTER_ASSESS, g.CHAPTER_REVIEW):
        assert "Review this chapter alone" in prompt
        assert "unfinished" in prompt
        assert "inverse scales" in prompt
        assert "draft actually makes the claim" in prompt
        assert "Preserve source uncertainty" in prompt


@pytest.mark.parametrize("wrapped", [True, False])
def test_chapter_array_matches_object_and_preserves_review_input(monkeypatch, tmp_path, wrapped):
    from test_analysis_provider import config, response

    from rpb.adapters.research_provider import CapacityProof, ResearchProvider

    paragraphs = [{"text": text, "passages": []} for text in ("条纹跟踪功能在于", "第二段。")]
    store = Store("chapter")
    store.job["config"] = config("openai_chat")
    execution, _ = empty(monkeypatch, tmp_path, store)
    calls = []

    class Transport:
        def request(self, host, path, secret, protocol, version, body, timeout, authorize):
            with authorize():
                calls.append(body["messages"][0]["content"])
            if len(calls) == 1:
                data = {"paragraphs": paragraphs} if wrapped else paragraphs
                return response(protocol, json.dumps(data))
            audit = json.loads(json.loads(body["messages"][1]["content"])["question"])
            assert audit["chapter"] == {"paragraphs": paragraphs}
            return response(protocol, '{"issues":[]}')

    def capacity(config, model):
        return CapacityProof(model, "test", 100000, 2048, 128, lambda b: len(json.dumps(b)))

    execution.provider = ResearchProvider(Transport(), capacity)
    assert execution.run_once()
    assert store.failure is None
    assert store.result["markdown"].endswith("条纹跟踪功能在于\n\n第二段。")
    assert calls == [g.CHAPTER, g.CHAPTER_ASSESS]
    assert not store.result.get("review_incomplete") and store.result["review_issues"] == []


@pytest.mark.parametrize(
    "reply",
    [
        "[]",
        '[{"text":"缺少证据字段"}]',
        '[{"text":"好","passages":[]},{"text":"坏"}]',
        '[{"text":"重复","text":"字段","passages":[]}]',
        '[{"text":"多余","passages":[],"arbitrary":false}]',
        '[{"text":"格式错误","passages":"P1"}]',
        '[{"text":"截断","passages":[]}',
    ],
)
def test_malformed_chapter_arrays_do_not_supply_a_draft(monkeypatch, reply):
    from rpb.adapters.research_provider import ResearchProvider

    provider = ResearchProvider()
    monkeypatch.setattr(provider, "_complete", lambda *args: reply)
    with pytest.raises(ProviderFailure):
        provider.review_proposal({}, "model", "", "", [], None, g.CHAPTER)


@pytest.mark.parametrize(
    ("first", "finish", "retry"),
    [
        ('{"paragraphs":[{"text":"法国科学院"}]}', "stop", True),
        ('[{"text":"缺少字段"}]', "stop", True),
        ('{"paragraphs":[]}', "stop", True),
        ('{"paragraphs":[', "stop", True),
        ("   ", "stop", True),
        ('{"paragraphs":[', "length", True),
        ('{"paragraphs":[{"text":"错误引用","passages":["P999"]}]}', "stop", False),
        ("filtered", "content_filter", False),
    ],
)
def test_chapter_retries_only_unusable_writing_output(monkeypatch, tmp_path, first, finish, retry):
    from test_analysis_provider import config, response

    from rpb.adapters.research_provider import CapacityProof, ResearchProvider

    store = Store("chapter")
    store.job["config"] = config("openai_chat")
    execution, _ = empty(monkeypatch, tmp_path, store)
    calls = []
    counted = []
    valid = '[{"text":"有效的第二稿。","passages":[]}]'

    class Transport:
        def request(self, host, path, secret, protocol, version, body, timeout, authorize):
            with authorize():
                calls.append(body)
            if len(calls) == 1:
                result = response(protocol, first)
                result["choices"][0]["finish_reason"] = finish
                return result
            return response(protocol, valid if len(calls) == 2 else '{"issues":[]}')

    def capacity(config, model):
        def count(body):
            counted.append(body)
            return len(json.dumps(body))

        return CapacityProof(model, "test", 100000, 2048, 128, count)

    execution.provider = ResearchProvider(Transport(), capacity)
    assert execution.run_once()
    if not retry:
        assert len(calls) == 1 and store.result is None and store.failure
        return
    assert len(calls) == 3
    assert [c["messages"][0]["content"] for c in calls] == [
        g.CHAPTER,
        g.CHAPTER_RETRY,
        g.CHAPTER_ASSESS,
    ]
    assert g.CHAPTER != g.CHAPTER_RETRY
    assert calls[0]["messages"][1:] == calls[1]["messages"][1:]
    assert calls[1]["response_format"] == {"type": "json_object"}
    assert calls[1] in counted
    audit = json.loads(json.loads(calls[-1]["messages"][1]["content"])["question"])
    assert audit["chapter"]["paragraphs"] == json.loads(valid)
    assert store.failure is None and store.result["markdown"].endswith("有效的第二稿。")


@pytest.mark.parametrize("mode", ["twice", "revoked", "timeout", "conflict"])
def test_chapter_retry_limit_and_fences(monkeypatch, tmp_path, mode):
    store = Store("chapter")
    execution, provider = empty(monkeypatch, tmp_path, store)
    original = provider.review_proposal

    def propose(*args):
        if args[-1] == g.CHAPTER_ASSESS:
            return original(*args)
        with args[-2]():
            provider.calls.append(args[-1])
        if mode == "timeout":
            raise ProviderFailure("PROVIDER_TIMEOUT")
        if len(provider.calls) == 1:
            if mode == "revoked":
                store.can_read_derived = False
            return {"paragraphs": [{"text": "未完的"}]}
        if mode == "conflict":
            store.can_commit = False
            return {"paragraphs": [{"text": "合法但迟到。", "passages": []}]}
        return {"paragraphs": []}

    monkeypatch.setattr(provider, "review_proposal", propose)
    assert execution.run_once()
    assert store.result is None
    expected = {
        "twice": (2, "PROVIDER_RESPONSE_INVALID"),
        "revoked": (1, "STATE_OPERATION_NOT_ALLOWED"),
        "timeout": (1, "PROVIDER_TIMEOUT"),
        "conflict": (3, "STATE_REVISION_CONFLICT"),
    }
    assert (len(provider.calls), store.failure) == expected[mode]


@pytest.mark.parametrize(
    ("protocol", "payload"),
    [
        ("openai_chat", {"choices": [{"finish_reason": "length", "message": {"content": "{"}}]}),
        (
            "openai_responses",
            {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}},
        ),
        ("anthropic_messages", {"stop_reason": "max_tokens"}),
        ("gemini_content", {"candidates": [{"finishReason": "MAX_TOKENS"}]}),
    ],
)
def test_only_writer_labels_protocol_truncation_as_incomplete(protocol, payload):
    from contextlib import nullcontext

    from test_analysis_provider import HTTP, config
    from test_research_provider import proof

    from rpb.adapters.research_provider import ResearchProvider

    for prompt in (g.CHAPTER, g.CHAPTER_ASSESS):
        provider = ResearchProvider(HTTP(payload), proof)
        with pytest.raises(ProviderFailure) as exc:
            provider.review_proposal(
                config(protocol), "test", "secret", "q", [], nullcontext, prompt
            )
        assert isinstance(exc.value, g.IncompleteChapter) == (prompt == g.CHAPTER)


@pytest.mark.parametrize(
    ("protocol", "payload"),
    [
        (
            "openai_chat",
            {"choices": [{"finish_reason": "stop", "message": {"refusal": "no", "content": ""}}]},
        ),
        (
            "openai_responses",
            {
                "status": "completed",
                "output": [{"type": "message", "content": [{"type": "refusal"}]}],
            },
        ),
    ],
)
def test_explicit_provider_refusal_is_not_a_truncated_chapter(protocol, payload):
    from contextlib import nullcontext

    from test_analysis_provider import HTTP, config
    from test_research_provider import proof

    from rpb.adapters.research_provider import ResearchProvider

    with pytest.raises(ProviderFailure) as exc:
        ResearchProvider(HTTP(payload), proof).review_proposal(
            config(protocol), "test", "secret", "q", [], nullcontext, g.CHAPTER
        )
    assert not isinstance(exc.value, g.IncompleteChapter)


@pytest.mark.parametrize(
    "reply",
    [
        '{"paragraphs":[{"text":"可读原文。","passages":["P999"]},'
        '{"text":"未完成[1 p1]","passages":[]}]}',
        '[{"text":"可读原文。","passages":["P999"]},{"text":"未完成[1 p1]"}]',
        '{"paragraphs":[{"text":"可读原文。"},{"text":"未完成[1 p1]"}]}',
    ],
)
def test_retry_only_exposes_plain_unverified_text(monkeypatch, tmp_path, reply):
    store = Store("chapter")
    execution, provider = empty(monkeypatch, tmp_path, store)
    calls = []

    def invalid(*args):
        with args[-2]():
            calls.append(args[-1])
        if args[-1] == g.CHAPTER:
            return {"paragraphs": []}
        if reply.startswith("{"):
            return json.loads(reply)
        raise g.IncompleteChapter(json.loads(reply))

    monkeypatch.setattr(provider, "review_proposal", invalid)
    assert execution.run_once()
    assert calls == [g.CHAPTER, g.CHAPTER_RETRY]
    assert store.result["unverified"] is True
    assert store.result["markdown"] == "可读原文。\n\n未完成［1 p1］"
    assert store.result["evidence"] == []
    assert store.result["unverified_paragraphs"] == [1, 2]
    assert "review_issues" not in store.result


@pytest.mark.parametrize("mode", ["length", "stop", "secret", "conflict", "no_text"])
def test_preview_from_provider_cannot_bypass_commit_or_expose_metadata(monkeypatch, tmp_path, mode):
    from test_analysis_provider import config, response

    from rpb.adapters.research_provider import CapacityProof, ResearchProvider

    store = Store("chapter")
    store.job["config"] = config("openai_chat")
    execution, _ = empty(monkeypatch, tmp_path, store)
    calls = []

    class Transport:
        def request(self, host, path, secret, protocol, version, body, timeout, authorize):
            with authorize():
                calls.append(body)
            if len(calls) == 1:
                return response(protocol, "[]")
            store.can_commit = mode != "conflict"
            raw = '[{"text":"保留原文。","passages":[]},{"text":"后段","passages":['
            if mode == "secret":
                raw = raw.replace("后段", secret)
            if mode == "no_text":
                raw = '{"reasoning":"隐藏","message":"不要展示"}'
            result = response(protocol, raw)
            if mode != "stop":
                result["choices"][0]["finish_reason"] = "length"
            return result

    execution.provider = ResearchProvider(
        Transport(),
        lambda config, model: CapacityProof(model, "test", 100000, 2048, 128, lambda body: 500),
    )
    assert execution.run_once() and len(calls) == 2
    if mode in ("length", "stop"):
        assert store.result["unverified"] and store.result["markdown"] == "保留原文。\n\n后段"
    else:
        assert store.result is None and store.failure


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_partial_output_from_retry_uses_visible_paragraphs_only(protocol):
    from contextlib import nullcontext

    from test_analysis_provider import HTTP, config
    from test_research_provider import proof

    from rpb.adapters.research_provider import ResearchProvider

    text = '{"paragraphs":[{"text":"明确的原文","passages":['
    payload = {
        "openai_chat": {
            "choices": [
                {
                    "finish_reason": "length",
                    "message": {"content": text, "reasoning_content": "隐藏推理"},
                }
            ]
        },
        "openai_responses": {
            "status": "incomplete",
            "incomplete_details": {"reason": "max_output_tokens"},
            "output": [
                {"type": "reasoning", "text": "隐藏推理"},
                {"type": "message", "content": [{"type": "output_text", "text": text}]},
            ],
        },
        "anthropic_messages": {
            "stop_reason": "max_tokens",
            "content": [
                {"type": "thinking", "thinking": "隐藏推理"},
                {"type": "text", "text": text},
            ],
        },
        "gemini_content": {
            "candidates": [
                {
                    "finishReason": "MAX_TOKENS",
                    "content": {"parts": [{"thought": True, "text": "隐藏推理"}, {"text": text}]},
                }
            ]
        },
    }[protocol]
    with pytest.raises(g.IncompleteChapter) as error:
        ResearchProvider(HTTP(payload), proof).review_proposal(
            config(protocol), "test", "secret", "q", [], nullcontext, g.CHAPTER_RETRY
        )
    assert error.value.partial == [{"text": "明确的原文"}]
