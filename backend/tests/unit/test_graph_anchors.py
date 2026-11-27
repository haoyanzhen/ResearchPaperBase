"""Requirements for exact, single-chunk quotation anchoring; no fuzzy repair."""

import copy
import json
from pathlib import Path

import pytest

from rpb.modules.knowledge.domain.graph_anchors import exact_span, resolve_extraction


def proposal(label, quote=None, **context):
    return {
        "entities": [{"kind": "method", "label": label, **context}],
        "claims": [
            {
                "source": "asset",
                "target": 0,
                "predicate": "uses_method",
                "quote": quote or label,
                **context,
            }
        ],
    }


@pytest.mark.parametrize(
    "text,quote,prefix,suffix,expected",
    [
        ("GraphRAG", "GraphRAG", "", "", (0, 8)),
        ("a RAG b RAG c", "RAG", "b ", " c", (8, 11)),
        ("a RAG b RAG c", "RAG", "", " b", (2, 5)),
        ("😀e\u0301中文\r\n方法", "中文\r\n方法", "😀e\u0301", "", (3, 9)),
        ("query-\nfocused summarization", "query-\nfocused", "", " summarization", (0, 14)),
    ],
)
def test_exact_codepoint_spans(text, quote, prefix, suffix, expected):
    assert exact_span(text, quote, prefix, suffix) == expected
    assert text[slice(*expected)] == quote


@pytest.mark.parametrize(
    "text,quote,prefix,suffix",
    [
        ("RAG RAG", "RAG", "", ""),
        ("aaaa", "aaa", "", ""),  # overlapping matches are still ambiguous
        ("RAG", "rag", "", ""),
        ("e\u0301", "é", "", ""),
        ("query-\nfocused", "query-focused", "", ""),
        ("a  b", "a b", "", ""),
        ("x", "x", None, ""),
        ("x", "x", "", 1),
        ("x", 1, "", ""),
        ("x", "", "", ""),
        (" x ", " ", "", ""),
    ],
)
def test_missing_ambiguous_or_rewritten_text_rejected(text, quote, prefix, suffix):
    with pytest.raises(ValueError):
        exact_span(text, quote, prefix, suffix)


def test_context_disambiguates_without_becoming_claim_support_or_mutating_input():
    raw = proposal("RAG", prefix="new ")
    before = copy.deepcopy(raw)
    entities, claims = resolve_extraction("old RAG; new RAG", raw)
    assert (entities[0].start, entities[0].end) == (13, 16)
    assert (claims[0].start, claims[0].end) == (13, 16)
    assert raw == before
    # Claim's context contains the entity, but the quote itself does not.
    raw["claims"][0].update(quote="; new", prefix="old RAG", suffix=" RAG")
    with pytest.raises(ValueError, match="does not contain target"):
        resolve_extraction("old RAG; new RAG", raw)


def test_same_name_at_different_occurrence_is_not_support():
    raw = proposal("RAG", prefix="new ")
    raw["claims"][0].update(prefix="old ")
    with pytest.raises(ValueError, match="does not contain target"):
        resolve_extraction("old RAG; new RAG", raw)


def test_related_to_requires_both_anchored_occurrences_in_quote():
    raw = {
        "entities": [{"kind": "method", "label": "RAG"}, {"kind": "concept", "label": "graphs"}],
        "claims": [
            {"source": 0, "target": 1, "predicate": "related_to", "quote": "RAG uses graphs"}
        ],
    }
    entities, claims = resolve_extraction("RAG uses graphs.", raw)
    assert len(entities) == 2 and (claims[0].start, claims[0].end) == (0, 15)
    raw["claims"][0]["quote"] = "graphs"
    with pytest.raises(ValueError, match="invalid relation"):
        resolve_extraction("RAG uses graphs.", raw)


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p["entities"][0].update(start=0, end=3),
        lambda p: p["claims"][0].update(start=0, end=3),
        lambda p: p["entities"][0].update(instruction="publish"),
        lambda p: p["entities"][0].update(kind="paper"),
        lambda p: p["claims"][0].update(target=True),
        lambda p: p["claims"][0].update(target=9),
        lambda p: p["claims"][0].update(predicate="mentions"),
        lambda p: p["claims"][0].update(source="chunk"),
        lambda p: p["entities"].append({"kind": "method", "label": "missing"}),
        lambda p: p.update(extra="x"),
        lambda p: p.update(entities=None),
        lambda p: p.update(claims=[None]),
    ],
)
def test_invalid_item_rejects_whole_proposal(change):
    raw = proposal("RAG")
    change(raw)
    with pytest.raises(ValueError):
        resolve_extraction("RAG", raw)


def test_limits_and_empty_success():
    assert resolve_extraction("source", {"entities": [], "claims": []}) == ([], [])
    raw = proposal("RAG")
    raw["entities"] *= 100
    raw["claims"] *= 200
    assert tuple(map(len, resolve_extraction("RAG", raw))) == (100, 200)
    for key in ("entities", "claims"):
        excessive = copy.deepcopy(raw)
        excessive[key].append(excessive[key][0])
        with pytest.raises(ValueError, match="limit"):
            resolve_extraction("RAG", excessive)


def test_actual_corpus_unique_quote_resolves_but_ambiguous_and_absent_do_not():
    # Frozen source only; constructed proposals are NOT new model quality evidence.
    path = Path(__file__).resolve().parents[1] / "fixtures/graph-corpus-anchor.json"
    text = json.loads(path.read_text())["text"]
    entities, claims = resolve_extraction(text, proposal("GraphRAG"))
    assert (entities[0].start, entities[0].end) == (646, 654)
    assert (claims[0].start, claims[0].end) == (646, 654)
    for label in ("RAG", "query-focused summarization (QFS)"):
        with pytest.raises(ValueError, match="missing or ambiguous"):
            resolve_extraction(text, proposal(label))


def test_new_build_profile_cannot_reuse_offset_based_extraction_identity():
    from rpb.adapters.knowledge_baseline_papers import content_digest
    from rpb.adapters.knowledge_vector_builder import vector_build_profile

    run = {
        "config_snapshot": {"model_selection": {"model": "test"}, "config_revision": 1},
        "model_config": {"protocol": "openai_chat"},
    }
    profile = vector_build_profile(run, {"profile_id": "test-embedding"})
    old = {
        **profile,
        "extractor_schema_revision": "single-slice-v1",
        "extractor_prompt_revision": "single-slice-prompt-v2",
    }
    assert content_digest(profile) != content_digest(old)
    assert profile["graph_rules_revision"] == old["graph_rules_revision"]
