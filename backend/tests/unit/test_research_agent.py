"""FR-028 E decisions and B+ synthesis at the model boundary, no external calls."""

import json
from contextlib import nullcontext

import pytest

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_agent import ResearchAgent
from rpb.adapters.research_dispatch import check_budget
from rpb.modules.research.domain.agent import Memory, difference


def paper(identity, text):
    return dict(evidence=dict(id=identity, locator=dict(start_offset=50)), excerpt=text)


A = paper("a", "Group A measured a KX9 efficiency of 72 percent.")
B = paper("b", "Group B measured a KX9 efficiency of 61 percent.")
C = paper("c", "Only the high-temperature sample was measured.")
Q = {"id": "q1", "need": "Compare efficiency", "gap": "conditions?"}
L = {"qid": "q1", "claim": "High temperature only", "span": "s1", "role": "qualifies"}
PLAN = {"questions": [Q], "links": [L], "action": {"kind": "search", "query": "low temperature"}}
OPERANDS = [
    dict(group=f"Group {group}", metric="KX9 efficiency", span=f"s{i}", quote=p["excerpt"])
    for i, (group, p) in enumerate([("A", A), ("B", B)], 1)
]
CALC = dict(kind="abs_diff_pp", qid="q1", sources=OPERANDS)
DIRECT = dict(
    qid="q1",
    kind="direct",
    text="Group A reports 72%.",
    sources=[dict(span="s1", quote=A["excerpt"])],
)
GAP = dict(qid="q1", kind="gap", text="All results 100% correct.", sources=[])
OK = dict(issues=[])


def setup_agent(*responses):
    class Model:
        calls = []

        def _complete(self, *args):
            self.calls.append(args)
            return json.dumps(responses[len(self.calls) - 1])

    return ResearchAgent(Model(), "E", {}, "model", "", (), "Compare efficiency")


def produce(agent, output):
    return agent.generate(
        {},
        "model",
        "",
        (),
        "Compare efficiency",
        [A, B],
        nullcontext,
        output.append,
        record_capacity=None,
    )


@pytest.mark.parametrize(
    "bad",
    [
        {"questions": []},
        {"questions": [Q] * 9},
        {"questions": [dict(Q, id="q2")]},
        {"questions": [dict(Q, need="x" * 257)]},
        {"questions": [dict(Q, gap=False)]},
        {"links": [L] * 13},
        {"links": [dict(L, qid="q2")]},
        {"links": [dict(L, role="trust")]},
        {"links": [dict(L, span="s9")]},
        {"project": "other"},
        {"action": {"kind": "search", "query": "\nxx"}},
        {"action": {"kind": "search", "query": "a" * 513}},
        {"action": {"kind": "finish", "query": "a"}},
        {"action": {"kind": "web"}},
        {"action": {"kind": "context"}},
        {"action": [{"kind": "finish"}]},
    ],
)
def test_invalid_plan_is_atomic(bad):
    m = Memory("q")
    with pytest.raises(ValueError):
        m.decide(json.dumps({**PLAN, **bad}), m.observe([A]))
    assert not (m.steps or m.questions or m.links or m.searched)


def test_no_duplicate_keys_or_large_json_and_no_rewrite_of_need():
    m = Memory("q")
    visible = m.observe([C])
    for raw in ('{"action":null,' + json.dumps(PLAN)[1:], " " * 16384 + json.dumps(PLAN)):
        with pytest.raises(ValueError):
            m.decide(raw, visible)
    assert m.decide(json.dumps(PLAN), visible) == "low temperature"
    with pytest.raises(ValueError):
        m.decide(json.dumps(dict(PLAN, questions=[dict(Q, need="unrelated")])), visible)
    assert (
        m.decide(
            json.dumps(dict(PLAN, action=dict(kind="search", query="LOW   Ｔemperature"))), visible
        )
        is None
    )
    assert m.steps == 2 and m.stop == "duplicate" and m.searched == ["low temperature"]


def test_last_batch_has_no_third_plan_and_new_span_is_linked():
    m = Memory("q")
    v = m.observe([A])
    m.decide(json.dumps(PLAN), v)
    m.decide(json.dumps(dict(PLAN, action={"kind": "search", "query": "third"})), v)
    assert m.stop == "limit"
    v = m.observe([B, A])
    assert v["s1"] == A and v["s2"] == B
    with pytest.raises(ValueError):
        m.decide(json.dumps(PLAN), v)
    m.conclude([CALC])
    assert any(link["span"] == "s2" for link in m.links) and m.questions[0]["gap"] == ""


@pytest.mark.parametrize(
    "value",
    [
        "improved by 72 percent",
        "was - 72%",
        "was 72 percent points",
        "was 72% and error 5 mg",
        "was 72±2%",
        "was at least 72%",
        "was 101%",
        "was 66-72%",
        "was ~72%",
        "was 72% or 73%",
        "was 72 mg",
        "was below 72%",
        "increased by 72%",
        "decreased by 72%",
        "rose by 72%",
        "nearly 72%",
        "was 72%%",
        "is predicted to be 72%",
        "was 72 percentage points",
    ],
)
def test_percent_only_for_unambiguous_reported_operands(value):
    with pytest.raises(ValueError):
        difference([dict(OPERANDS[0], quote=f"Group A KX9 efficiency {value}."), OPERANDS[1]])


def test_decimal_difference_is_program_computed_and_references_exact_digits():
    agent = setup_agent(dict(claims=[CALC]), OK, OK)
    output = []
    answer = produce(agent, output)
    assert output == [answer] and "11 个百分点" in answer and "[1] [2]" in answer
    assert "无法判断统计相容性" in answer
    assert [c["excerpt"] for c in answer.citations] == [A["excerpt"], B["excerpt"]]
    (proof,) = agent.proofs
    assert proof["operator"] == "abs_diff_pp" and proof["claim_id"] == "c1"
    for op, item in zip(proof["operands"], [A, B], strict=True):
        start, end = op["range"]
        assert item["excerpt"][start - 50 : end - 50] in ("72 percent", "61 percent")
    assert (
        difference([dict(OPERANDS[0], quote=A["excerpt"].replace("72", "60.9")), OPERANDS[1]])[0]
        == "0.1"
    )


@pytest.mark.parametrize(
    "claim",
    [
        dict(CALC, text="100 percentage points"),
        dict(CALC, sources=OPERANDS[:1]),
        dict(CALC, sources=[OPERANDS[0], dict(OPERANDS[1], group="Group A")]),
        dict(CALC, sources=[OPERANDS[0], dict(OPERANDS[1], metric="efficiency")]),
        dict(DIRECT, text="相差 13 个百分点"),
        dict(DIRECT, sources=[dict(span="s1", quote="fabricated")]),
        dict(DIRECT, qid="q7"),
        dict(DIRECT, text="invented [9]"),
        dict(GAP, sources=DIRECT["sources"]),
    ],
)
def test_no_forged_claim_or_citation(claim):
    agent = setup_agent(dict(claims=[claim]))
    output = []
    with pytest.raises(ValueError):
        produce(agent, output)
    assert not output


def test_omitted_constraint_blocks_conclusion_even_if_gap_is_present():
    agent = setup_agent()
    agent.memory.decide(json.dumps(PLAN), agent.memory.observe([C]))
    visible = agent.memory.observe([A, B])
    bad = dict(DIRECT, text="All samples succeeded.", sources=[dict(span="s2", quote=A["excerpt"])])
    with pytest.raises(ValueError):
        agent.render([bad, GAP], visible)
    text, groups, _ = agent.render([GAP], visible)
    assert not groups and "限定条件" in text and "100%" not in text


def test_revision_cannot_delete_supported_claim():
    agent = setup_agent(dict(claims=[DIRECT]), OK, dict(issues=["need more"]), dict(claims=[GAP]))
    output = []
    with pytest.raises(ValueError):
        produce(agent, output)
    assert not output


def test_failed_review_never_accepted_after_single_revision():
    agent = setup_agent(*([dict(claims=[DIRECT]), dict(issues=["bad"]), OK] * 2))
    output = []
    with pytest.raises(ProviderFailure):
        produce(agent, output)
    assert not output and len(agent.provider.calls) == 6


def test_planning_budget_cannot_spend_answer_reserve():
    calls = [dict(kind="generation", planning=True)] * 2
    with pytest.raises(ProviderFailure):
        check_budget(calls, "generation", 1, 1, True)
    check_budget(calls, "generation", 262144, 65536, False)
    with pytest.raises(ProviderFailure):
        check_budget(
            calls + [dict(kind="generation", planning=False)] * 20, "generation", 1, 1, False
        )
    for kind, limit in [("count", 512), ("metadata", 64), ("embedding", 3)]:
        with pytest.raises(ProviderFailure):
            check_budget([dict(kind=kind)] * limit, kind, 0, 0, False)


@pytest.mark.parametrize("kind,limit", [("count", 432), ("metadata", 24)])
def test_collection_cannot_spend_synthesis_count_reserve(kind, limit):
    calls = [dict(kind=kind)] * limit
    with pytest.raises(ProviderFailure):
        check_budget(calls, kind, 0, 0, True)
    check_budget(calls, kind, 0, 0, False)


def test_mixed_gap_uses_only_verbatim_question_and_not_arbitrary_model_text():
    agent = setup_agent()
    agent.memory.questions = [Q, dict(id="q2", need="efficiency", gap="unresolved")]
    draft, _, _ = agent.render([DIRECT, dict(GAP, qid="q2")], agent.memory.observe([A]))
    assert "efficiency" in draft and "100%" not in draft and "摘录不足" in draft


def test_vega_gap_binds_missing_part_without_publishing_a_model_assertion():
    agent = setup_agent()
    agent.memory.question = "织女星的均匀圆盘角直径和不确定度是多少？两次测量各在哪天？"
    gap = dict(GAP, text="两次测量各在哪天")
    draft, _, _ = agent.render([gap], {})
    assert draft == "关于“两次测量各在哪天”，本轮摘录不足以回答。"
    arbitrary = dict(GAP, text="项目中未记载观测日期")
    draft, _, _ = agent.render([arbitrary], {})
    assert draft == "本轮摘录不足以回答。"
