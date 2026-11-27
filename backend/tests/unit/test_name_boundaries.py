"""Whole-name candidates precede context; historical matching stays reproducible."""

import pytest

from rpb.modules.knowledge.domain.graph_anchors import anchored_span
from rpb.modules.knowledge.domain.graph_correction import replay_report, resolve_correction
from rpb.modules.knowledge.domain.graph_partial import ExtractionRejected, resolve_partial


def locate(text, label="claude-1.3", **kwargs):
    return anchored_span(
        text, {"label": label, **kwargs}, "label", conditional=True, name_boundary=True
    )


@pytest.mark.parametrize(
    "separator", [" ", "\n", ",", ")", ".", "，", "", "—its performance", "–the result"]
)
def test_short_name_excludes_long_variant_and_keeps_offsets(separator):
    text = "claude-1.3-100k; claude-1.3" + separator
    a, b = locate(text)
    assert a == len("claude-1.3-100k; ") and text[a:b] == "claude-1.3"


@pytest.mark.parametrize(
    "text",
    [
        "xclaude-1.3",
        "claude-1.3--100k",
        "claude-1.3../100k",
        "中文claude-1.3",
        "claude-1.3x",
        "claude-1.3-100k",
        "claude-1.3.1",
        "claude-1.3/100k",
        "claude-1.3_100k",
        "claude-1.3\u0301",
        "claude-1.3‑100k",
    ],
)
def test_unique_embedded_occurrence_is_not_a_name(text):
    with pytest.raises(ValueError):
        locate(text)


def test_context_only_after_boundary_and_cannot_resurrect_embedded_match():
    text = "old claude-1.3; new claude-1.3; claude-1.3-100k"
    with pytest.raises(ValueError):
        locate(text)
    assert locate(text, prefix="new ")[0] == text.index("new ") + 4
    with pytest.raises(ValueError):
        locate("claude-1.3-100k", suffix="-100k")
    assert locate("claude-1.3", prefix="wrong") == (0, 10)


def test_structure_scope_does_not_manufacture_name_boundary():
    with pytest.raises(ValueError):
        anchored_span(
            "claude-1.3-100k",
            {"label": "claude-1.3", "structure_id": "cell"},
            "label",
            conditional=True,
            name_boundary=True,
            structure_scopes={"cell": (0, 10)},
        )


def test_claim_quote_substrings_are_unchanged():
    assert anchored_span(
        "foobar", {"quote": "foo"}, "quote", conditional=True, name_boundary=True
    ) == (0, 3)


@pytest.mark.parametrize("revision,scopes", [("partial-items-v4", None), ("partial-items-v5", {})])
def test_legacy_replay_and_recovered_relation(revision, scopes):
    text = "claude-1.3 claude-1.3-100k"
    p = {
        "entities": [{"kind": "method", "label": "claude-1.3"}],
        "claims": [{"source": "asset", "target": 0, "predicate": "uses_method", "quote": text}],
    }
    with pytest.raises(ExtractionRejected) as old:
        resolve_partial(text, p)
    with pytest.raises(ExtractionRejected):
        replay_report(text, old.value.report)
    new = resolve_partial(text, p, revision=revision, structure_scopes=scopes)
    assert len(new.entities) == len(new.claims) == 1
    assert new.entities[0].start == 0 and new.entities[0].end == 10
    assert replay_report(text, new.report, scopes) == new


def test_new_revision_correction_keeps_one_attempt_and_semantic_core():
    text = "old Alpha; new Alpha"
    p = {"entities": [{"kind": "concept", "label": "Alpha"}], "claims": []}
    with pytest.raises(ExtractionRejected) as first:
        resolve_partial(text, p, revision="partial-items-v4")
    fixed = {"entities": [{"kind": "concept", "label": "Alpha", "prefix": "new "}], "claims": []}
    value = resolve_correction(text, first.value.report, fixed)
    assert value.report["validation_revision"] == "partial-items-v4"
    assert len(value.report["attempts"]) == 2
    assert replay_report(text, value.report) == value
