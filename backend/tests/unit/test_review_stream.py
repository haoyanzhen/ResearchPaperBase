"""Chapter previews exercise the member transport and Worker with controlled SSE."""

import json
from io import BytesIO

import pytest
from test_analysis_provider import config
from test_review_worker import Store, empty

from rpb.adapters import review_generation as g
from rpb.adapters.llm_provider import HTTPProvider, ProviderFailure
from rpb.adapters.research_local import MODEL, LocalHTTP
from rpb.adapters.research_provider import CapacityProof, ResearchProvider


def event(obj):
    return b"data: " + json.dumps(obj, ensure_ascii=False).encode() + b"\n\n"


def delta(text, finish=None, **more):
    return event(
        {"choices": [{"index": 0, "delta": {"content": text, **more}, "finish_reason": finish}]}
    )


ABORT = event(
    {
        "error": {
            "type": "invalid_request_error",
            "code": "invalid_parameter_error",
            "message": (
                "Model output became abnormal while generating a JSON response for response_format."
            ),
        }
    }
)
DONE = b"data: [DONE]\n\n"
BODY = '[{"text":"已有完整句。","passages":[]},{"text":"尚未结束","passages":['


class Frames(BytesIO):
    def getheader(self, *args):
        return "text/event-stream"


def execute(monkeypatch, tmp_path, frames, commit=True):
    store = Store("chapter")
    store.job["config"] = dict(config("openai_chat"), base_url="http://127.0.0.1:8000/v1")
    store.job["model_selection"]["model_id"] = MODEL
    store.can_commit = commit
    execution, _ = empty(monkeypatch, tmp_path, store)
    calls = []

    def request(
        self, host, path, secret, protocol, version, payload, timeout, authorize, fmt, *, progress
    ):
        with authorize():
            calls.append(payload["messages"][0]["content"])
        progress.sent()
        stream = frames[len(calls) - 1]
        try:
            return progress.read(Frames(stream) if isinstance(stream, bytes) else stream)
        except (KeyError, TypeError, ValueError, IndexError, RecursionError) as error:
            raise ProviderFailure("PROVIDER_RESPONSE_INVALID", submitted=True) from error

    monkeypatch.setattr(HTTPProvider, "request", request)
    execution.provider = ResearchProvider(
        LocalHTTP(linux_member=True),
        lambda config, model: CapacityProof(model, "test", 100000, 2048, 128, lambda body: 500),
    )
    assert execution.run_once()
    return store, calls


@pytest.mark.parametrize("ending", [ABORT, b"", DONE, b'data: {"choic', b'data: {"text":"\xe4'])
def test_stream_interruption_preserves_text_without_more_calls(monkeypatch, tmp_path, ending):
    s, calls = execute(monkeypatch, tmp_path, [delta(BODY[:15]) + delta(BODY[15:]) + ending])
    assert calls == [g.CHAPTER]
    assert s.result["unverified"] and s.result["markdown"] == "已有完整句。\n\n尚未结束"
    assert not s.result["evidence"] and "review_issues" not in s.result


@pytest.mark.parametrize("first_wins", [True, False])
def test_pick_one_draft_across_attempts(monkeypatch, tmp_path, first_wins):
    short = '[{"text":"半句","passages":[]}]'
    first, second = (BODY, short) if first_wins else (short, BODY)
    s, calls = execute(
        monkeypatch, tmp_path, [delta(first, "length") + DONE, delta(second) + ABORT]
    )
    assert calls == [g.CHAPTER, g.CHAPTER_RETRY]
    assert s.result["unverified"] and s.result["markdown"] == "已有完整句。\n\n尚未结束"


@pytest.mark.parametrize("error", [TimeoutError, ConnectionResetError])
def test_stream_read_error_is_private_and_commit_is_fenced(monkeypatch, tmp_path, error, caplog):
    class Broken(Frames):
        def readline(self, *args):
            line = super().readline(*args)
            if not line:
                raise error()
            return line

    for allowed in (False, True):
        s, calls = execute(
            monkeypatch, tmp_path, [Broken(delta(BODY, reasoning_content="不要泄漏"))], allowed
        )
        assert calls == [g.CHAPTER]
        if allowed:
            assert s.result["unverified"] and "不要泄漏" not in str(s.result)
        else:
            assert s.result is None and s.failure == "STATE_REVISION_CONFLICT"
    assert "已有完整句" not in caplog.text


@pytest.mark.parametrize(
    "reject",
    [
        delta("", refusal="拒绝"),
        delta("", "content_filter"),
        event({"error": {"code": "invalid_parameter_error", "message": "Blocked"}}),
        event({"error": {"code": "permission_denied"}}),
        b"data: broken\n",
        b'data: {"choic\n',
    ],
)
def test_refusal_never_revives_a_discarded_attempt(monkeypatch, tmp_path, reject):
    s, calls = execute(monkeypatch, tmp_path, [delta(BODY, "length") + DONE, delta(BODY) + reject])
    assert len(calls) == 2 and s.result is None and s.failure


def test_no_partial_text_from_hidden_or_secret_delta(monkeypatch, tmp_path):
    for chunk in (delta("", reasoning_content=BODY), delta(BODY.replace("尚未结束", "secret"))):
        s, calls = execute(monkeypatch, tmp_path, [chunk + ABORT])
        assert len(calls) == 1 and s.result is None and s.failure


def test_complete_rewrite_has_priority_and_audit_stays_independent(monkeypatch, tmp_path):
    valid = '[{"text":"合格正文。","passages":[]}]'
    s, calls = execute(
        monkeypatch,
        tmp_path,
        [delta(BODY, "length") + DONE, delta(valid, "stop") + DONE, delta(BODY) + ABORT],
    )
    assert calls == [g.CHAPTER, g.CHAPTER_RETRY, g.CHAPTER_ASSESS]
    assert s.result["markdown"].endswith("合格正文。") and s.result["review_incomplete"]
    assert not s.result.get("unverified")


def test_more_complete_supported_response_not_more_characters():
    ref = {"id": "ref", "asset_id": "A", "locator": {"start_offset": 0}}
    passages = {"P1": g.Passage(ref, 0, 1, "a"), "P2": g.Passage(ref, 1, 2, "b")}
    weak = [{"text": "残句" * 90, "passages": ["P2"]}]
    strong = [{"text": "可读。", "passages": ["P1"]}]
    for options in ([weak, strong], [strong, weak]):
        proposal, citations = g.best_chapter_preview(options, passages, "")
        assert proposal["markdown"] == "可读。 [1 p1]"
        assert [item["excerpt"] for item in citations] == ["a"]
