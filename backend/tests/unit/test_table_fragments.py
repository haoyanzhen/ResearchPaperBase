"""Approved table identity, lossless row/paragraph fragments and fail-closed limits."""

import hashlib
from dataclasses import replace

import pytest
from test_table_structure import Characters

from rpb.modules.knowledge.domain.chunking import ChunkingError
from rpb.modules.knowledge.domain.table_fragments import vector_fragments
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion, locate_table_quote


def sample():
    header = "Model Score\n"
    row = "First model " + "甲" * 250 + "\n"
    label = "Second model\n"
    paragraphs = ["😀é" * 60 + "\n", "界" * 250 + "\n"]
    text = header + row + label + "".join(paragraphs) + "Note\n"
    h, r, c = len(header), len(header + row), len(header + row + label)
    end = len(text) - len("Note\n")
    regions = (
        TableRegion("h", "header", 0, h, "t"),
        TableRegion("r1", "row", h, r, "t"),
        TableRegion("r2", "row", r, end, "t"),
        TableRegion("label", "cell", r, c, "r2"),
        TableRegion("c", "cell", c, end, "r2"),
        TableRegion("p1", "paragraph", c, c + len(paragraphs[0]), "c"),
        TableRegion("p2", "paragraph", c + len(paragraphs[0]), end, "c"),
        TableRegion("note", "note", end, len(text), "t"),
    )
    return text, TableBlock(
        "t", 0, len(text), hashlib.sha256(text.encode()).hexdigest(), regions, text_revision="v1"
    )


def test_rows_first_long_cells_by_paragraph_with_full_original_coverage():
    text, table = sample()
    pieces = vector_fragments(text, Characters(), table, text_revision="v1")
    assert [p.structure_id for p in pieces] == ["h", "r1", "label", "p1", "p2", "note"]
    assert "".join(text[p.start : p.end] for p in pieces) == text
    assert all(
        p.table_id == "t"
        and p.header_ids == ("h",)
        and p.source_digest == table.source_digest
        and p.text_revision == "v1"
        for p in pieces
    )
    assert all(Characters().passage_length(text[p.start : p.end]) <= 512 for p in pieces)
    assert all(p.end - p.start <= 384 for p in pieces)
    assert pieces == vector_fragments(text, Characters(), table, text_revision="v1")
    quote = "Second model"
    assert locate_table_quote(text, table, "label", quote, text_revision="v1") == (
        text.index(quote),
        text.index(quote) + len(quote),
    )


@pytest.mark.parametrize("length,expected", [(384, True), (385, False)])
def test_whole_table_target_limit(length, expected):
    text = "a" * length
    table = TableBlock(
        "t", 0, len(text), hashlib.sha256(text.encode()).hexdigest(), text_revision="v"
    )
    if expected:
        assert len(vector_fragments(text, Characters(), table, text_revision="v")) == 1
    else:
        with pytest.raises(ChunkingError):
            vector_fragments(text, Characters(), table, text_revision="v")


@pytest.mark.parametrize(
    "defect",
    [
        "revision",
        "digest",
        "paragraph_parent",
        "overlap",
        "missing_paragraph",
        "unclassified_gap",
        "oversize_paragraph",
    ],
)
def test_invalid_or_incomplete_structure_never_returns_partial_plan(defect):
    text, table = sample()
    regions = list(table.regions)
    if defect == "revision":
        table = replace(table, text_revision="stale")
    elif defect == "digest":
        table = replace(table, source_digest="wrong")
    elif defect == "paragraph_parent":
        regions[5] = replace(regions[5], parent_id="r2")
    elif defect == "overlap":
        regions[6] = replace(regions[6], start=regions[5].start)
    elif defect == "missing_paragraph":
        regions.pop(5)
    elif defect == "unclassified_gap":
        regions[1] = replace(regions[1], end=regions[1].end - 5)
    elif defect == "oversize_paragraph":
        regions[5] = replace(regions[5], end=regions[6].end)
        regions.pop(6)
    table = replace(table, regions=tuple(regions))
    with pytest.raises((ValueError, ChunkingError)):
        vector_fragments(text, Characters(), table, text_revision="v1")


@pytest.mark.parametrize("mode", ["empty", "bad_offsets", "prefix_overflow"])
def test_actual_encoder_budget_and_tokenizer_failures_are_not_truncated(mode):
    class Broken(Characters):
        def offsets(self, text):
            return (
                []
                if mode == "empty"
                else [(0, len(text) + 1)]
                if mode == "bad_offsets"
                else super().offsets(text)
            )

        def passage_length(self, text):
            return 513 if mode == "prefix_overflow" else super().passage_length(text)

    text, table = sample()
    with pytest.raises(ChunkingError):
        vector_fragments(text, Broken(), table, text_revision="v1")


def test_verified_real_fixture_is_bound_to_page_and_original_document():
    import json
    from pathlib import Path

    from rpb.modules.knowledge.domain.table_structure import validate_tables

    fixture = json.loads((Path(__file__).parents[1] / "fixtures/large-table-p1.json").read_text())
    table = TableBlock(
        **{
            **fixture["table"],
            "regions": tuple(TableRegion(**r) for r in fixture["table"]["regions"]),
        }
    )
    validate_tables(fixture["text"], (table,), text_revision=fixture["text_revision"])
    assert fixture["document_start"] + table.start == 64488
    assert fixture["document_start"] + table.end == 69305
    assert fixture["text"][table.start : table.end].startswith("Table 5:")
    assert len([r for r in table.regions if r.kind == "paragraph"]) == 4


def test_whitespace_between_regions_is_retained_without_synthetic_header_text():
    text, table = sample()
    # Remove only the trailing newline from declared row; it remains a separator.
    regions = tuple(replace(r, end=r.end - 1) if r.id == "r1" else r for r in table.regions)
    table = replace(table, regions=regions)
    parts = vector_fragments(text, Characters(), table, text_revision="v1")
    assert "".join(text[p.start : p.end] for p in parts) == text
    assert sum(text[p.start : p.end].count("Model Score") for p in parts) == 1


def test_passage_limit_512_is_inclusive_and_513_rejected():
    class Prefix(Characters):
        def passage_length(self, text):
            return len(text) + 500

    for length in (12, 13):
        text = "甲" * length
        table = TableBlock(
            "t", 0, length, hashlib.sha256(text.encode()).hexdigest(), text_revision="v"
        )
        if length == 12:
            assert len(vector_fragments(text, Prefix(), table, text_revision="v")) == 1
        else:
            with pytest.raises(ChunkingError):
                vector_fragments(text, Prefix(), table, text_revision="v")


def test_long_header_keeps_header_reference_when_its_cells_are_split():
    text = "甲" * 300 + "乙" * 300
    table = TableBlock(
        "t",
        0,
        len(text),
        hashlib.sha256(text.encode()).hexdigest(),
        (
            TableRegion("h", "header", 0, 600, "t"),
            TableRegion("h1", "cell", 0, 300, "h"),
            TableRegion("h2", "cell", 300, 600, "h"),
        ),
        text_revision="v",
    )
    parts = vector_fragments(text, Characters(), table, text_revision="v")
    assert [p.structure_id for p in parts] == ["h1", "h2"]
    assert all(p.header_ids == ("h",) for p in parts)
    assert "".join(text[p.start : p.end] for p in parts) == text
