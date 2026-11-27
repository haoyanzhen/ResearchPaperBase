"""Literal endpoint constants and examples; no relaxation of graph semantics."""

import json

PROMPT_REVISION = "single-slice-mentions-prompt-v3"


def endpoint_instructions(*, mentions_all_kinds=False) -> str:
    example = {
        "entities": [
            {"id": "e1", "kind": "concept", "label": "Alpha"},
            {"id": "e2", "kind": "concept", "label": "Beta"},
        ],
        "mentions": [
            {"id": "m1", "entity_id": "e1", "quote": "Alpha", "suffix": " supports Beta."},
            {"id": "m2", "entity_id": "e2", "quote": "Beta"},
            {"id": "m3", "entity_id": "e1", "quote": "Alpha", "suffix": " is useful."},
        ],
        "claims": [
            {
                "source": "e1",
                "target": "e2",
                "source_mention": "m1",
                "target_mention": "m2",
                "predicate": "related_to",
                "quote": "Alpha supports Beta.",
            },
            {
                "source": "chunk",
                "target": "e1",
                "target_mention": "m3",
                "predicate": "mentions",
                "quote": "Alpha is useful.",
            },
        ],
    }
    result = (
        'CRITICAL: source="asset" and source="chunk" are EXACT LITERAL STRINGS. '
        "Never replace them with a paper title, asset ID, chunk ID, table_id or structure_id. "
        "All other source values and EVERY target value MUST reference an id explicitly "
        "declared in entities. A table_id is not an entity declaration. "
        "Use e1/e2 for entity IDs and m1/m2 for mention IDs to keep their namespaces clear. "
        "Check the predicate matrix BEFORE emitting a claim: "
        'mentions: literal "asset" or "chunk" -> concept/keyword entity; '
        'uses_method: literal "asset" ONLY -> method entity; '
        'uses_dataset: literal "asset" ONLY -> dataset entity; '
        "related_to: declared entity ID -> declared entity ID, BOTH concept/method/dataset. "
        "NEVER emit chunk->related_to, asset->related_to, chunk->uses_method, "
        "chunk->uses_dataset, or mentions->method/dataset. "
        "Do not relabel an entity or invent a usage statement just to fit this matrix; "
        "omit a relation when its actual meaning does not fit. "
        "A bare mention of a method does not prove the document uses it. "
        "FORMAT EXAMPLE ONLY (not source facts): for the separate example text "
        '"Alpha supports Beta. Alpha is useful." the valid output is '
        + json.dumps(example, ensure_ascii=False)
        + ". Do not copy example entities into the actual source. "
    )

    if mentions_all_kinds:
        result = result.replace("concept/keyword entity", "concept/keyword/method/dataset entity")
        result = result.replace(
            "chunk->uses_dataset, or mentions->method/dataset.", "chunk->uses_dataset."
        )
        result += (
            "mentions states only occurrence, never usage, endorsement or effectiveness. "
            "Keep uses_method/uses_dataset separate and require explicit usage evidence. "
        )
    return result
