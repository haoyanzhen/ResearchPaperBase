"""Approved conditional context rules and immutable historical report semantics."""

import copy
import json

import pytest
from test_analysis_provider import HTTP, config, permit, response

from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_vector_builder import vector_build_profile
from rpb.modules.knowledge.domain.graph_anchors import exact_span
from rpb.modules.knowledge.domain.graph_partial import (
    CONDITIONAL_REVISION,
    LEGACY_REVISION,
    resolve_partial,
)


@pytest.mark.parametrize("prefix,suffix", [("wrong", ""), ("", "wrong"), ("x", "y")])
def test_unique_quote_context_is_dormant_but_retained(prefix, suffix):
    text = "😀中文 uses Alpha"
    raw = {
        "entities": [{"kind": "method", "label": "Alpha", "prefix": prefix, "suffix": suffix}],
        "claims": [
            {
                "source": "asset",
                "target": 0,
                "predicate": "uses_method",
                "quote": "Alpha",
                "prefix": prefix,
                "suffix": suffix,
            }
        ],
    }
    before = copy.deepcopy(raw)
    result = resolve_partial(text, raw)
    assert result.report["revision"] == CONDITIONAL_REVISION
    assert result.report["status"] == "complete"
    assert result.report["proposal"] == before == raw
    assert (result.entities[0].start, result.entities[0].end) == (9, 14)
    assert (result.claims[0].start, result.claims[0].end) == (9, 14)


@pytest.mark.parametrize(
    "quote,prefix,suffix",
    [
        ("missing", "Alpha", ""),
        ("Alpha", "", ""),
        ("Alpha", "not adjacent", ""),
        ("Alpha", "", "wrong"),
    ],
)
def test_missing_or_multiple_quotes_never_guess(quote, prefix, suffix):
    with pytest.raises(ValueError):
        exact_span("Alpha first; Alpha second", quote, prefix, suffix)


def test_context_selects_second_nested_variant_and_overlapping_occurrence():
    text = "Claude-1.3 60%; Claude-1.3 (100K) 61%"
    assert exact_span(text, "Claude-1.3", suffix=" (100K)") == (16, 26)
    assert exact_span("aaaa", "aaa", prefix="a") == (1, 4)
    with pytest.raises(ValueError):
        exact_span("aaaa", "aaa", prefix="b")


@pytest.mark.parametrize("prefix,suffix", [(None, ""), ("", 1), ([], "")])
def test_dormant_context_still_obeys_schema(prefix, suffix):
    with pytest.raises(ValueError):
        exact_span("Alpha", "Alpha", prefix, suffix)


def test_legacy_replay_keeps_rejection_and_dependency_cascade():
    raw = {
        "entities": [
            {"kind": "concept", "label": "Beta"},
            {"kind": "method", "label": "Alpha", "prefix": "wrong"},
        ],
        "claims": [{"source": "asset", "target": 1, "predicate": "uses_method", "quote": "Alpha"}],
    }
    legacy = resolve_partial("Alpha Beta", raw, revision=LEGACY_REVISION)
    assert legacy.report["revision"] == LEGACY_REVISION
    assert legacy.report["accepted_entities"] == 1
    assert legacy.report["rejected"] == [
        {"kind": "entity", "index": 1, "reason": "invalid_entity"},
        {"kind": "claim", "index": 0, "reason": "rejected_endpoint"},
    ]
    current = resolve_partial("Alpha Beta", raw)
    assert len(current.entities) == 2 and len(current.claims) == 1
    assert (
        resolve_partial(
            "Alpha Beta", legacy.report["proposal"], revision=legacy.report["revision"]
        ).report
        == legacy.report
    )
    with pytest.raises(ValueError, match="unknown"):
        resolve_partial("Alpha Beta", raw, revision="future")


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_all_protocols_apply_conditional_context(protocol):
    raw = {"entities": [{"kind": "concept", "label": "Alpha", "prefix": "wrong"}], "claims": []}
    http = HTTP(response(protocol, json.dumps(raw)))
    result = GraphExtractionProvider(http).extract_with_report(
        config(protocol), "custom-model", "secret", "Alpha", {}, permit
    )
    assert len(result.entities) == 1 and result.report["status"] == "complete"
    assert len(http.calls) == 1


def test_build_identity_changes_for_conditional_semantics():
    run = {
        "config_snapshot": {"model_selection": {"model": "test"}, "config_revision": 1},
        "model_config": {"protocol": "openai_chat"},
    }
    profile = vector_build_profile(run, {"profile_id": "test-embedding"})
    old = {
        **profile,
        "extractor_prompt_revision": "single-slice-prompt-v4",
        "graph_rules_revision": "paper-chunk-partial-v2",
    }
    assert content_digest(old) != content_digest(profile)
    assert profile["graph_rules_revision"] == "paper-chunk-mentions-v2"
