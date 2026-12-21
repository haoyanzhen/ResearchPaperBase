"""R14: advisory delivery never promotes untrusted citations or loses a useful draft."""

import json
from contextlib import nullcontext

import pytest
from test_research_agent import produce, setup_agent

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_delivery import PartialText, arithmetic

DRAFT = "首组为72%。[s1:1]\n另一组为61%。[s2:1]"
OK = {"issues": []}
DISPUTE = {"issues": [{"line": 2, "reason": "请检查组别", "evidence": "s2:1"}]}


def advisory(*responses):
    a = setup_agent()
    a.advisory = True
    calls = iter(responses)

    def call(*args):
        v = next(calls)
        if isinstance(v, Exception):
            raise v
        return v if isinstance(v, str) else json.dumps(v)

    a.call = call
    return a


def deliver(*responses):
    out = []
    answer = produce(advisory(*responses), out)
    assert out == [answer]
    return answer


def test_draft_survives_invalid_review_and_false_citations():
    result = deliver(DRAFT + "[s99:2][19]", "bad")
    assert "72%" in result and "61%" in result and "核实" in result
    assert len(result.citations) == 2 and "[19]" not in result and "s99" not in result
    assert result.citations[0]["evidence"]["locator"]["start_offset"] == 50


@pytest.mark.parametrize(
    "bad",
    [
        "bad",
        {"edits": []},
        {"edits": [{"line": 2, "text": "错[s99:1]"}]},
        {"edits": [{"line": 1, "text": "改[s1:1]"}]},
        {"edits": [{"line": 2, "text": "1+2=6 [s2:1]"}]},
    ],
)
def test_bad_revision_does_not_overwrite(bad):
    assert "61%" in deliver(DRAFT, DISPUTE, bad)


def test_local_repair_only():
    r = deliver(DRAFT, DISPUTE, {"edits": [{"line": 2, "text": "B 组为61%。[s2:1]"}]})
    assert "首组" in r and "B 组" in r and len(r.citations) == 2


def test_no_content_or_unknown_permission():
    with pytest.raises(ProviderFailure):
        deliver('{"issues":[]}', "[s1:1]")
    with pytest.raises(ProviderFailure):
        deliver(DRAFT, ProviderFailure("STATE_OPERATION_NOT_ALLOWED"))


def test_plan_degrades_plain_text_and_truncation():
    a = advisory("bad plan", PartialText("还可以阅读。"), OK)
    assert a.plan([], nullcontext, None) is None and a.memory.stop == "stop"
    out = []
    assert "截断" in produce(a, out) and "还可以阅读" in out[0] and not out[0].citations


def test_arithmetic():
    assert "0.0154" in str(arithmetic("0.0054 + 0.0080 + 0.0020 = 0.0194。"))
    assert not arithmetic("0.480 = 0.48，1+2=3，3×4+2=14")
    assert not arithmetic("x + 1 + 2 = 4")


def test_keep_scientific_brackets():
    result = deliver("区间 [0.12, 0.45] 与 [Fe/H]。 [s1:1]", OK)
    assert "0.12, 0.45" in result and "Fe/H" in result and "未核实" not in result


@pytest.mark.parametrize(
    "raw",
    [
        '[\n {"reasoning":"PRIVATE"}\n]',
        '说明\n```json\n{"reasoning":"PRIVATE"}\n```',
        '前言 {"analysis":"PRIVATE"}',
        '{"answer":"OK","reasoning":"PRIVATE"}',
    ],
)
def test_structured_leaks_are_not_answers(raw):
    assert "PRIVATE" not in deliver(raw, DRAFT, OK)


def test_no_decoded_secret_forwarded():
    a = advisory("demo-[12]secret。")
    a.inputs = ({}, "model", "demo-secret", ())
    out = []
    with pytest.raises(ProviderFailure):
        produce(a, out)
    assert not out


def test_no_refusal_replacement():
    r = deliver(DRAFT, DISPUTE, {"edits": [{"line": 2, "text": "无法回答这个问题。[s2:1]"}]})
    assert "61%" in r


def test_optional_capacity_shortfall_keeps_answer():
    result = deliver(DRAFT, ProviderFailure("CONFIG_CONNECTION_FAILED"))
    assert "61%" in result and "复核未完成" in result


@pytest.mark.parametrize("secret", ['demo-"secret', r"demo-\secret"])
def test_escaped_secret_not_resent(secret):
    a = advisory("demo-[12]" + secret[5:])
    a.inputs = ({}, "model", secret, ())
    with pytest.raises(ProviderFailure):
        produce(a, [])


@pytest.mark.parametrize("value", ["1", "2", "1:2", "s999:2", "s2:0", "s1:01", "s1:1;s2:1"])
def test_bad_marker_not_bound(value):
    r = deliver(f"未知来源 [{value}]", OK)
    assert not r.citations and "未核实" in r


def test_concise_supported_correction_survives_repeated_draft():
    original = "The estimate is 16%. " + "Check the estimate again. " * 15 + "[s2:1]"
    good = "Weighted miss = 0.3 × 10% + 0.7 × 70% = 52%. [s2:1]"
    out = deliver("Other. [s1:1]\n" + original, DISPUTE, {"edits": [{"line": 2, "text": good}]})
    assert "52%" in out and "16%" not in out and "Other." in out


def test_empty_acknowledgement_not_an_edit():
    assert "61%" in deliver(DRAFT, DISPUTE, {"edits": [{"line": 2, "text": "好的。[s2:1]"}]})


def test_chinese_question_has_explicit_language_requirement():
    a = setup_agent({"answer": "结果。[s1:1]"}, OK)
    a.advisory = True
    a.memory.question = "这组的结果如何？"
    produce(a, [])
    assert "用中文" in a.provider.calls[0][-2]


@pytest.mark.parametrize(
    "request_text", ["请用英语回答", "请以英文作答", "请英文回答", "Answer in English"]
)
def test_respect_language_request(request_text):
    a = setup_agent({"answer": "Result. [s1:1]"}, OK)
    a.advisory = True
    a.memory.question = request_text + "，这组结果如何？"
    produce(a, [])
    assert "用中文" not in a.provider.calls[0][-2]


@pytest.mark.parametrize("level", ["free", "guided", "strict"])
def test_constraint_clean_draft(level):
    agent = advisory(DRAFT, *([OK] if level == "strict" else []))
    agent.constraint = level
    result = produce(agent, [])
    assert len(result.citations) == 2
    assert "未完成" not in result


@pytest.mark.parametrize("level", ["free", "guided", "strict"])
def test_constraint_detected_risk(level):
    agent = advisory("1+2=6 [s99:1]", *([] if level == "free" else [OK, "bad"]))
    agent.constraint = level
    result = produce(agent, [])
    assert "出处未核实" in result and "请核对算式" in result and not result.citations
    assert ("未完成" in result) == (level != "free")


@pytest.mark.parametrize("risk", ["缺引用", "错引用[s9:1]", "1+2=6 [s1:1]"])
def test_guided_review_is_limited_to_flagged_paragraphs(risk):
    agent = advisory(risk + "\n另一组为61%。[s2:1]", DISPUTE, {"edits": []})
    agent.constraint = "guided"
    calls = []
    model = agent.call

    def record(*args):
        calls.append(args)
        return model(*args)

    agent.call = record
    answer = produce(agent, [])
    assert [c[1] for c in calls[:2]] == ["agent_synthesis", "agent_review"]
    for _, _, task, sources, *_ in calls[1:]:
        assert list(task["draft"]) == ["1"]
        if "1+2" in risk:
            assert [s["span"] for s in sources] == ["s1"]
        assert all(issue["line"] == 1 for issue in task.get("issues", []))
    assert "61%" in answer
    assert len(calls) == (3 if "1+2" in risk else 2)


def test_guided_does_not_apply_out_of_scope_objection():
    agent = advisory(
        "首组无引用。\n另一组为61%。[s2:1]",
        DISPUTE,
        {"edits": [{"line": 2, "text": "另一组为99%。[s2:1]"}]},
    )
    agent.constraint = "guided"
    answer = produce(agent, [])
    assert "61%" in answer and "99%" not in answer


def test_r18_revision_preserves_original_instructions():
    from rpb.adapters.research_agent_prompts import AMEND

    agent = advisory(DRAFT, DISPUTE, {"edits": [{"line": 2, "text": "B 组为61%。[s2:1]"}]})
    agent.constraint = "strict"
    original = agent.call
    stages = []

    def record(system, stage, body, *args):
        stages.append(stage)
        assert "focus" not in body and "Flag missing units" not in system
        if stage == "agent_revision":
            assert system.startswith(AMEND)
        return original(system, stage, body, *args)

    agent.call = record
    assert "B 组" in produce(agent, [])
    assert stages == ["agent_synthesis", "agent_review", "agent_revision"]
