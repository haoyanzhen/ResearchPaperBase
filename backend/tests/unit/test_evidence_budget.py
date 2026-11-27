import pytest

from rpb.modules.knowledge.domain.evidence_budget import (
    EvidenceCandidate,
    GenerationCapacity,
    pack_evidence,
)


def capacity(context=1000, history=100, output=100):
    # A deterministic exact test tokenizer: fixture token units are explicit;
    # path wrappers cost 7 units, each excerpt+reference costs 10 units.
    return GenerationCapacity(
        "fixture-model",
        "fixture-tokenizer-v1",
        context,
        output,
        10,
        lambda items: history + sum(10 + 7 * len(i["graph_paths"]) for i in items),
    )


def candidate(identity, paths=()):
    return EvidenceCandidate(identity, {"evidence": {"id": identity}, "excerpt": identity}, paths)


def test_all_required_history_query_and_output_reserve_counted_before_evidence():
    with pytest.raises(ValueError, match="required history"):
        pack_evidence((candidate("a"),), capacity(context=210), 1000)
    with pytest.raises(ValueError, match="cannot contain"):
        pack_evidence((candidate("a"),), capacity(context=219), 1000)
    result = pack_evidence((candidate("a"),), capacity(context=220), 1000)
    assert result.used_tokens == 10 and len(result.items) == 1


def test_path_and_every_support_are_charged_atomically():
    path = {
        "graph_view_id": "g",
        "node_ids": ["x", "y"],
        "edge_ids": ["e"],
        "support_evidence_ids": ["b", "c"],
    }
    candidates = (candidate("a", (path,)), candidate("b"), candidate("c"))
    result = pack_evidence(candidates, capacity(), 36)
    assert len(result.items) == 3
    assert all(i["graph_paths"] == [] for i in result.items)
    assert result.used_tokens == 30 and result.budget_limited
    complete = pack_evidence(candidates, capacity(), 37)
    assert complete.items[0]["graph_paths"] == [path]
    assert complete.used_tokens == 37 and not complete.budget_limited


def test_duplicate_shared_support_not_charged_twice_and_final_cap():
    path = {"support_evidence_ids": ["a", "b"]}
    result = pack_evidence((candidate("a", (path,)), candidate("b", (path,))), capacity(), 34)
    assert len(result.items) == 2 and result.used_tokens == 34
    bounded = pack_evidence(tuple(candidate(str(i)) for i in range(20)), capacity(), 1000)
    assert len(bounded.items) == 12 and bounded.budget_limited


def test_missing_support_is_integrity_failure_not_budget_omission():
    with pytest.raises(ValueError, match="complete evidence"):
        pack_evidence((candidate("a", ({"support_evidence_ids": ["missing"]},)),), capacity(), 100)


def test_empty_retrieval_differs_from_nonempty_budget_failure():
    assert pack_evidence((), capacity(), 1).items == ()
    with pytest.raises(ValueError, match="cannot contain"):
        pack_evidence((candidate("a"),), capacity(), 1)


def test_unknown_tokenizer_or_output_limit_cannot_admit_generation():
    cap = GenerationCapacity("model", "", 1000, 100, 10, lambda _: 1)
    with pytest.raises(ValueError, match="unproven"):
        pack_evidence((), cap, 100)
    with pytest.raises(ValueError, match="unproven"):
        pack_evidence((), capacity(output=0), 100)


def test_original_text_rank_precedes_low_rank_path_support():
    path = {"support_evidence_ids": ["c"]}
    result = pack_evidence(
        (candidate("a", (path,)), candidate("b"), candidate("c")), capacity(), 27
    )
    assert [item["evidence"]["id"] for item in result.items] == ["a", "b"]
    assert all(not item["graph_paths"] for item in result.items)
    assert result.budget_limited


def test_table_body_and_note_are_packed_together_without_partial_context():
    body = EvidenceCandidate("body", {"excerpt": "body"}, required_ids=("note",))
    note = EvidenceCandidate("note", {"excerpt": "note"}, required_ids=("body",))
    with pytest.raises(ValueError, match="cannot contain"):
        pack_evidence((body, note), capacity(), 19)
    result = pack_evidence((body, note), capacity(), 20)
    assert [item["excerpt"] for item in result.items] == ["body", "note"]
    assert result.used_tokens == 20
    fallback = pack_evidence((body, note, candidate("other")), capacity(), 10)
    assert [item["excerpt"] for item in fallback.items] == ["other"]
    assert fallback.budget_limited


def test_missing_table_note_is_integrity_failure_before_packing():
    body = EvidenceCandidate("body", {"excerpt": "body"}, required_ids=("missing-note",))
    with pytest.raises(ValueError, match="logical evidence context"):
        pack_evidence((body,), capacity(), 1000)


def test_graph_path_cannot_import_table_support_without_its_note():
    body = EvidenceCandidate("body", {"excerpt": "body"}, required_ids=("note",))
    note = EvidenceCandidate("note", {"excerpt": "note"}, required_ids=("body",))
    lead = candidate("a", ({"support_evidence_ids": ["body"]},))
    result = pack_evidence((lead, body, note), capacity(), 27)
    assert [item["excerpt"] for item in result.items] == ["a"]
    assert not result.items[0]["graph_paths"]
