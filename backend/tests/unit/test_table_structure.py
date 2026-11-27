"""Verified structure is a scope constraint, never model-generated evidence."""

import hashlib
from dataclasses import replace

import pytest

from rpb.modules.knowledge.domain.chunking import ChunkingError, split_text
from rpb.modules.knowledge.domain.table_structure import (
    TableBlock,
    TableRegion,
    locate_table_quote,
    split_table_text,
    validate_tables,
)


class Characters:
    def offsets(self, text):
        return [(i, i + 1) for i in range(len(text))]

    def passage_length(self, text):
        return len(text) + 4


def sample():
    text = "Before\nTable 6\nModel Score\nClaude-1.3 60%\nClaude-1.3 (100K) 61%\nNote\nAfter"
    start, end = text.index("Table"), text.index("After")
    row1, row2 = text.index("Claude"), text.index("Claude", text.index("Claude") + 1)
    table = TableBlock(
        "table6",
        start,
        end,
        hashlib.sha256(text.encode()).hexdigest(),
        (
            TableRegion("row1", "row", row1, row2, "table6"),
            TableRegion("cell1", "cell", row1, row1 + 10, "row1"),
            TableRegion("row2", "row", row2, text.index("\nNote"), "table6"),
        ),
        text_revision="rev1",
    )
    return text, table


def test_independent_table_preserves_caption_notes_source_and_prose():
    text, table = sample()
    pieces = split_table_text(text, Characters(), (table,), text_revision="rev1")
    assert [(p.start, p.end) for p in pieces] == [
        (0, table.start),
        (table.start, table.end),
        (table.end, len(text)),
    ]
    assert "".join(text[p.start : p.end] for p in pieces) == text
    assert "Note" in text[pieces[1].start : pieces[1].end]
    assert split_table_text(text, Characters(), (), text_revision="rev1") == split_text(
        text, Characters()
    )


def test_structure_narrows_before_conditional_context_and_returns_original_offsets():
    text, table = sample()
    expected = (text.index("Claude"), text.index("Claude") + 10)
    assert (
        locate_table_quote(text, table, "cell1", "Claude-1.3", "wrong", text_revision="rev1")
        == expected
    )
    assert locate_table_quote(text, table, "row1", "Claude-1.3", text_revision="rev1") == expected
    with pytest.raises(ValueError):
        locate_table_quote(text, table, "table6", "Claude-1.3", text_revision="rev1")
    second = text.index("Claude", expected[0] + 1)
    assert locate_table_quote(
        text, table, "table6", "Claude-1.3", suffix=" (100K)", text_revision="rev1"
    ) == (
        second,
        second + 10,
    )


@pytest.mark.parametrize(
    "locator,quote,prefix",
    [
        ("unknown", "Claude-1.3", ""),
        ("row1", "After", ""),
        ("cell1", "Model", ""),
        ("table6", "Claude-1.3", "Before\n"),
    ],
)
def test_unknown_cross_scope_or_nonadjacent_locators_reject(locator, quote, prefix):
    text, table = sample()
    with pytest.raises(ValueError):
        locate_table_quote(text, table, locator, quote, prefix, text_revision="rev1")


@pytest.mark.parametrize(
    "change",
    [
        {"source_digest": "0" * 64},
        {"start": -1},
        {"end": 10000},
        {"start": True},
        {"regions": (TableRegion("bad", "cell", 10, 14, "unknown"),)},
        {"regions": (TableRegion("bad", "row", 0, 4, "table6"),)},
        {"regions": (TableRegion("table6", "row", 10, 14, "table6"),)},
    ],
)
def test_invalid_or_stale_structure_rejected(change):
    text, table = sample()
    with pytest.raises(ValueError):
        split_table_text(text, Characters(), (replace(table, **change),), text_revision="rev1")


def test_overlapping_tables_and_cells_are_rejected():
    text, table = sample()
    with pytest.raises(ValueError):
        validate_tables(text, (table, replace(table, id="table7")), text_revision="rev1")
    cell = table.regions[1]
    with pytest.raises(ValueError):
        validate_tables(
            text,
            (replace(table, regions=table.regions + (replace(cell, id="duplicate"),)),),
            text_revision="rev1",
        )


@pytest.mark.parametrize("size,accepted", [(384, True), (385, False)])
def test_whole_table_capacity_never_truncates_or_falls_back(size, accepted):
    text = "x" * size
    table = TableBlock(
        "table", 0, size, hashlib.sha256(text.encode()).hexdigest(), text_revision="rev1"
    )
    if accepted:
        assert split_table_text(text, Characters(), (table,), text_revision="rev1")[0].end == size
    else:
        with pytest.raises(ChunkingError, match="use associated table fragments"):
            split_table_text(text, Characters(), (table,), text_revision="rev1")


def test_prefix_and_special_token_limit_still_enforced():
    class Overhead(Characters):
        def passage_length(self, text):
            return 513

    text = "x"
    table = TableBlock(
        "table", 0, 1, hashlib.sha256(text.encode()).hexdigest(), text_revision="rev1"
    )
    with pytest.raises(ChunkingError):
        split_table_text(text, Overhead(), (table,), text_revision="rev1")


@pytest.mark.parametrize("revision", ["rev2", "", None])
def test_same_text_under_different_or_missing_revision_cannot_reuse_structure(revision):
    text, table = sample()
    with pytest.raises(ValueError):
        split_table_text(text, Characters(), (table,), text_revision=revision)
    with pytest.raises(ValueError):
        locate_table_quote(text, table, "cell1", "Claude-1.3", text_revision=revision)
