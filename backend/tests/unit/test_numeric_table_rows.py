from collections import Counter

import pytest

from rpb.modules.knowledge.domain.layout_mapping import map_grid
from rpb.modules.knowledge.domain.numeric_table_rows import propose_numeric_rows


def test_numeric_blocks_preserve_every_character_and_share_label_once():
    original = [["Dataset", "Prompt", "A", "B"], ["Shared", "one\ntwo", "10%\n20%", "30%\n40%"]]
    result = propose_numeric_rows(original)
    assert result["rows"] == [
        ["Dataset", "Prompt", "A", "B"],
        ["Shared", "one", "10%", "30%"],
        [None, "two", "20%", "40%"],
    ]
    assert result["status"] == "pending"
    assert result["placements"][4] == dict(
        source_row=1, source_column=0, source_line=0, row=1, column=0, row_span=2, column_span=1
    )
    assert original[1][0] == "Shared" and original[1][1] == "one\ntwo"
    source = Counter(c for row in original for cell in row for c in (cell or "") if not c.isspace())
    output = Counter(
        c for row in result["rows"] for cell in row for c in (cell or "") if not c.isspace()
    )
    assert output == source
    canonical = "Dataset Prompt A B\nShared one 10% 30%\ntwo 20% 40%"
    mapping = map_grid(canonical, result["rows"], start=0, end=len(canonical))
    assert mapping["status"] == "mapped"


def test_wrapped_prose_and_inconsistent_counts_are_not_silently_split():
    assert propose_numeric_rows([["label", "first\nsecond", "other\nwords"]]) is None
    assert propose_numeric_rows([["label", "1\n2", "3\n4\n5"]]) is None
    assert propose_numeric_rows([["x\ny\nz", "1\n2", "3\n4"]]) is None


def test_source_canonical_reading_order_still_must_match_exactly():
    result = propose_numeric_rows([["label", "1\n2", "3\n4"]])
    text = "label 1 2 3 4"
    assert map_grid(text, result["rows"], start=0, end=len(text))["status"] == "unmapped"


def test_each_line_has_original_layout_coordinates_for_replay():
    result = propose_numeric_rows([["L", "1\n2", "3\n4"]])
    assert {(p["source_column"], p["source_line"]) for p in result["placements"]} == {
        (0, 0),
        (1, 0),
        (1, 1),
        (2, 0),
        (2, 1),
    }
    assert len([p for p in result["placements"] if p["row_span"] == 2]) == 1


def test_expanded_slot_limit_fails_without_partial_proposal():
    with pytest.raises(ValueError, match="slot limit"):
        propose_numeric_rows([["label", "1\n" * 40_000, "2\n" * 40_000]])
