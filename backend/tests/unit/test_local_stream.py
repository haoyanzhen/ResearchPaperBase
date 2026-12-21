"""Member vLLM timeout, stage recovery and pinned-scope regression cases."""

import json
from contextlib import nullcontext
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_analysis_provider import config, response

from rpb.adapters import knowledge_query_scope as scope
from rpb.adapters import local_stream
from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.local_stream import LocalStream
from rpb.adapters.research_provider import ResearchProvider


class Frames(BytesIO):
    def getheader(self, *_):
        return "text/event-stream"


def frame(content, finish=None):
    return (
        b"data: "
        + json.dumps(
            {"choices": [{"delta": {"content": content}, "index": 0, "finish_reason": finish}]}
        ).encode()
        + b"\n\n"
    )


DONE = b"data: [DONE]\n"


def test_sse_extended_generation_and_private_progress(monkeypatch, caplog):
    clock = [0]
    monkeypatch.setattr(local_stream, "monotonic", lambda: clock[0])
    stream = LocalStream(120, {"max_tokens": 8192})
    assert stream.next == 10
    stream.sent()
    assert stream.next == 120

    class Timed(Frames):
        def readline(self, *a):
            line = super().readline(*a)
            if line.startswith(b"data: {"):
                clock[0] += 45
            return line

    result = stream.read(Timed(frame("private") + frame("内容") + frame("1", "stop") + DONE))
    assert clock[0] == 135 and result["choices"][0]["message"]["content"] == "private内容1"
    assert "private" not in caplog.text
    assert stream.deadline == 376


@pytest.mark.parametrize(
    "data", [b"", frame("answer") + DONE, frame("answer", "stop"), b"data: x\n", b"x" * 65537]
)
def test_broken_stream_never_becomes_success(data):
    with pytest.raises(ValueError):
        LocalStream(120, {}).read(Frames(data))


@pytest.mark.parametrize("offset", [0, 1, 2])
def test_timeout_first_idle_and_absolute(monkeypatch, offset):
    clock = [0]
    monkeypatch.setattr(local_stream, "monotonic", lambda: clock[0])
    s = LocalStream(120, {})
    s.sent()

    class Stalled(Frames):
        def readline(self, *a):
            line = super().readline(*a)
            if line.startswith(b":"):
                clock[0] += [120, 60, 50][offset]
            return line

    with pytest.raises(TimeoutError):
        s.read(Stalled((b"" if not offset else frame("a")) + (b":heartbeat\n" + frame("x")) * 10))
    assert clock[0] == [120, 60, 400][offset]


def answer(outputs):
    class Stub(ResearchProvider):
        def _complete(self, *args):
            value = next(outputs)
            if isinstance(value, Exception):
                raise value
            return value

    evidence = [
        dict(
            evidence=dict(id="star", locator={"start_offset": 3}),
            excerpt="Vega was measured at 405 nm.",
        )
    ]
    published = []
    text = Stub(SimpleNamespace(streaming_chat=True)).generate(
        {}, "model", "", (), "Vega?", evidence, nullcontext, published.append
    )
    assert published == [text] and len(text.citations) == 1
    assert text.citations[0]["excerpt"] == evidence[0]["excerpt"]
    return text


def test_verified_draft_survives_review_timeout_only():
    draft = "405 nm. [star] «Vega was measured at 405 nm.»"
    assert "审核超时" in answer(iter([draft, ProviderFailure("PROVIDER_TIMEOUT")]))
    for code in (
        "STATE_REVISION_CONFLICT",
        "STATE_OPERATION_NOT_ALLOWED",
        "CONFIG_SECRET_UNAVAILABLE",
    ):
        with pytest.raises(ProviderFailure, match=code):
            answer(iter([draft, ProviderFailure(code)]))
    with pytest.raises(ProviderFailure, match="TIMEOUT"):
        answer(
            iter(
                [
                    "uncited",
                    ProviderFailure("PROVIDER_TIMEOUT"),
                    ProviderFailure("PROVIDER_TIMEOUT"),
                ]
            )
        )


def test_bad_label_repaired_and_unresolvable_never_sent():
    invalid = '{"answers":[{"answer":"wrong","passage":"P90"}]}'
    valid = '{"answers":[{"answer":"405 nm.","passage":"P1"}]}'
    assert "405 nm." in answer(iter(["uncited", invalid, valid, '{"issues":[]}']))
    with pytest.raises(ProviderFailure):
        answer(iter(["uncited", invalid, invalid]))


@pytest.mark.parametrize(
    "error,expected", [("PROVIDER_TIMEOUT", 2), ("STATE_REVISION_CONFLICT", 1)]
)
def test_one_graph_chunk_retry_reauthorizes(error, expected):
    calls = []

    class Transport:
        streaming_chat = True

        def request(self, *args, stage):
            with args[-1]():
                calls.append(stage)
            if len(calls) == 1:
                raise ProviderFailure(error)
            return response("openai_chat", '{"entities":[],"claims":[]}')

    def run():
        return GraphExtractionProvider(Transport()).extract(
            config("openai_chat"), "custom-model", "secret", "text", {}, nullcontext
        )

    if expected == 2:
        assert run() == ([], [])
    else:
        with pytest.raises(ProviderFailure, match=error):
            run()
    assert calls == ["graph_extraction"] * expected


def test_only_referenced_source_classifications_fence_a_view(monkeypatch):
    monkeypatch.setattr(scope, "graph_source_ids", lambda *a: set())
    monkeypatch.setattr(scope, "policy_view", lambda *a: {})
    monkeypatch.setattr(scope, "dependency_allowed", lambda *a: True)
    project, actor, v, g, chunk = [uuid4() for i in range(5)]
    state = {"sources": {"published": {"classification": {"revision": 1}}}}

    def read():
        rows = iter(
            [[{"id": chunk, "dependencies": {"source_ids": ["published"]}}], [], [], [], []]
        )
        conn = SimpleNamespace(execute=lambda *_: SimpleNamespace(mappings=lambda: next(rows)))
        return scope.read_scope(conn, {"id": project}, actor, state, v, g).digest

    original = read()
    state["sources"]["unpublished"] = {"classification": {"revision": 2}}
    assert read() == original
    state["sources"]["published"]["classification"]["revision"] = 3
    assert read() != original


def test_silent_after_first_token_shortens_watchdog():
    from threading import Event
    from time import sleep

    s = LocalStream(120, {})
    s.sent()
    expired = Event()
    s.watch(expired.set)
    sleep(0.02)
    s.advance("generation", 0.05)
    assert expired.wait(0.7)
    s.close()
    with pytest.raises(ValueError):
        LocalStream(120, {}).read(Frames(b'data: {"choices":[{"index":0,"delta":null}]}\n'))


def test_timeout_after_disputed_group_does_not_erase_finding():
    outputs = iter(
        [
            "Vega bright. [a] «Vega is bright.»\nDeneb dim. [a] «Deneb appears faint.»",
            '{"issues":[]}',
            '{"issues":["first claim wrong"]}',
            ProviderFailure("PROVIDER_TIMEOUT"),
        ]
    )

    class Stub(ResearchProvider):
        def _complete(self, *a):
            if a[-1] == "citation_correction":
                assert a[4]["request"]["issues"] == ["first claim wrong"]
                raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
            x = next(outputs)
            if isinstance(x, Exception):
                raise x
            return x

    sources = [
        dict(
            evidence={"id": "a", "locator": {"start_offset": 0}},
            excerpt="Vega is bright. Deneb appears faint.",
        )
    ]
    with pytest.raises(ProviderFailure, match="STATE_OPERATION_NOT_ALLOWED"):
        Stub(SimpleNamespace(streaming_chat=True)).generate(
            {},
            "model",
            "",
            (),
            "Compare?",
            sources,
            nullcontext,
            lambda x: pytest.fail("should not publish"),
        )


def test_invalid_sibling_does_not_remove_valid_citation_or_warning():
    mixed = '{"answers":[{"answer":"bad","passage":"P99"},{"answer":"405 nm.","passage":"P1"}]}'
    text = answer(iter(["uncited", mixed, mixed, ProviderFailure("PROVIDER_TIMEOUT")]))
    assert "bad" not in text and "已省略" in text and "审核超时" in text


@pytest.mark.parametrize(
    "verdict",
    ['{"keep":[2]}', '{"keep":[1,1]}', '{"keep":[true]}', '{"keep":[1],"text":"false"}', "{}"],
)
def test_subset_does_not_invent_claims_or_indices(verdict):
    from rpb.adapters.research_provider import reviewed_subset

    evidence = [dict(evidence=dict(id="a"), excerpt="A statement with enough letters.")]
    assert not reviewed_subset(
        lambda *a: verdict,
        "why",
        "Claim. [a] «A statement with enough letters.»",
        evidence,
        ["unsupported"],
    )


def test_repeated_disagreement_retains_only_independently_verified_rows():
    rows = (
        '{"answers":[{"answer":"405 nm.","passage":"P1"},{"answer":"Off topic.","passage":"P1"}]}'
    )
    reject = '{"issues":["unrelated second statement"]}'
    text = answer(iter(["missing", rows, reject, rows, reject, '{"keep":[1]}']))
    assert "逐条复核" in text and "405 nm" in text and "Off topic" not in text


def test_malformed_review_reassesses_verified_claims():
    draft = "405 nm. [star] «Vega was measured at 405 nm.»"
    text = answer(iter([draft, "bad", "bad", '{"keep":[1]}']))
    assert "逐条复核" in text and "405 nm" in text


def test_subset_timeout_shows_only_evidence():
    rows = '{"answers":[{"answer":"Wrong conclusion.","passage":"P1"}]}'
    reject = '{"issues":["incorrect"]}'
    text = answer(
        iter(["missing", rows, reject, rows, reject, ProviderFailure("PROVIDER_TIMEOUT")])
    )
    assert "Wrong" not in text and "Vega was measured" in text and "只列出" in text


@pytest.mark.parametrize("mode", ["ok", "silent", "truncated", "revoked"])
def test_real_http_progress_guard_and_permit(mode):
    from contextlib import contextmanager
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from threading import Event, Thread

    from rpb.adapters.llm_provider import HTTPProvider

    received = []
    release = Event()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(frame("private"))
            if mode == "ok":
                self.wfile.write(frame("body", "stop") + DONE)
            if mode == "silent":
                release.wait(3)

        def log_message(self, *args):
            pass

    @contextmanager
    def permit():
        if mode == "revoked":
            raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
        yield

    with HTTPServer(("127.0.0.1", 0), Handler) as http:
        worker = Thread(target=http.handle_request, daemon=True)
        worker.start()
        profile = LocalStream(5, {})
        profile.idle = 0.12

        def send():
            return HTTPProvider(frozenset({http.server_address})).request(
                f"http://127.0.0.1:{http.server_port}/v1",
                "/chat/completions",
                "",
                "openai_chat",
                "",
                {"stream": True},
                5,
                permit,
                progress=profile,
            )

        try:
            if mode == "ok":
                assert send()["choices"][0]["message"]["content"] == "privatebody"
            else:
                code = {
                    "silent": "PROVIDER_TIMEOUT",
                    "truncated": "PROVIDER_RESPONSE_INVALID",
                    "revoked": "STATE_OPERATION_NOT_ALLOWED",
                }[mode]
                with pytest.raises(ProviderFailure, match=code):
                    send()
            assert received == ([] if mode == "revoked" else [{"stream": True}])
        finally:
            release.set()
            worker.join(3)
            assert not worker.is_alive()


def test_truncated_revision_rechecks_last_complete_bound_claim():
    rows = '{"answers":[{"answer":"405 nm.","passage":"P1"}]}'
    text = answer(
        iter(
            [
                "missing",
                rows,
                '{"issues":["scope"]}',
                ProviderFailure("PROVIDER_RESPONSE_INVALID"),
                '{"keep":[1]}',
            ]
        )
    )
    assert "逐条复核" in text and "405 nm" in text


@pytest.mark.parametrize(
    "broken", ['{"answers":[', '{"answers":[{"answer":"x","passage":"P999"}]}']
)
def test_invalid_final_json_preserves_previous_disputed_bound_rows(broken):
    rows = '{"answers":[{"answer":"405 nm.","passage":"P1"}]}'
    text = answer(
        iter(["missing", rows, '{"issues":["needs verification"]}', broken, '{"keep":[1]}'])
    )
    assert "逐条复核" in text and "405 nm" in text


@pytest.mark.parametrize("again", ["stop", "length", "denied"])
def test_local_graph_length_retries_once_with_complete_evidence(again):
    prompts = []

    class Transport:
        streaming_chat = True

        def request(self, *args, stage):
            with args[-1]():
                prompts.append(args[5]["messages"][0]["content"])
                if len(prompts) == 2 and again == "denied":
                    raise ProviderFailure("STATE_REVISION_CONFLICT")
            result = response("openai_chat", '{"entities":[],"claims":[]}')
            result["choices"][0]["finish_reason"] = "length" if len(prompts) == 1 else again
            return result

    def run():
        return GraphExtractionProvider(Transport()).extract(
            config("openai_chat"),
            "custom-model",
            "secret",
            "optical interferometry",
            {},
            nullcontext,
        )

    if again == "stop":
        assert run() == ([], [])
    else:
        with pytest.raises(
            ProviderFailure,
            match="STATE_REVISION_CONFLICT" if again == "denied" else "PROVIDER_RESPONSE_INVALID",
        ):
            run()
    assert (
        len(prompts) == 2
        and prompts[0] in prompts[1]
        and "complete" in prompts[1][len(prompts[0]) :]
    )
