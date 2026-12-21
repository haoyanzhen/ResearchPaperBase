"""Behavioral cases for member B planning, grouped citation reviews and attention hints."""

import json
from contextlib import nullcontext
from types import SimpleNamespace

import pytest

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_focus import Focus
from rpb.adapters.research_observation import for_packing, measure, observed_turn, turn_key
from rpb.adapters.research_provider import GROUP_REVIEW, ResearchProvider, batch_findings
from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity


def test_exact_count_only_reused_during_one_packing():
    seen = []

    def remote(items):
        seen.append(json.dumps(items))
        return len(seen)

    original = GenerationCapacity("q", "r", 100, 10, 2, remote)
    packing = for_packing(original)
    a = {"id": "a", "text": "abc"}
    assert packing.count_request([a]) == packing.count_request([dict(a)]) == 1
    assert packing.count_request([dict(reversed(a.items()))]) == 2
    a["text"] = "changed"
    assert packing.count_request([a]) == 3
    assert original.count_request([a]) == 4
    assert for_packing(original).count_request([a]) == 5


def test_failure_is_not_cached():
    outcomes = iter([None, True, 10])

    def count(_):
        n = next(outcomes)
        if n is None:
            raise ProviderFailure("STATE_OPERATION_NOT_ALLOWED")
        return n

    packing = for_packing(GenerationCapacity("q", "r", 100, 10, 2, count))
    with pytest.raises(ProviderFailure):
        packing.count_request([])
    assert packing.count_request([]) is True
    assert packing.count_request([]) == 10


def test_coverage_stages_are_diagnostic_and_private(caplog):
    @observed_turn
    def turn():
        with measure("packing"):
            f = Focus(
                "Vega? Deneb? 控制在300字以内",
                [SimpleNamespace(role="assistant", text="Vega confidential [1]")],
                [{"excerpt": "Vega Deneb confidential"}],
            )
            f.observe("draft", "Vega confidential [3]")
            assert f.hints()["max_body_characters"] == 300
            assert 2 in f.hints()["check_for_possible_omissions"]
            assert f.hints()["repeated_lines_to_reconsider"] == 1
            f.observe("revision_raw", "Deneb Vega")
            f.observe("revision_bound", "Deneb")
            raise RuntimeError("confidential")

    with pytest.raises(RuntimeError):
        turn()
    assert turn_key() == "standalone"
    assert "confidential" not in caplog.text and "Vega" not in caplog.text
    assert "lost=1" in caplog.text and "gained=1" in caplog.text
    assert "research_timing" in caplog.text and "packing" in caplog.text


@pytest.mark.parametrize(
    "bad",
    [
        "{}",
        '{"groups":[]}',
        '{"groups":[{"id":true,"issues":[]}]}',
        '{"groups":[{"id":1,"id":1,"issues":[]}]}',
        '{"groups":[{"id":1,"issues":[4]}]}',
    ],
)
def test_missing_or_invalid_batch_verdict_never_clears_a_group(bad):
    assert batch_findings(lambda *a: bad, "Q", [((("x", "quote"),), ["claim"])]) is None


def run_batch(verdict):
    calls = []
    quotes = [f"Star {n} has a measured diameter." for n in range(3)]
    draft = "\n".join(f"{q} [a] «{q}»" for q in quotes)

    class Provider(ResearchProvider):
        def _complete(self, *args):
            calls.append(args[-1])
            if args[-1] == "final":
                return draft
            if args[-2] == GROUP_REVIEW:
                assert not args[5]
                assert [r["quote"] for r in args[4]["groups"]] == quotes
                if isinstance(verdict, Exception):
                    raise verdict
                return verdict
            return '{"issues":[]}'

    published = []
    result = Provider(SimpleNamespace(streaming_chat=True)).generate(
        {},
        "model",
        "",
        (),
        "Stars?",
        [dict(evidence={"id": "a", "locator": {"start_offset": 0}}, excerpt=" ".join(quotes))],
        nullcontext,
        published.append,
    )
    assert published == [result] and [c["excerpt"] for c in result.citations] == quotes
    return calls


def test_three_groups_one_call_or_independent_fallback():
    good = json.dumps({"groups": [dict(id=i, issues=[]) for i in (1, 2, 3)]})
    assert run_batch(good) == ["final", "scientific_review", "scientific_review"]
    assert run_batch("{}").count("scientific_review") == 5
    with pytest.raises(ProviderFailure, match="STATE_OPERATION_NOT_ALLOWED"):
        run_batch(ProviderFailure("STATE_OPERATION_NOT_ALLOWED"))


def test_batch_preserves_scientific_rules_and_maps_issue_to_claim():
    from rpb.adapters.research_scientific_review import QUANTITY_AUDIT, RELATION_AUDIT

    def complete(payload, system, stage, sources):
        assert QUANTITY_AUDIT in system and RELATION_AUDIT in system
        assert payload["groups"][0]["id"] == 7
        return '{"groups":[{"id":7,"issues":["missing units"]}]}'

    issues = batch_findings(complete, "Q", [((("x", "quote"),), ["Mass was 17."])], 6)
    assert "Mass was 17." in issues[0] and "missing units" in issues[0]


@pytest.mark.parametrize(
    "query",
    [
        "请列出每个名字最多15字的项目。",
        "标题不超过20字，展开讨论。",
        "请列出控制在30字以内的字段。",
    ],
)
def test_local_length_constraints_are_not_global(query):
    assert "max_body_characters" not in Focus(query, [], []).hints()


def test_focus_points_to_distant_passages_without_treating_translation_as_rejection():
    f = Focus("Vega observations? Deneb spectrum? 请简洁回答，控制在 300 字以内。", [], [])
    f.index(
        [("P1", "Vega observations"), ("P2", "Vega"), ("P3", "Vega"), ("P30", "Deneb spectrum")]
    )
    f.observe("draft", "织女星的直径已测量。")
    h = f.hints()
    assert h["candidate_labels_by_part"] == {"1": ["P1", "P2"], "2": ["P30"]}
    assert h["max_body_characters"] == 300
    assert 1 in h["check_for_possible_omissions"]


def test_repacking_duplicate_exact_views_preserves_all_items_and_reduces_requests():
    from test_query_evidence import fixture

    from rpb.adapters.knowledge_query_evidence import pack_ranked_evidence

    project, data, ranking = fixture()
    calls = []

    def count(items):
        calls.append(1)
        return 5 + len(items) * 10

    cap = GenerationCapacity("model", "r", 2048, 256, 12, count)
    expected = pack_ranked_evidence(project, data, ranking, cap, 512)
    baseline = len(calls)
    calls.clear()
    cached = for_packing(cap)
    assert pack_ranked_evidence(project, data, ranking, cached, 512) == expected
    first = len(calls)
    assert pack_ranked_evidence(project, data, ranking, cached, 512) == expected
    assert len(calls) == first < baseline


def test_pre_and_post_binding_show_numeric_loss_without_leaking_values(caplog):
    from rpb.adapters.research_provider import bind_passage_answers

    f = Focus("控制在 10 字以内。", [], [])
    packet = '{"answers":[{"answer":"Example 7391","passage":"P99"},{"answer":"V","passage":"P1"}]}'
    with pytest.raises(ProviderFailure):
        bind_passage_answers(packet, [("a", "Vega")], focus=f)
    assert f.hints()["characters_over_limit"] > 0
    f.observe("revision_bound", "Vega")
    assert "numbers_lost=1" in caplog.text and "7391" not in caplog.text
    assert "characters_over_limit" not in f.hints()


@pytest.mark.parametrize("level", ["free", "strict"])
def test_r18_advisory_no_focus_or_extra_generation_rounds(level):
    from test_research_agent import produce, setup_agent

    a = setup_agent()
    a.advisory = True
    a.constraint = level
    calls = []

    def fake(system, stage, body, *rest):
        calls.append(stage)
        assert "focus" not in body
        assert "Treat focus" not in system
        if stage == "agent_synthesis":
            assert "Flag missing units" not in system
            return "首组为72%。[s1:1]"
        return '{"issues":[]}'

    a.call = fake
    assert "72%" in produce(a, [])
    assert calls == (
        ["agent_synthesis"] if level == "free" else ["agent_synthesis", "agent_review"]
    )


def test_local_timing_cannot_be_replaced_by_the_caller():
    from rpb.adapters.research_local import LocalHTTP

    http = LocalHTTP(linux_member=True)
    with pytest.raises(ProviderFailure, match="CONFIG_CONNECTION_FAILED"):
        http.request(http.base, "/version", "", "openai_chat", "", None, 10, progress=object())


def test_local_large_graph_exact_prefix_and_support_budget():
    from rpb.modules.knowledge.domain.evidence_budget import EvidenceCandidate, pack_evidence

    calls = []

    def count(items):
        calls.append(items)
        return 10 + sum(10 + 3 * len(x["graph_paths"]) for x in items)

    paths = tuple(dict(support_evidence_ids=["a", "b"], i=i) for i in range(300))
    candidates = (
        EvidenceCandidate("a", {"excerpt": "A"}, paths),
        EvidenceCandidate("b", {"excerpt": "B"}),
    )
    cap = GenerationCapacity("q", "r", 2048, 20, 10, count)
    old = pack_evidence(candidates, cap, 36)
    assert len(calls) > 300
    calls.clear()
    result = pack_evidence(candidates, for_packing(cap), 36)
    assert (
        result == old
        and result.budget_limited
        and result.items[0]["graph_paths"] == list(paths[:5])
    )
    assert len(calls) < 12 and list(result.items) in calls
    assert not pack_evidence(candidates, for_packing(cap), 15).items[0]["graph_paths"]
    assert not pack_evidence(candidates, for_packing(cap), 920).budget_limited


@pytest.mark.parametrize("index", [0, True, 1.5, 3, "1", None])
def test_patch_never_overwrites_unaddressed_claim(index):
    from rpb.adapters.research_provider import bind_passage_answers

    raw = json.dumps({"answers": [dict(answer="Wrong", passage="P1", replace=index)]})
    with pytest.raises(ProviderFailure):
        bind_passage_answers(raw, [("a", "test")], retained=("one", "two"))


def test_local_sibling_survives_omission_and_whole_review_sees_both():
    from test_local_stream import answer

    mixed = '{"answers":[{"answer":"Vega.","passage":"P1"},{"answer":"Bad.","passage":"P99"}]}'
    corrected = '{"answers":[{"answer":"405 nm.","passage":"P1"}]}'
    text = answer(iter(["missing", mixed, corrected, '{"issues":[]}']))
    assert "405 nm." in text and "Vega." in text and "Bad" not in text


def test_local_patch_keeps_other_rows_and_dispute_survives_timeout():
    from test_local_stream import answer

    first = '{"answers":[{"answer":"Vega.","passage":"P1"},{"answer":"404 nm.","passage":"P1"}]}'
    fix = '{"answers":[{"replace":2,"answer":"405 nm.","passage":"P1"}]}'
    inputs = ["missing", first, '{"issues":["wrong wavelength"]}', fix]
    text = answer(iter([*inputs, '{"issues":[]}']))
    assert "405 nm." in text and "Vega." in text and "404" not in text
    subset = answer(iter([*inputs, ProviderFailure("PROVIDER_TIMEOUT"), '{"keep":[1]}']))
    assert "Vega." in subset and "405" not in subset and "逐条复核" in subset


def test_bound_draft_keeps_valid_row_and_prior_objection_during_format_retry():
    from test_local_stream import answer

    draft = (
        "405 nm. [star] «Vega was measured at 405 nm.»\n"
        "999 nm. [star] «Vega was measured at 405 nm.»"
    )
    crit = '{"issues":["999 nm incorrect"]}'
    mixed = '{"answers":[{"answer":"999 nm.","passage":"P1"},{"answer":"invalid","passage":"P99"}]}'
    bad = '{"answers":[{"answer":"999 nm.","passage":"P1"}]}'
    text = answer(
        iter([draft, crit, mixed, bad, ProviderFailure("PROVIDER_TIMEOUT"), '{"keep":[1]}'])
    )
    assert "逐条复核" in text and "405 nm" in text and "999" not in text


def test_large_graph_prefix_discloses_later_smaller_omission():
    from rpb.modules.knowledge.domain.evidence_budget import EvidenceCandidate, pack_evidence

    def count(items):
        return 2 + sum(1 + sum(p["weight"] for p in x["graph_paths"]) for x in items)

    paths = tuple(dict(support_evidence_ids=["a"], weight=w) for w in [99] + [1] * 16)
    candidates = (EvidenceCandidate("a", {"excerpt": "A"}, paths),)
    cap = GenerationCapacity("q", "r", 512, 20, 10, count)
    assert len(pack_evidence(candidates, cap, 20).items[0]["graph_paths"]) == 16
    result = pack_evidence(candidates, for_packing(cap), 20)
    assert result.budget_limited and result.items == ({"excerpt": "A", "graph_paths": []},)
