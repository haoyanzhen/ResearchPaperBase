import pytest

from rpb.modules.knowledge.domain.layout_mapping import map_grid


def test_duplicate_cells_resolve_only_in_unique_complete_grid_with_exact_offsets():
    text = "Before\nModel Score\nA 1\nA 2\nAfter"
    result = map_grid(
        text, [["Model", "Score"], ["A", "1"], ["A", "2"]], start=7, end=len(text) - 5
    )
    assert result["status"] == "mapped"
    assert [text[c["start"] : c["end"]] for c in result["cells"]] == [
        "Model",
        "Score",
        "A",
        "1",
        "A",
        "2",
    ]
    assert text[result["start"] : result["end"]] == "Model Score\nA 1\nA 2"


def test_whitespace_alignment_never_changes_original_quote():
    text = "前文\n😀é\n甲 乙\n尾"
    result = map_grid(text, [["😀é", "甲\n乙"]], start=3, end=len(text) - 2)
    assert result["status"] == "mapped"
    assert text[result["cells"][1]["start"] : result["cells"][1]["end"]] == "甲 乙"


@pytest.mark.parametrize(
    "text,grid,reason",
    [
        ("A1 A1", [["A", "1"]], "ambiguous_canonical_range"),
        ("AB", [["B", "A"]], "character_or_reading_order_mismatch"),
        ("1.0", [["1.00"]], "character_or_reading_order_mismatch"),
        ("ﬁ", [["fi"]], "character_or_reading_order_mismatch"),
        ("abc", [[None, " "]], "empty_grid"),
    ],
)
def test_ambiguity_reorder_and_character_repairs_are_rejected(text, grid, reason):
    assert map_grid(text, grid, start=0, end=len(text)) == {
        "status": "unmapped",
        "reason": reason,
        "cells": [],
    }


def test_page_scoping_cannot_match_another_page():
    result = map_grid("A1\nB2", [["A", "1"]], start=3, end=5)
    assert result["status"] == "unmapped"


@pytest.mark.parametrize("start,end", [(-1, 2), (0, 4), (2, 1), (0.5, 2), (False, 2)])
def test_bad_source_range(start, end):
    with pytest.raises(ValueError):
        map_grid("abc", [["a"]], start=start, end=end)
