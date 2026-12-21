"""Acceptance cases for per-claim scientific peer review."""

import pytest
from test_research_agent import DIRECT, OK, paper, produce, setup_agent

from rpb.adapters.llm_provider import ProviderFailure
from rpb.modules.research.domain.peer import adjudicate

ADVICE = dict(DIRECT, kind="proposal", text="建议用独立仪器复核，结果可能受标定影响。")


def issue(s):
    return dict(issues=[s])


@pytest.mark.parametrize("kind", ["proposal", "discussion", "assumption", "interpretation"])
def test_scoped_disagreement_is_visible_not_a_veto(kind):
    c = dict(ADVICE, kind=kind)
    a = setup_agent(dict(claims=[c]), issue("c1: L2 alternative"), issue("c1: L3 style"))
    out = []
    produce(a, out)
    assert "待验证" in out[0] and ADVICE["text"] in out[0] and "alternative" not in out[0]
    assert len(out[0].citations) == 1


def test_optional_style_is_not_a_revision():
    a = setup_agent(dict(claims=[DIRECT]), OK, issue("c1: L3 optional"))
    out = []
    produce(a, out)
    assert len(a.provider.calls) == 3 and "待验证" not in out[0]


@pytest.mark.parametrize(
    "msg",
    [
        "c2: L3 style",
        "c1: L3 style c2: error",
        "global: L3 style",
        "c1: L2 alternative",
        "c1: L1 wrong",
        "c1: L3 fabricated",
        "unsupported",
    ],
)
def test_cannot_downgrade_fact_or_unknown(msg):
    assert adjudicate([msg], [DIRECT])[0] == [msg]


@pytest.mark.parametrize(
    "text", ["可能增加 50%", "可能证明因果", "一定有效", "may prove causation", "已证实可能有效"]
)
def test_uncertainty_requires_real_qualification(text):
    c = dict(ADVICE, text=text)
    assert adjudicate(["c1: L2 alternative"], [c])[0]


def test_fatal_beats_style():
    a = setup_agent(dict(claims=[DIRECT]), dict(issues=["c1: L3 style", "c1: L0 invalid evidence"]))
    output = []
    with pytest.raises(ProviderFailure):
        produce(a, output)
    assert output == [] and len(a.provider.calls) == 2


def test_bounds_answer_derived_from_counts():
    row = paper("e", "Of 80 objects, 30 were observed and 12 passed.")
    calc = dict(
        kind="calculation",
        operator="bounds",
        qid="q1",
        sources=[dict(span="s1", quote=row["excerpt"], value=n) for n in ["12", "30", "80"]],
    )
    a = setup_agent(dict(claims=[calc]), OK, OK)
    out = []
    produce(a, out, [row])
    assert "62/80" in out[0] and "77.5%" in out[0] and len(out[0].citations) == 1
    assert a.proofs[0]["operator"] == "bounds" and len(a.proofs[0]["operands"]) == 3


@pytest.mark.parametrize(
    "op,txt,args,q,expected",
    [
        ("quadrature", "Errors are 1 / 3 mas and 4 mas.", "3 4", "", None),
        (
            "ppv",
            "Sensitivity 90%, false positive rate 10%.",
            "90 10",
            "基率20%，另一组基率40%，分别估算。",
            None,
        ),
        ("quadrature", "The independent errors are 3 mas and 4 mas.", "3 4", "", "5 mas"),
        ("ppv", "Sensitivity 90%, false positive rate 10%.", "90 10", "基率 20%", "69.230769"),
        ("bounds", "Of 80 systems, only 30 were tested with ≤12 successes.", "12 30 80", "", None),
        ("bounds", "Of 80 systems, only 30 were tested and 12％ passed.", "12 30 80", "", None),
        (
            "bounds",
            "Of 80 systems, only 30 were tested and 12 000 then passed.",
            "12 30 80",
            "",
            None,
        ),
        ("bounds", "In 80 seconds, the velocity was 30 km/h and mass 12 kg.", "12 30 80", "", None),
        ("quadrature", "Uncertainties are 3 mas per year and 4 mas.", "3 4", "", None),
        ("quadrature", "Uncertainties are 3 mas yr−1 and 4 mas.", "3 4", "", None),
        ("ppv", "Sensitivity 90%, false positive rate 10%.", "90 10", "基率 20%至40%", None),
        ("ppv", "Sensitivity 90%, false positive rate 10%.", "90 10", "非基率20%", None),
        ("ppv", "Sensitivity 90%, false positive rate 10%.", "90 10", "prevalence 20%-50%", None),
        ("ppv", "Sensitivity 90%, false positive rate 10%.", "90 10", "失误发生率20%", None),
    ],
)
def test_calculation_guard(op, txt, args, q, expected):
    row = paper("e", txt)
    calc = dict(
        kind="calculation",
        operator=op,
        qid="q1",
        sources=[dict(span="s1", quote=txt, value=n) for n in args.split()],
    )
    a = setup_agent(dict(claims=[calc]), OK, OK)
    a.memory.question = q
    out = []
    if not expected:
        with pytest.raises(ValueError):
            produce(a, out, [row])
        assert not out
        return
    produce(a, out, [row])
    assert expected in out[0]
    for x in a.proofs[0]["operands"]:
        if "range" in x:
            i, j = x["range"]
            assert txt[i - 50 : j - 50] == x["value"]
        else:
            assert q[slice(*x["question_range"])] == x["value"]


@pytest.mark.parametrize(
    "local,full",
    [
        (OK, issue("c2: L1 wrong, global: L1 omitted qualifier")),
        (issue("c2: L1 wrong and c1: L1 measurement invented"), OK),
        (issue("global: L1 missing qualifier"), OK),
        (issue("c1: L3 style"), OK),
        (OK, issue("c2: L1 wrong and global: L0 integrity failure")),
    ],
)
def test_never_prune_ambiguous_veto(local, full):
    a = setup_agent(
        dict(claims=[DIRECT]),
        OK,
        issue("q1: L1 missing proposal"),
        dict(additions=[ADVICE]),
        OK,
        local,
        full,
        OK,
    )
    out = []
    with pytest.raises(ProviderFailure):
        produce(a, out)
    assert not out


@pytest.mark.parametrize(
    "text",
    [
        "试验成功了，建议跟进。",
        "This is true. We suggest a new sample.",
        "不可能失败。",
        "建议复查。甲是乙的直接病因。",
    ],
)
def test_hedge_is_not_a_substring(text):
    assert adjudicate(["c1: L2 alternative"], [dict(ADVICE, text=text)])[0]


def test_explicit_one_sigma_is_a_qualifier_not_a_denominator():
    x = "The random error was 0.02 mas."
    y = "Independent calibration changes the estimate by 0.03 mas at one standard deviation."
    row = paper("a", x + " " + y)
    claim = dict(
        qid="q1",
        kind="calculation",
        operator="quadrature",
        sources=[dict(span="s1", quote=x, value="0.02"), dict(span="s1", quote=y, value="0.03")],
    )
    a = setup_agent(dict(claims=[claim]), OK, OK)
    out = []
    produce(a, out, [row])
    assert len(out) == 1 and "0.0360555" in out[0]
    assert [v["unit"] for v in a.proofs[0]["operands"]] == ["mas", "mas"]


@pytest.mark.parametrize(
    "q,want",
    [
        ("合并误差是多少？", "quadrature"),
        ("最低和最高各多少？", "bounds"),
        ("基率为20%，预测值？", "ppv"),
        ("简述方法", ""),
    ],
)
def test_only_relevant_operations_offered(q, want):
    from rpb.adapters.research_agent_prompts import computation_guidance

    prompt = computation_guidance(q)
    assert [op for op in ["bounds", "quadrature", "ppv"] if op in prompt] == (
        [want] if want else []
    )

    if want == "quadrature":
        assert "distinct numeric anchor" in prompt and "use interpretation" in prompt


def test_calculation_and_prose_source_contracts_are_distinct():
    from rpb.adapters.research_agent_prompts import REVISE, WRITE, WRITE_EXCERPTS

    for prompt in (WRITE, WRITE_EXCERPTS, REVISE):
        assert "Only kind calculation may include value in sources" in prompt
        assert "For prose derivations use interpretation" in prompt
        assert "A calculation or derived statistic MUST be" not in prompt
