"""Accepted business rules: item retention, dependent pruning, explicit loss."""

import copy

import pytest

from rpb.modules.knowledge.domain.graph_partial import ExtractionRejected, resolve_partial


def test_rejected_middle_entity_does_not_retarget_relation_indices():
    text = "Alpha uses Beta."
    raw = {
        "entities": [
            {"kind": "concept", "label": "Alpha"},
            {"kind": "method", "label": "missing"},
            {"kind": "method", "label": "Beta"},
        ],
        "claims": [
            {"source": 0, "target": 2, "predicate": "related_to", "quote": text},
            {"source": 1, "target": 2, "predicate": "related_to", "quote": text},
            {"source": "asset", "target": 1, "predicate": "uses_method", "quote": text},
        ],
    }
    before = copy.deepcopy(raw)
    result = resolve_partial(text, raw)
    assert [e.label for e in result.entities] == ["Alpha", "Beta"]
    assert len(result.claims) == 1
    assert (result.claims[0].source, result.claims[0].target) == (0, 1)
    assert result.report["status"] == "partial"
    assert result.report["rejected"] == [
        {"kind": "entity", "index": 1, "reason": "invalid_entity"},
        {"kind": "claim", "index": 1, "reason": "rejected_endpoint"},
        {"kind": "claim", "index": 2, "reason": "rejected_endpoint"},
    ]
    assert result.report["proposal"] == before == raw


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {"kind": "concept", "label": "absent"},
        {"kind": "concept", "label": "Alpha", "start": 0, "end": 5},
    ],
)
def test_invalid_item_is_retained_in_audit_not_graph(bad):
    raw = {"entities": [bad, {"kind": "concept", "label": "Alpha"}], "claims": []}
    result = resolve_partial("Alpha", raw)
    assert len(result.entities) == 1 and result.report["accepted_entities"] == 1
    assert result.report["proposed_entities"] == 2
    assert result.report["proposal"]["entities"][0] == bad


@pytest.mark.parametrize(
    "source,target", [(True, 0), ("asset", True), ([], 0), ({}, 0), (3, 0), ("asset", -1)]
)
def test_invalid_endpoints_do_not_become_valid_after_index_compaction(source, target):
    result = resolve_partial(
        "Alpha",
        {
            "entities": [{"kind": "concept", "label": "Alpha"}],
            "claims": [
                {"source": source, "target": target, "predicate": "mentions", "quote": "Alpha"}
            ],
        },
    )
    assert result.report["status"] == "partial" and not result.claims


def test_valid_empty_is_distinct_from_all_items_rejected():
    empty = resolve_partial("Alpha", {"entities": [], "claims": []})
    assert empty.report["status"] == "complete"
    with pytest.raises(ExtractionRejected) as error:
        resolve_partial(
            "Alpha", {"entities": [{"kind": "concept", "label": "missing"}], "claims": []}
        )
    assert error.value.report["status"] == "failed"
    assert error.value.report["rejected"]


def test_ambiguous_entity_and_dependent_claim_rejected_valid_entity_preserved():
    result = resolve_partial(
        "RAG RAG GraphRAG",
        {
            "entities": [
                {"kind": "method", "label": "RAG"},
                {"kind": "method", "label": "GraphRAG"},
            ],
            "claims": [
                {"source": "asset", "target": 0, "predicate": "uses_method", "quote": "RAG"},
                {"source": "asset", "target": 1, "predicate": "uses_method", "quote": "GraphRAG"},
            ],
        },
    )
    assert len(result.entities) == len(result.claims) == 1
    assert result.claims[0].target == 0
    assert result.report["status"] == "partial"


@pytest.mark.parametrize(
    "proposal",
    [
        {},
        {"entities": None, "claims": []},
        {"entities": [], "claims": [], "extra": 0},
        {"entities": [{}] * 101, "claims": []},
    ],
)
def test_unparseable_envelope_or_limits_not_partial_success(proposal):
    with pytest.raises(ValueError):
        resolve_partial("text", proposal)
