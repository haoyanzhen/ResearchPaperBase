"""Archived failed proposal plus explicitly constructed structure selections.

No model call; location/validator acceptance is not semantic quality evidence.
"""

import json
from pathlib import Path

import pytest

from rpb.modules.knowledge.domain.graph_partial import ExtractionRejected, resolve_partial
from rpb.modules.knowledge.domain.graph_validation import validate_extraction
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion, locate_table_quote

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/graph-table-failure.json"


def test_failed_response_still_rejected_without_disambiguation():
    sample = json.loads(FIXTURE.read_text())
    with pytest.raises(ExtractionRejected) as error:
        resolve_partial(sample["failed_text"], sample["proposal"])
    assert error.value.report["accepted_entities"] == error.value.report["accepted_claims"] == 0
    assert len(error.value.report["rejected"]) == 14


def test_single_table_plus_explicit_structure_locates_all_archived_items():
    sample = json.loads(FIXTURE.read_text())
    text, raw = sample["text"], sample["proposal"]
    data = sample["tables"][1]
    table = TableBlock(**{**data, "regions": tuple(TableRegion(**r) for r in data["regions"])})
    ordinary = resolve_partial(text[table.start : table.end], raw)
    assert len(ordinary.entities) == len(ordinary.claims) == 5
    # Human-constructed selections for this diagnostic, not recovered model intent.
    selected = ["table6:caption:8", *[f"table6:row:{i}:model" for i in range(2, 8)]]
    resolved = {"entities": [], "claims": []}
    for index, item in enumerate(raw["entities"]):
        start, end = locate_table_quote(
            text, table, selected[index], item["label"], text_revision="offline-p2-page18-v1"
        )
        resolved["entities"].append({**item, "start": start, "end": end})
    for item in raw["claims"]:
        start, end = locate_table_quote(
            text,
            table,
            selected[item["target"]],
            item["quote"],
            text_revision="offline-p2-page18-v1",
        )
        resolved["claims"].append({**item, "start": start, "end": end})
    entities, claims = validate_extraction(text, resolved)
    assert len(entities) == len(claims) == 7
    assert all(table.start <= e.start < e.end <= table.end for e in entities)
