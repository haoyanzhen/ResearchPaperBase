import copy

import pytest

from rpb.modules.knowledge.domain.graph_mentions import resolve_mentions
from rpb.modules.knowledge.domain.graph_partial import ExtractionRejected


def proposal():
    return {
        "entities": [{"id": "e", "kind": "concept", "label": "RAG"}],
        "mentions": [
            {"id": "m1", "entity_id": "e", "quote": "RAG"},
            {"id": "m2", "entity_id": "e", "quote": "RAG"},
        ],
        "claims": [
            {
                "source": "asset",
                "target": "e",
                "target_mention": "m1",
                "predicate": "mentions",
                "quote": "RAG helps",
            },
            {
                "source": "asset",
                "target": "e",
                "target_mention": "m2",
                "predicate": "mentions",
                "quote": "RAG costs",
            },
        ],
    }


TEXT = "RAG helps. RAG costs."


def test_two_locations_and_id_preservation():
    p = proposal()
    old = copy.deepcopy(p)
    r = resolve_mentions(TEXT, p)
    assert len(r.entities) == 1 and len(r.mentions) == 2 and len(r.claims) == 2
    assert [(m.start, m.end) for m in r.mentions] == [(0, 3), (11, 14)]
    assert p == old and r.report["status"] == "complete"


def test_reused_mention_must_not_drift():
    p = proposal()
    p["mentions"].pop()
    p["claims"][1]["target_mention"] = "m1"
    with pytest.raises(ExtractionRejected) as ex:
        resolve_mentions(TEXT, p)
    assert any(x["reason"] == "conflicting_mention" for x in ex.value.report["rejected"])


def test_homonyms_not_merged():
    p = proposal()
    p["entities"].append({"id": "other", "kind": "concept", "label": "RAG"})
    p["mentions"][1]["entity_id"] = "other"
    p["claims"][1]["target"] = "other"
    r = resolve_mentions(TEXT, p)
    assert len(r.entities) == 2


def test_owner_mismatch_rejects_only_claim():
    p = proposal()
    p["entities"].append({"id": "other", "kind": "concept", "label": "RAG"})
    p["claims"][1]["target"] = "other"
    r = resolve_mentions(TEXT, p)
    assert len(r.claims) == 1 and r.claims[0].target == "e"


@pytest.mark.parametrize("key", ["entities", "mentions"])
def test_duplicate_identity_rejects_whole(key):
    p = proposal()
    p[key].append(copy.deepcopy(p[key][0]))
    with pytest.raises(ValueError, match="duplicate"):
        resolve_mentions(TEXT, p)


@pytest.mark.parametrize("value", [None, False, 0, [], {}])
def test_bad_context_not_repaired(value):
    p = proposal()
    p["mentions"][0]["prefix"] = value
    r = resolve_mentions(TEXT, p)
    assert [m.id for m in r.mentions] == ["m2"]


def test_independent_mention_survives_bad_relation():
    p = proposal()
    p["mentions"][0]["suffix"] = " helps"
    p["claims"][0]["predicate"] = "invented"
    r = resolve_mentions(TEXT, p)
    assert len(r.mentions) == 2 and len(r.claims) == 1


def test_scope_not_overridden_by_quote():
    p = proposal()
    p["mentions"][1]["structure_id"] = "left"
    r = resolve_mentions(TEXT, p, structure_scopes={"left": (0, 3)})
    assert len(r.claims) == 1 and {m.start for m in r.mentions} == {0}


@pytest.mark.parametrize("key,limit", [("entities", 100), ("mentions", 500), ("claims", 200)])
def test_limits(key, limit):
    p = proposal()
    p[key] = [p[key][0]] * (limit + 1)
    with pytest.raises(ValueError, match="limit"):
        resolve_mentions(TEXT, p)


def test_empty_complete():
    r = resolve_mentions("", {"entities": [], "mentions": [], "claims": []})
    assert r.report["status"] == "complete"


def test_quote_cannot_contain_two_candidates():
    p = proposal()
    p["claims"][0]["quote"] = TEXT
    r = resolve_mentions(TEXT, p)
    assert len(r.claims) == 1


def test_invalid_relation_cannot_support_mention():
    p = proposal()
    p["entities"][0]["kind"] = "method"
    with pytest.raises(ExtractionRejected):
        resolve_mentions(TEXT, p)


def test_schema_unknown_rejected():
    p = proposal()
    p["extra"] = 1
    with pytest.raises(ValueError):
        resolve_mentions(TEXT, p)
