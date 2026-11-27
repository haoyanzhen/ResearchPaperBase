"""Approved mentions semantics: occurrence is independent of use/type, versioned."""

import copy

import pytest
from test_graph_correction import SequenceHTTP, extract
from test_mention_correction import FIRST, GOOD, TEXT

from rpb.modules.knowledge.domain.graph_correction import replay_report
from rpb.modules.knowledge.domain.graph_mentions import resolve_mentions


def proposal(kind, source="chunk", predicate="mentions"):
    return {
        "entities": [{"id": "e", "kind": kind, "label": "Alpha"}],
        "mentions": [{"id": "m", "entity_id": "e", "quote": "Alpha"}],
        "claims": [
            {
                "source": source,
                "target": "e",
                "target_mention": "m",
                "predicate": predicate,
                "quote": "Alpha",
            }
        ],
    }


@pytest.mark.parametrize("kind", ["concept", "keyword", "method", "dataset"])
@pytest.mark.parametrize("source", ["asset", "chunk"])
@pytest.mark.parametrize("structured", [False, True])
def test_all_types_versioned_and_old_reports_preserved(kind, source, structured):
    p = proposal(kind, source)
    scopes = {"row": (0, 5)} if structured else None
    old = resolve_mentions("Alpha", p, structure_scopes=scopes)
    new = resolve_mentions("Alpha", p, structure_scopes=scopes, mentions_all_kinds=True)
    assert len(old.claims) == (1 if kind in ("concept", "keyword") else 0)
    assert len(new.claims) == 1 and new.claims[0].predicate == "mentions"
    assert replay_report("Alpha", old.report, scopes) == old
    assert replay_report("Alpha", new.report, scopes) == new
    assert old.report["revision"] != new.report["revision"]
    # Relabeling an old report as the new semantics cannot validate old rejection counts.
    if kind in ("method", "dataset"):
        changed = copy.deepcopy(old.report)
        changed["revision"] = new.report["revision"]
        with pytest.raises(ValueError):
            replay_report("Alpha", changed, scopes)


@pytest.mark.parametrize(
    "kind,predicate,source,accepted",
    [
        ("method", "uses_method", "asset", True),
        ("dataset", "uses_dataset", "asset", True),
        ("method", "uses_dataset", "asset", False),
        ("dataset", "uses_method", "asset", False),
        ("method", "uses_method", "chunk", False),
        ("dataset", "uses_dataset", "chunk", False),
        ("keyword", "related_to", "e", False),
        ("method", "mentions", "e", False),
    ],
)
def test_other_type_and_source_rules_unchanged(kind, predicate, source, accepted):
    p = proposal(kind, source, predicate)
    if source == "e":
        p["claims"][0]["source_mention"] = "m"
    r = resolve_mentions("Alpha", p, mentions_all_kinds=True)
    assert bool(r.claims) == accepted


@pytest.mark.parametrize("mutation", ["wrong_owner", "absent_quote", "other_position", "bad_scope"])
def test_widening_never_repairs_bad_evidence(mutation):
    p = proposal("dataset")
    text = "Alpha other Alpha"
    scopes = None
    p["mentions"][0]["prefix"] = "other "
    p["claims"][0]["quote"] = "other Alpha"
    if mutation == "wrong_owner":
        p["mentions"][0]["entity_id"] = "unknown"
    if mutation == "absent_quote":
        p["claims"][0]["quote"] = "invented Alpha"
    if mutation == "other_position":
        p["claims"][0]["quote"] = "Alpha other"
    if mutation == "bad_scope":
        scopes = {"first": (0, 5)}
        p["claims"][0]["structure_id"] = "first"
    from rpb.modules.knowledge.domain.graph_partial import ExtractionRejected

    try:
        r = resolve_mentions(text, p, structure_scopes=scopes, mentions_all_kinds=True)
    except ExtractionRejected:
        return
    assert not r.claims


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_v2_provider_correction_preserves_kind_and_predicate(protocol):
    first, good = copy.deepcopy(FIRST), copy.deepcopy(GOOD)
    for p in [first, good]:
        p["entities"][0]["kind"] = "dataset"
    http = SequenceHTTP(protocol, values=[first, good])
    audit = []
    r = extract(
        http, text=TEXT, metadata={"graph_schema_revision": "entity-mentions-v2"}, audit=audit
    )
    assert r.report["revision"] == "mention-location-correction-v2"
    assert r.report["validation_revision"] == "entity-mentions-v2"
    assert r.entities[0].kind == "dataset" and r.claims[0].predicate == "mentions"
    assert len(http.calls) == 2 and replay_report(TEXT, r.report) == r
    assert audit[0]["policy"]["revision"] == "mention-location-correction-v2"
    prompt = str(http.calls[0][5])
    assert "mentions->method/dataset" not in prompt
    assert "concept/keyword/method/dataset" in prompt


def test_prompt_rule_replacement_never_changes_source_or_metadata():
    import json

    text = "Alpha asset/chunk, target concept/keyword only."
    metadata = {"graph_schema_revision": "entity-mentions-v2", "title": text}
    http = SequenceHTTP(values=[proposal("dataset")])
    r = extract(http, text=text, metadata=metadata)
    sent = json.JSONDecoder().raw_decode(
        http.calls[0][5]["messages"][0]["content"].split("Input: ", 1)[1]
    )[0]
    assert sent == {"text": text, "metadata": metadata}
    assert len(r.claims) == 1
