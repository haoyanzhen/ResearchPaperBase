import copy

import pytest
from test_graph_correction import SequenceHTTP, extract

from rpb.adapters.llm_provider import ProviderFailure
from rpb.modules.knowledge.domain.graph_correction import replay_report

TEXT = "old RAG; new RAG"
FIRST = {
    "entities": [{"id": "e", "kind": "concept", "label": "RAG"}],
    "mentions": [{"id": "m", "entity_id": "e", "quote": "RAG"}],
    "claims": [
        {
            "source": "asset",
            "target": "e",
            "target_mention": "m",
            "predicate": "mentions",
            "quote": "RAG",
        }
    ],
}
GOOD = copy.deepcopy(FIRST)
GOOD["mentions"][0]["prefix"] = "new "
GOOD["claims"][0]["prefix"] = "new "
META = {"graph_schema_revision": "entity-mentions-v1"}


@pytest.mark.parametrize(
    "protocol", ["openai_chat", "openai_responses", "anthropic_messages", "gemini_content"]
)
def test_new_protocol_one_correction_and_replay(protocol):
    http = SequenceHTTP(protocol, values=[FIRST, GOOD])
    audit = []
    r = extract(http, text=TEXT, metadata=META, audit=audit)
    assert len(http.calls) == 2 and r.report["revision"] == "mention-location-correction-v1"
    assert r.mentions[0].start == 13 and replay_report(TEXT, r.report) == r
    assert [a["correction"]["state"] for a in audit] == ["pending", "dispatching", "completed"]


@pytest.mark.parametrize(
    "collection,key,value",
    [
        ("entities", "id", "new"),
        ("entities", "label", "rag"),
        ("mentions", "id", "new"),
        ("mentions", "entity_id", "wrong"),
        ("mentions", "quote", "new RAG"),
        ("claims", "target_mention", "new"),
        ("claims", "target", "new"),
        ("claims", "predicate", "uses_method"),
    ],
)
def test_correction_cannot_change_identity_or_semantics(collection, key, value):
    changed = copy.deepcopy(GOOD)
    changed[collection][0][key] = value
    http = SequenceHTTP(values=[FIRST, changed])
    audit = []
    with pytest.raises(ProviderFailure):
        extract(http, text=TEXT, metadata=META, audit=audit)
    assert len(http.calls) == 2 and audit[-1]["correction"]["state"] == "failed"


@pytest.mark.parametrize(
    "collection,key,value",
    [
        ("mentions", "entity_id", "wrong"),
        ("mentions", "prefix", None),
        ("claims", "predicate", "uses_method"),
        ("claims", "target_mention", "wrong"),
    ],
)
def test_non_location_failure_no_retry(collection, key, value):
    p = copy.deepcopy(FIRST)
    p[collection][0][key] = value
    http = SequenceHTTP(values=[p])
    with pytest.raises(ProviderFailure):
        extract(http, text=TEXT, metadata=META)
    assert len(http.calls) == 1


def test_partial_no_retry():
    p = copy.deepcopy(GOOD)
    p["claims"][0]["target"] = "bad"
    http = SequenceHTTP(values=[p])
    r = extract(http, text=TEXT, metadata=META)
    assert r.report["status"] == "partial" and len(http.calls) == 1


def test_bool_count_tamper_is_not_equal_to_zero():
    from rpb.modules.knowledge.domain.graph_mentions import resolve_mentions
    from rpb.modules.knowledge.domain.graph_partial import ExtractionRejected
    from rpb.modules.knowledge.domain.mention_correction import feedback

    with pytest.raises(ExtractionRejected) as ex:
        resolve_mentions(TEXT, FIRST)
    report = copy.deepcopy(ex.value.report)
    assert feedback(TEXT, report)
    report["accepted_entities"] = False
    assert feedback(TEXT, report) == []


def test_native_prompt_literal_endpoints_and_example_are_valid():
    import json

    from rpb.modules.knowledge.domain.graph_mentions import resolve_mentions
    from rpb.modules.knowledge.domain.mention_prompt import endpoint_instructions

    text = endpoint_instructions()
    assert "EXACT LITERAL STRINGS" in text and "table_id is not an entity declaration" in text
    sample, _ = json.JSONDecoder().raw_decode(text.split("valid output is ", 1)[1])
    result = resolve_mentions("Alpha supports Beta. Alpha is useful.", sample)
    assert len(result.entities) == 2 and len(result.mentions) == 3 and len(result.claims) == 2
    http = SequenceHTTP(values=[GOOD])
    extract(http, text=TEXT, metadata=META)
    assert "EXACT LITERAL STRINGS" in http.calls[0][5]["messages"][0]["content"]
