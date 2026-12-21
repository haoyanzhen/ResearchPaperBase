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
PLAN = {
    "questions": [Q],
    "links": [L],
    "action": {"kind": "search", "query": "low temperature"},
}
OPERANDS = [
    dict(
        group=f"Group {group}",
        metric="KX9 efficiency",
        span=f"s{i}",
        quote=p["excerpt"],
    )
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


def produce(agent, output, documents=None):
    return agent.generate(
        {},
        "model",
        "",
        (),
        "Compare efficiency",
        [A, B] if documents is None else documents,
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
    for raw in (
        '{"action":null,' + json.dumps(PLAN)[1:],
        " " * 16384 + json.dumps(PLAN),
    ):
        with pytest.raises(ValueError):
            m.decide(raw, visible)
    assert m.decide(json.dumps(PLAN), visible) == "low temperature"
    with pytest.raises(ValueError):
        m.decide(json.dumps(dict(PLAN, questions=[dict(Q, need="unrelated")])), visible)
    assert (
        m.decide(
            json.dumps(dict(PLAN, action=dict(kind="search", query="LOW   Ｔemperature"))),
            visible,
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
    bad = dict(
        DIRECT,
        text="All samples succeeded.",
        sources=[dict(span="s2", quote=A["excerpt"])],
    )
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
            calls + [dict(kind="generation", planning=False)] * 20,
            "generation",
            1,
            1,
            False,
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


@pytest.mark.parametrize("text", ["两组效率测量不一致。", "The measurements agree."])
@pytest.mark.parametrize("short", [False, True])
def test_percentage_difference_cannot_decide_agreement_even_if_model_passes(text, short):
    unsupported = dict(
        DIRECT,
        text=text,
        sources=[
            dict(span=o["span"], quote=o["quote"].rstrip(".") if short else o["quote"])
            for o in OPERANDS
        ],
    )
    invalid = dict(claims=[unsupported, CALC])
    agent = setup_agent(invalid, OK, OK, OK, dict(claims=[CALC]), OK, OK)
    output = []
    answer = produce(agent, output)
    assert text not in answer
    assert "11 个百分点" in answer and "无法判断统计相容性" in answer
    assert output == [answer]
    agent = setup_agent(*([invalid, OK, OK, OK] * 2))
    output = []
    with pytest.raises(ProviderFailure):
        produce(agent, output)
    assert not output


def test_distinct_statistical_evidence_in_same_passage_is_not_an_operand():
    from rpb.adapters.research_agent import unsupported_agreement

    claim = {"kind": "direct", "text": "The measurements agree."}
    operands = {(o["span"], o["quote"]) for o in OPERANDS}
    assert unsupported_agreement(claim, [{"span": "s1", "excerpt": "72 percent"}], operands)
    assert not unsupported_agreement(
        claim, [{"span": "s1", "excerpt": "The authors tested agreement."}], operands
    )


def test_indexed_noncontiguous_evidence_audited_and_published_separately():
    text = "The device was active. Weather varied. No control was recorded."
    claim = dict(
        DIRECT,
        text="Device active without a control.",
        sources=[dict(span="s1", sentence=1), dict(span="s1", sentence=3)],
    )
    agent = setup_agent(dict(claims=[claim]), OK, OK)
    out = []
    produce(agent, out, [paper("a", text)])
    calls = agent.provider.calls
    assert len(calls) == 3
    assert calls[0][5][0]["sentences"]["2"] == "Weather varied."
    assert [q["excerpt"] for q in calls[1][5]] == [
        "The device was active.",
        "No control was recorded.",
    ]
    assert "Weather varied." in calls[2][5][0]["excerpt"]
    assert len(out) == 1 and "Weather varied." not in out[0]
    assert [c["excerpt"] for c in out[0].citations] == [
        "The device was active.",
        "No control was recorded.",
    ]


def test_revision_must_change_failed_draft_even_when_reviewer_flips():
    agent = setup_agent(
        dict(claims=[DIRECT]),
        OK,
        dict(issues=["missing comparison"]),
        dict(claims=[DIRECT]),
        OK,
        OK,
    )
    out = []
    with pytest.raises(ProviderFailure):
        produce(agent, out)
    assert not out


@pytest.mark.parametrize(
    "source",
    [
        {"span": "s1", "sentence": True},
        {"span": "s1", "sentence": 0},
        {"span": "s1", "sentence": 3},
        {"span": "s1", "sentence": "1"},
        {"span": "s2", "sentence": 1},
        {"span": "s1", "sentence": 1, "quote": "forged"},
    ],
)
def test_reject_invalid_sentence_before_review(source):
    agent = setup_agent(dict(claims=[dict(DIRECT, sources=[source])]))
    out = []
    with pytest.raises(ValueError):
        produce(agent, out, [paper("a", "One fact. Another fact.")])
    assert len(agent.provider.calls) == 1 and not out


@pytest.mark.parametrize(
    "item",
    [
        dict(paper("a", "First cell. Second cell."), citation_structure="table"),
        paper("a", "Duplicate. Duplicate."),
        paper("a", "Large. " + "X" * 6000),
    ],
)
def test_preserve_unindexed_context(item):
    agent = setup_agent(dict(claims=[GAP]), OK)
    produce(agent, [], [item])
    assert agent.provider.calls[0][5][0]["excerpt"] == item["excerpt"]


def test_indexed_revision_retains_supported_sources_and_corrects_rejected_one():
    accepted = dict(DIRECT, sources=[dict(span="s1", sentence=1)])
    disputed = dict(DIRECT, text="All samples passed.", sources=[dict(span="s1", sentence=2)])
    corrected = dict(disputed, text="Only one sample was tested.")
    agent = setup_agent(
        dict(claims=[accepted, disputed]),
        OK,
        dict(issues=["overgeneralization"]),
        OK,
        dict(claims=[accepted, corrected]),
        OK,
        OK,
        OK,
    )
    out = []
    produce(agent, out, [paper("a", A["excerpt"] + " Only one sample was tested.")])
    task = agent.provider.calls[4][4]
    assert task["preserve_exactly"] == [DIRECT]
    assert "All samples passed" in task["issues"][0]
    assert len(out) == 1 and "All samples" not in out[0] and "Only one" in out[0]
    assert len(out[0].citations) == 2


def test_review_patch_adds_omission_without_retyping_supported_text():
    missing = dict(
        DIRECT,
        text="Group B reports 61%.",
        sources=[dict(span="s2", quote=B["excerpt"])],
    )
    agent = setup_agent(
        dict(claims=[DIRECT]),
        OK,
        dict(issues=["missing B"]),
        dict(additions=[missing]),
        OK,
        OK,
        OK,
    )
    out = []
    produce(agent, out)
    assert len(out) == 1 and "Group A" in out[0] and "Group B" in out[0]
    assert [c["excerpt"] for c in out[0].citations] == [A["excerpt"], B["excerpt"]]
    assert [call[-1] for call in agent.provider.calls].count("agent_revision") == 1
    assert [call[4]["scope"] for call in agent.provider.calls[-3:]] == [
        "claim",
        "claim",
        "answer",
    ]


@pytest.mark.parametrize("changes", [[], [DIRECT], [DIRECT] * 8])
def test_review_patch_cannot_be_empty_duplicate_or_over_limit(changes):
    agent = setup_agent(
        dict(claims=[DIRECT]), OK, dict(issues=["missing B"]), dict(additions=changes)
    )
    out = []
    with pytest.raises(ValueError):
        produce(agent, out)
    assert not out


@pytest.mark.parametrize("key", ["additions", "claims"])
def test_cannot_reintroduce_disputed_claim_by_adding_a_good_claim(key):
    bad = dict(DIRECT, text="Group A reports 99%.")
    agent = setup_agent(
        dict(claims=[bad]),
        dict(issues=["wrong value"]),
        OK,
        {key: [bad, DIRECT]},
        OK,
        OK,
        OK,
    )
    out = []
    with pytest.raises(ProviderFailure):
        produce(agent, out)
    assert not out


def test_indexed_operands_bind_original_ranges():
    indexed = [
        dict(span=op["span"], sentence=1, group=op["group"], metric=op["metric"]) for op in OPERANDS
    ]
    agent = setup_agent(dict(claims=[dict(CALC, sources=indexed)]), OK, OK)
    out = []
    docs = [paper(k, item["excerpt"] + " Another fact.") for k, item in zip(("a", "b"), (A, B))]
    produce(agent, out, docs)
    assert "11 个百分点" in out[0]
    for item, op in zip(docs, agent.proofs[0]["operands"], strict=True):
        start, end = op["range"]
        assert item["excerpt"][start - 50 : end - 50] in ("72 percent", "61 percent")


def test_one_unanchored_claim_is_repaired_and_reaudited():
    missing = dict(DIRECT, text="Group B reports 61%.", sources=[])
    fixed = dict(missing, sources=[dict(span="s2", quote=B["excerpt"])])
    agent = setup_agent(dict(claims=[DIRECT, missing]), OK, dict(additions=[fixed]), OK, OK, OK)
    out = []
    produce(agent, out)
    assert len(out) == 1 and [r["excerpt"] for r in out[0].citations] == [
        A["excerpt"],
        B["excerpt"],
    ]
    assert agent.provider.calls[2][4]["preserve_exactly"] == [DIRECT]
    assert [c[-1] for c in agent.provider.calls].count("agent_revision") == 1


def test_persistent_missing_source_never_publishes():
    bad = dict(DIRECT, sources=[])
    agent = setup_agent(dict(claims=[bad]), dict(additions=[bad]))
    out = []
    with pytest.raises(ValueError):
        produce(agent, out)
    assert not out and len(agent.provider.calls) == 2


def test_planning_assumptions_do_not_become_evidence_for_answer_or_audit():
    agent = setup_agent(dict(claims=[DIRECT]), OK, OK)
    agent.memory.decide(json.dumps(PLAN), agent.memory.observe([A, B]))
    out = []
    assert agent.memory.questions[0]["gap"] == Q["gap"]
    produce(agent, out)
    assert agent.memory.questions[0]["gap"] == ""
    assert L in agent.memory.links
    for idx in [0, -1]:
        context = agent.provider.calls[idx][4]
        assert context["questions"] == [{"id": "q1", "need": Q["need"]}]
        assert context["links"] == [{"span": "s1", "qid": "q1", "role": "qualifies"}]
        assert L["claim"] not in json.dumps(context)
        assert Q["gap"] not in json.dumps(context)


def test_repeated_plain_reference_normalized_before_review():
    agent = setup_agent(dict(claims=[dict(DIRECT, sources=DIRECT["sources"] * 2)]), OK, OK)
    out = []
    produce(agent, out)
    assert len(out[0].citations) == len(agent.provider.calls[1][5]) == 1
    assert len(agent.provider.calls[1][4]["claim"]["sources"]) == 1


def test_repeated_angle_operands_cannot_become_a_percentage_difference():
    text = "The reading fell from 9 to 6 degrees."
    sources = [dict(s, span="s1", quote=text) for s in OPERANDS]
    agent = setup_agent(dict(claims=[dict(CALC, sources=sources)]))
    out = []
    with pytest.raises(ValueError):
        produce(agent, out, [paper("x", text)])
    assert not out and "abs_diff_pp" not in agent.provider.calls[0][-2]


COUNTS = "We detected 6 of 10 signals in the east and 18 of 20 in the west."
GROUPS = [dict(source="east", question="东部"), dict(source="west", question="西部")]
MIX = dict(
    qid="q1",
    kind="weighted_miss",
    groups=GROUPS,
    sources=[dict(span="s1", quote=COUNTS)],
)
MIX_Q = "假设东部占60%，西部占40%，漏检率与直接合并相差多少个百分点？"


def test_reweighted_miss_uses_counts_not_mean_and_audits_both_levels():
    agent = setup_agent(dict(claims=[MIX]), OK, OK)
    agent.memory.question = MIX_Q
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        MIX_Q,
        [paper("x", COUNTS)],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    assert all(x in out[0] for x in ["28%", "20%", "8 个百分点", "40%", "10%"])
    assert len(out[0].citations) == 1
    (proof,) = agent.proofs
    assert proof["scope"] == "hypothetical_mix" and proof["value"] == "8"
    assert [COUNTS[a - 50 : b - 50] for a, b in (op["range"] for op in proof["operands"])] == [
        "6 of 10",
        "18 of 20",
    ]
    assert [c[4]["scope"] for c in agent.provider.calls[1:]] == ["claim", "answer"]


@pytest.mark.parametrize(
    ("question", "quote"),
    [
        (MIX_Q.replace("60%", "61%"), COUNTS),
        (MIX_Q, COUNTS.replace("6 of", "16 of")),
        (MIX_Q, COUNTS.replace("20 in", "0 in")),
        (MIX_Q, COUNTS.replace("6 of", "about 6 of")),
        (MIX_Q, COUNTS.replace("6 of", "2.6 of")),
        (MIX_Q, COUNTS + " Another 6 of 10."),
        ("报告检出率", COUNTS),
        (MIX_Q.replace("60%", "1,060%"), COUNTS),
        (MIX_Q, COUNTS.replace("east and", "east. Another experiment counted")),
        (MIX_Q, COUNTS.replace("and 18", "and rejected 18")),
        (
            MIX_Q,
            COUNTS.replace("east", "temp").replace("west", "east").replace("temp", "west"),
        ),
    ],
)
def test_bad_mixture_never_published(question, quote):
    claim = dict(MIX, sources=[dict(span="s1", quote=quote)])
    agent = setup_agent(dict(claims=[claim]), OK, OK)
    agent.memory.question = question
    out = []
    with pytest.raises(ValueError):
        produce(agent, out, [paper("x", quote)])
    assert not out and not agent.proofs


def test_full_review_can_replace_only_named_inference():
    old = dict(DIRECT, kind="interpretation", text="The method caused the gain.")
    fixed = dict(old, text="The reported value alone cannot establish causality.")
    agent = setup_agent(
        dict(claims=[DIRECT, old]),
        OK,
        OK,
        dict(issues=["c2: causal inference"]),
        dict(additions=[fixed]),
        OK,
        OK,
        OK,
    )
    out = []
    produce(agent, out)
    assert len(out) == 1 and DIRECT["text"] in out[0] and old["text"] not in out[0]
    assert fixed["text"] in out[0]
    request = agent.provider.calls[4][4]
    assert request["preserve_exactly"] == [DIRECT] and request["remaining_claims"] == 7
    assert [c[4]["scope"] for c in agent.provider.calls[-3:]] == [
        "claim",
        "claim",
        "answer",
    ]


@pytest.mark.parametrize("prefix", ["c1:", "c99:", "q1:"])
def test_full_review_cannot_delete_direct_or_untargeted_evidence(prefix):
    old = dict(DIRECT, kind="interpretation", text="An implication.")
    agent = setup_agent(
        dict(claims=[DIRECT, old]),
        OK,
        OK,
        dict(issues=[prefix + " unclear"]),
        dict(claims=[GAP]),
    )
    out = []
    with pytest.raises(ValueError):
        produce(agent, out)
    assert agent.provider.calls[4][4]["preserve_exactly"] == [DIRECT, old]
    assert not out


def test_full_review_cannot_republish_disputed_inference_by_appending():
    old = dict(DIRECT, kind="interpretation", text="A caused B.")
    agent = setup_agent(
        dict(claims=[old]),
        OK,
        dict(issues=["c1: unsupported"]),
        dict(additions=[old, DIRECT]),
        OK,
        OK,
        OK,
    )
    out = []
    with pytest.raises(ProviderFailure):
        produce(agent, out)
    assert not out


@pytest.mark.parametrize("key", ["claims", "additions"])
def test_disputed_interpretation_cannot_be_relabelled_as_a_fact(key):
    old = dict(DIRECT, kind="interpretation", text="The treatment caused the change.")
    agent = setup_agent(
        dict(claims=[old]),
        OK,
        dict(issues=["c1: causality"]),
        {key: [dict(old, kind="direct")]},
        OK,
        OK,
    )
    out = []
    with pytest.raises(ProviderFailure):
        produce(agent, out)
    assert not out


def test_weight_binding_follows_groups_and_avoids_false_nonzero_delta():
    from rpb.modules.research.domain.agent import weighted_miss

    q = "西部40%，东部60%，漏检率？"
    text, value, pairs = weighted_miss(q, COUNTS, GROUPS)
    assert "28%" in text and value == "8"
    assert [q[a:b] for a, b in (op["question_range"] for _, op in pairs)] == [
        "60%",
        "40%",
    ]
    quote = "We detected 2 of 2 signals in the east and 16 of 18 in the west."
    assert weighted_miss("东部10%，西部90%，漏检率？", quote, GROUPS)[1] == "0"
    with pytest.raises(ValueError):
        weighted_miss(q, COUNTS, [GROUPS[0], dict(GROUPS[1], question="东部")])


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("能从视差求物理尺寸吗？", "1 arcsecond at 1 pc spans 1 AU"),
        ("What is the error budget?", "in quadrature"),
        ("这个显著性结论如何复核？", "joint null"),
        ("请给出有向图上的推导", "intermediate terms"),
    ],
)
def test_scientific_conventions_reach_writing_and_both_reviews(question, expected):
    agent = setup_agent(dict(claims=[dict(DIRECT, text="x + y = 0")]), OK, OK)
    agent.memory.question = question
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        question,
        [A],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    assert all(expected in c[-2] for c in agent.provider.calls)
    assert len(out) == 1 and expected not in out[0]


def test_mislabelled_point_estimate_is_not_published_and_can_be_recomputed():
    bad = dict(DIRECT, text="相差 99 个百分点", sources=MIX["sources"])
    agent = setup_agent(dict(claims=[bad]), dict(additions=[MIX]), OK, OK)
    agent.memory.question = MIX_Q
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        MIX_Q,
        [paper("x", COUNTS)],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    assert "99" not in out[0] and "8 个百分点" in out[0]
    assert [c[-1] for c in agent.provider.calls] == [
        "agent_synthesis",
        "agent_revision",
        "agent_review",
        "agent_review",
    ]


@pytest.mark.parametrize("corrected", [False, True])
def test_audited_weight_assignment_must_actually_change(corrected):
    old = dict(
        MIX,
        groups=[
            dict(source="east", question="西部"),
            dict(source="west", question="东部"),
        ],
    )
    # Choosing shorter labels from the same question clauses must not bypass rejection.
    alias = dict(
        MIX,
        groups=[dict(source="east", question="西"), dict(source="west", question="东")],
    )
    agent = setup_agent(
        dict(claims=[old]),
        dict(issues=["swapped weights"]),
        OK,
        dict(additions=[MIX if corrected else alias]),
        OK,
        OK,
    )
    agent.memory.question = MIX_Q
    out = []

    def deliver():
        agent.generate(
            {},
            "model",
            "",
            (),
            MIX_Q,
            [paper("x", COUNTS)],
            nullcontext,
            out.append,
            record_capacity=None,
        )

    if corrected:
        deliver()
        assert len(out) == 1 and "28%" in out[0] and agent.proofs[0]["value"] == "8"
    else:
        with pytest.raises(ProviderFailure):
            deliver()
        assert not out


def test_weighted_audit_receives_program_counts_but_not_the_evidence_id():
    agent = setup_agent(dict(claims=[MIX]), OK, OK)
    agent.memory.question = MIX_Q
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        MIX_Q,
        [paper("internal-id", COUNTS)],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    local, full = agent.provider.calls[1:]
    numbers = local[4]["checked_counts"]
    assert numbers == full[4]["checked_counts"]["c1"]
    assert numbers["pooled_misses"] == 6 and numbers["pooled_trials"] == 30
    assert numbers["absolute_gap_pp"] == "8"
    assert [row["misses"] for row in numbers["groups"]] == [4, 2]
    assert "internal-id" not in json.dumps(numbers)
    assert "6/30" in out[0]


@pytest.mark.parametrize("question", ["用一个有向图说明相位抵消", "请估算误差预算"])
def test_requested_worked_steps_receive_one_reviewed_supplement(question):
    supported = dict(DIRECT, text="Reported measurements.")
    extra = dict(DIRECT, kind="interpretation", text="A worked example.")
    agent = setup_agent(dict(claims=[supported]), OK, OK, dict(additions=[extra]), OK, OK, OK)
    agent.memory.question = question
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        question,
        [A],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    assert len(out) == 1 and supported["text"] in out[0] and extra["text"] in out[0]
    assert agent.provider.calls[3][4]["preserve_exactly"] == [supported]
    assert [c[-1] for c in agent.provider.calls].count("agent_revision") == 1


def test_cited_chain_is_reviewed_jointly_without_losing_either_source():
    papers = [
        paper("x", "Project X reprocessed Y observations."),
        paper("y", "Project Y reprocessed Z observations."),
    ]
    claim = dict(
        DIRECT,
        kind="interpretation",
        text="Project X indirectly reused Z.",
        sources=[dict(span=f"s{i}", quote=item["excerpt"]) for i, item in enumerate(papers, 1)],
    )
    agent = setup_agent(dict(claims=[claim]), OK, OK)
    out = []
    produce(agent, out, papers)
    assert [row["excerpt"] for row in out[0].citations] == [row["excerpt"] for row in papers]
    assert "JOINTLY" in agent.provider.calls[1][-2]
    assert len(agent.provider.calls[1][5]) == 2


@pytest.mark.parametrize(
    "query",
    [
        "Which team directed this project?",
        "Is the graph undirected?",
        "谁负责指导项目？",
        "Is the system object-oriented?",
    ],
)
def test_unrelated_word_does_not_force_oriented_example(query):
    agent = setup_agent(dict(claims=[DIRECT]), OK, OK)
    agent.memory.question = query
    out = []
    agent.generate({}, "model", "", (), query, [A], nullcontext, out.append, record_capacity=None)
    assert len(out) == 1 and len(agent.provider.calls) == 3
    assert all("signed sum" not in call[-2] for call in agent.provider.calls)


@pytest.mark.parametrize(
    ("question", "rule"),
    [
        ("How do I assess significance after multiple testing?", "exchangeability"),
        ("带方向的三角形环路如何消差？", "ALL vertices"),
    ],
)
def test_scientific_scope_checks_reach_revision_and_reaudit(question, rule):
    good = dict(DIRECT, kind="interpretation", text="Corrected A + B = C.")
    agent = setup_agent(
        dict(claims=[DIRECT]),
        dict(issues=["unjustified"]),
        OK,
        dict(additions=[good]),
        OK,
        OK,
    )
    agent.memory.question = question
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        question,
        [A],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    assert len(out) == 1 and good["text"] in out[0]
    assert all(rule in c[-2] for c in agent.provider.calls)


@pytest.mark.parametrize(
    ("query", "rule"),
    [
        ("给出带方向的环路例子", "保留每条边自身的残差项"),
        ("多重检验后显著性怎样评估？", "所选对象的名义 p 值"),
        ("多重比较如何校正？", "min(1, m*p)"),
        ("整体显著性如何判断？", "校正计算和判决均属 interpretation"),
    ],
)
def test_scientific_boundaries_remain_explicit_in_chinese_revision(query, rule):
    new = dict(DIRECT, kind="interpretation", text="x + y = 0")
    agent = setup_agent(
        dict(claims=[DIRECT]),
        dict(issues=["unsupported"]),
        OK,
        dict(additions=[new]),
        OK,
        OK,
    )
    agent.memory.question = query
    out = []
    agent.generate({}, "model", "", (), query, [A], nullcontext, out.append, record_capacity=None)
    assert len(out) == 1 and all(rule in call[-2] for call in agent.provider.calls)


@pytest.mark.parametrize("kind", ["claims", "additions"])
def test_redundant_pp_prose_does_not_override_a_retained_program_result(kind):
    unsupported = dict(DIRECT, text="Uncertain interpretation", kind="interpretation")
    corrected = dict(unsupported, text="Narrower conclusion.")
    duplicate = dict(DIRECT, text="相差 77 个百分点", sources=MIX["sources"])
    changes = [corrected, duplicate]
    if kind == "claims":
        changes.insert(0, MIX)
    agent = setup_agent(
        dict(claims=[MIX, unsupported]),
        OK,
        dict(issues=["unsupported"]),
        OK,
        {kind: changes},
        OK,
        OK,
        OK,
    )
    agent.memory.question = MIX_Q
    out = []
    docs = [paper("x", COUNTS), A]
    unsupported["sources"] = [dict(span="s2", quote=A["excerpt"])]
    corrected["sources"] = unsupported["sources"]
    agent.generate({}, "model", "", (), MIX_Q, docs, nullcontext, out.append, record_capacity=None)
    assert len(out) == 1 and "8 个百分点" in out[0] and "77" not in out[0]
    assert "77" not in agent.provider.calls[-1][4]["draft"]
    assert len(agent.proofs) == 1 and len(out[0].citations) == 2


@pytest.mark.parametrize(
    "query",
    [
        "论文中的有向图有几个顶点？",
        "作者说温度对性能有显著性影响，请同时解释论文提出的物理成因和置信区间。",
    ],
)
def test_other_questions_do_not_inherit_specialized_calculation_tasks(query):
    agent = setup_agent(dict(claims=[DIRECT]), OK, OK)
    agent.memory.question = query
    out = []
    agent.generate({}, "model", "", (), query, [A], nullcontext, out.append, record_capacity=None)
    assert len(out) == 1 and len(agent.provider.calls) == 3
    assert all(
        "signed sum" not in c[-2] and "family-wise" not in c[-2] for c in agent.provider.calls
    )


def test_unverified_mixture_percentages_not_locked_before_calculation():
    raw = dict(DIRECT, sources=MIX["sources"], text="The weighted miss estimate is 14%.")
    posterior = dict(raw, kind="interpretation", text="14% cannot be the posterior.")
    bad_gap = dict(raw, text="相差 77 个百分点")
    corrected = dict(raw, kind="interpretation", text="A conditional miss rate is not a posterior.")
    agent = setup_agent(
        dict(claims=[raw, bad_gap, posterior]),
        dict(additions=[MIX, corrected]),
        OK,
        OK,
        OK,
    )
    agent.memory.question = MIX_Q
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        MIX_Q,
        [paper("x", COUNTS)],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    assert len(out) == 1 and "14%" not in out[0] and "77" not in out[0]
    assert "28%" in out[0] and corrected["text"] in out[0]
    assert not agent.provider.calls[1][4]["preserve_exactly"]
    assert len(agent.provider.calls[1][4]["issues"]) == 3


def test_empty_calculation_input_rejected_before_audit():
    agent = setup_agent(dict(claims=[dict(MIX, sources=[])]))
    agent.memory.question = MIX_Q
    out = []
    with pytest.raises(ValueError):
        produce(agent, out, [paper("x", COUNTS)])
    assert not out


def test_scheduling_checks_scope_is_limited_to_detection_tasks():
    from rpb.adapters.research_agent_prompts import scientific_checks

    assert "合并值" in scientific_checks("排期应如何考虑不同条件的漏检风险？")
    assert "合并值" not in scientific_checks("申请书排期截止时间？")


def test_count_aids_check_complement_but_local_audit_cannot_borrow_other_evidence():
    question = "比较观测的漏检风险。"
    a = paper("a", "We recovered 11 of 20 trials.")
    b = paper("b", "We recovered 8 of 10 trials.")
    claim = dict(
        DIRECT,
        text="11 of 20 recovered.",
        sources=[dict(span="s1", quote=a["excerpt"])],
    )
    agent = setup_agent(dict(claims=[claim]), OK, OK)
    agent.memory.question = question
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        question,
        [a, b],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    initial, local, full = [c[4]["count_checks"] for c in agent.provider.calls]
    assert initial == full and len(full) == 2 and local == initial[:1]
    assert local[0]["complement_count"] == 9 and float(local[0]["complement_percent"]) == 45
    assert float(local[0]["percent"]) == 55 and local[0]["literal"] == "11 of 20"
    assert len(out[0].citations) == 1 and "8 of 10" not in out[0]


def test_detection_proposal_separates_evidence_limit_from_negative_finding():
    question = "该如何排期来检验不同条件的检测灵敏度？"
    agent = setup_agent(dict(claims=[DIRECT]), OK, OK)
    agent.memory.question = question
    out = []
    agent.generate(
        {},
        "model",
        "",
        (),
        question,
        [A],
        nullcontext,
        out.append,
        record_capacity=None,
    )
    for call in agent.provider.calls:
        assert "证据不能保证收益" in call[-2] and "已经证明方案无效" in call[-2]
        assert "拒绝把样本比例直接承诺为未来表现" in call[-2]
    assert len(out) == 1


def dialogue(*, reply="s1 reports a measurement only.", final=None, last=OK):
    old = dict(DIRECT, kind="interpretation", text="The result proves the mechanism.")
    new = dict(old, text="The result suggests the mechanism.")
    return setup_agent(
        dict(claims=[DIRECT, old]),
        OK,
        OK,
        dict(issues=["c2: cause unsupported"]),
        dict(additions=[new], reply=reply),
        OK,
        OK,
        final or dict(issues=["c2: still unsupported"]),
        last,
    )


def test_revision_reply_goes_to_reviewer_only_and_remainder_needs_fresh_audit():
    agent = dialogue()
    output = []
    produce(agent, output)
    review = agent.provider.calls[-2][4]
    assert review["discussion"]["reply"] == "s1 reports a measurement only."
    assert "c2: cause unsupported" in review["discussion"]["objections"]
    assert "mechanism" in agent.provider.calls[4][4]["contested"][0]["text"]
    assert len(output) == 1 and "72%" in output[0] and "未通过核验" in output[0]
    assert "s1 reports" not in output[0] and "mechanism" not in output[0]
    assert len(output[0].citations) == 1
    assert agent.provider.calls[-1][4]["scope"] == "answer"
    assert "discussion" not in agent.provider.calls[-1][4]
    assert "mechanism" not in agent.provider.calls[-1][4]["draft"]


@pytest.mark.parametrize("issue", ["c1: inaccurate", "c9: error", "missing control", "q1: missing"])
def test_unscoped_disputes_and_direct_evidence_are_never_auto_removed(issue):
    agent = dialogue(final=dict(issues=[issue]))
    output = []
    with pytest.raises(ProviderFailure):
        produce(agent, output)
    assert not output


def test_final_review_can_veto_narrowed_answer():
    agent = dialogue(last=dict(issues=["missing qualifier"]))
    output = []
    with pytest.raises(ProviderFailure):
        produce(agent, output)
    assert not output and len(agent.provider.calls) == 9


@pytest.mark.parametrize("reply", [[], "", "x" * 1201])
def test_bad_reply_does_not_override_review(reply):
    agent = dialogue(reply=reply)
    with pytest.raises(ValueError):
        produce(agent, [])


@pytest.mark.parametrize("accept", [True, False])
def test_defend_verified_fact_without_retyping(accept):
    agent = setup_agent(
        dict(claims=[DIRECT]),
        OK,
        dict(issues=["c1: should be 27%"]),
        dict(additions=[], reply="s1 explicitly says 72 percent."),
        OK,
        OK if accept else dict(issues=["c1: still disputed"]),
    )
    out = []
    if accept:
        produce(agent, out)
        assert len(out) == 1 and "72%" in out[0] and "27%" not in out[0]
    else:
        with pytest.raises(ProviderFailure):
            produce(agent, out)
        assert not out
    assert agent.provider.calls[-1][4]["discussion"]["reply"].startswith("s1")


def test_no_empty_rebuttal_for_omission():
    agent = setup_agent(
        dict(claims=[DIRECT]),
        OK,
        dict(issues=["q1: missing B"]),
        dict(additions=[], reply="accept it"),
    )
    with pytest.raises(ValueError):
        produce(agent, [])


@pytest.mark.parametrize("mode", ["duplicate", "relabel", "multiple", "unscoped"])
def test_no_narrowing_with_disputed_copy_or_mixed_targets(mode):
    old = dict(DIRECT, kind="interpretation", text="A caused the effect.")
    other = dict(old, kind="direct") if mode == "relabel" else old
    issue = "c2: unsupported"
    if mode in {"multiple", "unscoped"}:
        other = dict(DIRECT, text="Another error.")
        issue += ", and c3: fabricated" if mode == "multiple" else " and q1: missing"
    agent = setup_agent(
        dict(claims=[DIRECT]),
        OK,
        dict(issues=["q1: missing cause"]),
        dict(claims=[DIRECT, old, other]),
        OK,
        OK,
        OK,
        dict(issues=[issue]),
        OK,
    )
    out = []
    with pytest.raises(ProviderFailure):
        produce(agent, out)
    assert not out


def test_finish_overlong_planning_note_is_replaced_without_altering_the_question():
    m = Memory("Compare efficiency")
    obj = dict(PLAN, questions=[dict(Q, gap="tentative note" * 30)], action={"kind": "finish"})
    assert m.decide(json.dumps(obj), m.observe([A])) is None
    assert m.questions == [dict(Q, gap="unresolved")]
    assert m.links == [L]


@pytest.mark.parametrize("gap", ["a" * 1201, "a" * 300 + "\n", ["x"], " " * 280])
def test_invalid_finish_gap_is_not_silently_accepted(gap):
    m = Memory("Compare efficiency")
    obj = dict(PLAN, questions=[dict(Q, gap=gap)], action={"kind": "finish"})
    with pytest.raises(ValueError):
        m.decide(json.dumps(obj), m.observe([A]))
    assert m.questions == []


def test_percentage_point_error_can_be_revised_but_never_published_as_free_prose():
    source = paper("c", "The reported standard error is 0.5 percentage points.")
    wrong = dict(
        DIRECT,
        text="标准误差是 5 个百分点。",
        sources=[dict(span="s1", quote=source["excerpt"])],
    )
    fixed = dict(wrong, kind="interpretation", text="标准误差用无量纲比例表示为 0.005。")
    agent = setup_agent(dict(claims=[wrong]), dict(additions=[fixed]), OK, OK)
    out = []
    produce(agent, out, [source])
    assert "0.005" in out[0] and "百分点" not in out[0]
    assert agent.provider.calls[1][4]["preserve_exactly"] == []
    assert "uncertainty" in agent.provider.calls[1][4]["issues"][0]
    with pytest.raises(ValueError):
        produce(setup_agent(dict(claims=[wrong]), dict(additions=[wrong])), [], [source])


def test_single_local_veto_also_gets_independent_remainder_review():
    disputed = dict(DIRECT, kind="interpretation", text="Efficiency implies lower cost.")
    agent = setup_agent(
        dict(claims=[DIRECT]),
        OK,
        dict(issues=["q1: missing cost assessment"]),
        dict(additions=[disputed], reply="s1 supports the efficiency premise"),
        OK,
        dict(issues=["cost is unknown"]),
        OK,
        OK,
    )
    out = []
    produce(agent, out)
    assert "72%" in out[0] and "cost" not in out[0] and "未通过核验" in out[0]
    assert agent.provider.calls[-1][4]["narrowed"] == ["q1"]


def test_removing_local_dispute_must_not_override_other_full_errors():
    disputed = dict(DIRECT, kind="interpretation", text="Efficiency implies lower cost.")
    agent = setup_agent(
        dict(claims=[DIRECT]),
        OK,
        dict(issues=["q1: missing cost assessment"]),
        dict(additions=[disputed]),
        OK,
        dict(issues=["cost is unknown"]),
        dict(issues=["missing limitation"]),
    )
    with pytest.raises(ProviderFailure):
        produce(agent, [])


@pytest.mark.parametrize("value", ["0.5", "15", "-5"])
@pytest.mark.parametrize("short", [True, False])
def test_repair_cannot_clip_percentage_point_sign_or_digits(value, short):
    src = paper("f", f"The reported standard error is {value} percentage points.")
    original = dict(
        DIRECT,
        text="The standard error is 5 percentage points.",
        sources=[dict(span="s1", quote=src["excerpt"])],
    )
    clipped = "5 percentage points."
    claim = dict(
        original,
        text=clipped,
        sources=[dict(span="s1", quote=clipped if short else src["excerpt"])],
    )
    agent = setup_agent(dict(claims=[original]), dict(additions=[claim]), OK, OK)
    out = []
    with pytest.raises(ValueError):
        produce(agent, out, [src])
    assert not out


def test_full_original_uncertainty_sentence_is_allowed():
    text = "The standard error is 0.5 percentage points."
    claim = dict(DIRECT, text=text, sources=[dict(span="s1", quote=text)])
    agent = setup_agent(dict(claims=[claim]), OK, OK)
    out = []
    produce(agent, out, [paper("f", "Data. " + text)])
    assert text in out[0]


def test_missing_error_unit_can_request_precise_support_from_same_span():
    sentence = "The measurement is positive."
    error = "The reported standard error is 0.5 percentage points."
    bad = dict(
        DIRECT,
        text="不确定度是 0.5 个百分点。",
        sources=[dict(span="s1", quote=sentence)],
    )
    good = dict(bad, text=error, sources=[dict(span="s1", quote=error)])
    agent = setup_agent(dict(claims=[bad]), dict(additions=[good]), OK, OK)
    out = []
    produce(agent, out, [paper("e", sentence + " " + error)])
    assert out[0].citations[0]["excerpt"] == error
