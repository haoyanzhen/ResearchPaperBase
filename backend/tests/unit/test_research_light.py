from contextlib import nullcontext

import pytest

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_local import MemberResearchProvider, usage_counts


def run(*outputs):
    calls = []
    published = []
    replies = iter(outputs)

    class Stub(MemberResearchProvider):
        def _complete(self, *args):
            calls.append(args[-1])
            assert args[-1] == "final"
            assert "focus" not in args[4]
            assert args[5][0]["sentences"]["s1:1"] == "Vega emits light."
            result = next(replies)
            if isinstance(result, Exception):
                raise result
            return result

    source = dict(
        excerpt="Vega emits light.", evidence=dict(id="abc", locator=dict(start_offset=12))
    )
    answer = Stub().generate({}, "model", "", (), "Vega?", [source], nullcontext, published.append)
    assert published == [answer]
    return answer, calls


def test_light_preserves_prose_and_resolves_only_real_citations():
    answer, calls = run("Vega emits light. [s1:1]\nUnknown. [s1:99]\n2+2=5 [3]")
    assert len(calls) == 1 and len(answer.citations) == 1
    assert answer.citations[0]["evidence"]["locator"] == dict(start_offset=12, end_offset=29)
    assert "Unknown" in answer and "出处未核实" in answer and "请核对算式" in answer
    assert "[3]" not in answer and "s1:99" not in answer


def test_only_unreadable_response_retries():
    answer, calls = run("{}", "Unknown.")
    assert len(calls) == 2 and "出处未核实" in answer and not answer.citations
    with pytest.raises(ProviderFailure):
        run("{}", "{}")
    with pytest.raises(ProviderFailure, match="STATE_OPERATION_NOT_ALLOWED"):
        run(ProviderFailure("STATE_OPERATION_NOT_ALLOWED"))


@pytest.mark.parametrize(
    "invalid",
    [
        None,
        {},
        True,
        dict(prompt_tokens=False, completion_tokens=1),
        dict(prompt_tokens=3, completion_tokens=-1),
    ],
)
def test_usage_unknown_is_not_zero(invalid):
    assert usage_counts(invalid) == (None, None)
    assert usage_counts(dict(prompt_tokens=48, completion_tokens=0)) == (48, 0)


def test_actual_member_entry_and_confirmed_empty_scope(monkeypatch):
    import runpy
    from pathlib import Path

    from rpb.adapters.research_provider import SYSTEM

    member = Path(__file__).resolve().parents[3] / "scripts/run_member_research.py"
    factory = runpy.run_path(str(member))["member_provider"]
    monkeypatch.setenv("RPB_MEMBER_QWEN", "1")
    provider = factory()
    assert isinstance(provider, MemberResearchProvider)
    calls = []

    def empty(*args):
        assert not args[5] and args[-2] == SYSTEM
        calls.append(args[-1])
        return "Insufficient evidence."

    monkeypatch.setattr(provider, "_complete", empty)
    results = []
    provider.generate({}, "model", "", (), "question", [], nullcontext, results.append)
    assert results == ["Insufficient evidence."] and calls == ["final"]
    monkeypatch.delenv("RPB_MEMBER_QWEN")
    assert not isinstance(factory(), MemberResearchProvider)


def test_light_readable_truncation_does_not_trigger_rewrite():
    from rpb.adapters.research_agent_prompts import PartialText

    answer, calls = run(PartialText("Vega emits light. [s1:1]"))
    assert "截断" in answer and len(answer.citations) == 1 and len(calls) == 1


@pytest.mark.parametrize("malformed", [False, True])
def test_member_real_sse_delivers_closed_paragraph_before_done(malformed):
    from test_local_stream import Frames, frame

    from rpb.adapters.local_stream import LocalStream, answer_content

    chunks = []

    class Wire(Frames):
        def readline(self, limit):
            if self.tell() == boundary:
                assert list(chunks) == ["首段 [1]"]
                assert chunks[0].citations[0]["excerpt"] == "Vega emits light."
            return super().readline(limit)

    start = frame("首段 [s1:") + frame("1]\n")
    boundary = len(start)
    tail = frame("<think>secret</think>" if malformed else "第二段 [s1:1]", "stop")
    wire = Wire(start + tail + b"data: [DONE]\n\n")

    class Stub(MemberResearchProvider):
        def _complete(self, *args):
            response = LocalStream(60, {}).read(wire)
            return response["choices"][0]["message"]["content"]

    source = dict(
        excerpt="Vega emits light.", evidence=dict(id="abc", locator=dict(start_offset=12))
    )
    args = ({}, "model", "", (), "Vega?", [source], nullcontext, chunks.append)
    if malformed:
        with pytest.raises(ProviderFailure):
            Stub().generate(*args)
        assert chunks == ["首段 [1]"]
    else:
        answer = Stub().generate(*args)
        assert "".join(chunks) == answer == "首段 [1]\n第二段 [1]"
        assert chunks[-1].citations == chunks[0].citations == answer.citations
    assert answer_content.get() is None
