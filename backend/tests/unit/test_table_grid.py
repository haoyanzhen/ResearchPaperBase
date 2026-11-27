import hashlib
from dataclasses import replace

import pytest
from test_table_structure import Characters

from rpb.modules.knowledge.domain.table_fragments import vector_fragments
from rpb.modules.knowledge.domain.table_grid import CellSpan, HeaderScope, TableGrid
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion, validate_tables


def sample():
    h1 = "Group A\n"
    row1 = "Dataset " + "甲" * 200 + "\n"
    row2 = "乙" * 200 + "\n"
    h2 = "Group B\n"
    row3 = "Other " + "丙" * 200 + "\n"
    text = h1 + row1 + row2 + h2 + row3
    a, b, c, d = len(h1), len(h1 + row1), len(h1 + row1 + row2), len(h1 + row1 + row2 + h2)
    regions = (
        TableRegion("h1", "header", 0, a, "t"),
        TableRegion("r1", "row", a, b, "t"),
        TableRegion("merged", "cell", a, a + 7, "r1"),
        TableRegion("v1", "cell", a + 8, b - 1, "r1"),
        TableRegion("r2", "row", b, c, "t"),
        TableRegion("v2", "cell", b, c - 1, "r2"),
        TableRegion("h2", "header", c, d, "t"),
        TableRegion("r3", "row", d, len(text), "t"),
        TableRegion("other", "cell", d, d + 5, "r3"),
        TableRegion("v3", "cell", d + 6, len(text) - 1, "r3"),
    )
    grid = TableGrid(
        ("r1", "r2", "r3"),
        2,
        (
            CellSpan("merged", 0, 0, 2, 1),
            CellSpan("v1", 0, 1),
            CellSpan("v2", 1, 1),
            CellSpan("other", 2, 0),
            CellSpan("v3", 2, 1),
        ),
        (
            HeaderScope("h1", 0, 2, 0, 2),
            HeaderScope("merged", 0, 2, 1, 2),
            HeaderScope("h2", 2, 3, 0, 2),
        ),
    )
    return text, TableBlock(
        "t",
        0,
        len(text),
        hashlib.sha256(text.encode()).hexdigest(),
        regions,
        text_revision="v",
        grid=grid,
    )


def test_merged_source_once_scoped_headers_do_not_leak_between_groups():
    text, table = sample()
    parts = vector_fragments(text, Characters(), table, text_revision="v")
    assert "".join(text[p.start : p.end] for p in parts) == text
    by_id = {p.structure_id: p for p in parts}
    assert by_id["r2"].header_ids == ("h1", "merged")
    assert by_id["r2"].shared_cell_ids == ("merged",)
    assert by_id["r3"].header_ids == ("h2",)
    assert by_id["r3"].shared_cell_ids == ()
    assert "Dataset" not in text[by_id["r2"].start : by_id["r2"].end]
    assert sum(text[p.start : p.end].count("Dataset") for p in parts) == 1


@pytest.mark.parametrize(
    "defect",
    [
        "zero_span",
        "outside",
        "overlap",
        "duplicate",
        "missing_cell",
        "unknown_header",
        "header_leak",
        "unknown_slot",
        "duplicate_blank",
        "blank_overlap",
        "row_order",
        "missing_header_scope",
        "boolean_span",
        "foreign_cell",
        "source_gap",
    ],
)
def test_invalid_span_scope_or_unclassified_slots_reject_entire_table(defect):
    text, table = sample()
    g = table.grid
    cells = list(g.cells)
    headers = list(g.headers)
    if defect == "zero_span":
        cells[0] = replace(cells[0], row_span=0)
    elif defect == "outside":
        cells[0] = replace(cells[0], row_span=4)
    elif defect == "overlap":
        cells[1] = replace(cells[1], column=0)
    elif defect == "duplicate":
        cells.append(cells[0])
    elif defect == "missing_cell":
        cells.pop()
    elif defect == "unknown_header":
        headers[0] = replace(headers[0], header_id="foreign")
    elif defect == "header_leak":
        headers[1] = replace(headers[1], row_end=3)
    elif defect == "unknown_slot":
        g = replace(g, column_count=3)
    elif defect == "duplicate_blank":
        g = replace(g, column_count=3, blank_slots=((0, 2), (0, 2)))
    elif defect == "blank_overlap":
        g = replace(g, blank_slots=((0, 0),))
    elif defect == "row_order":
        g = replace(g, row_ids=("r2", "r1", "r3"))
    elif defect == "missing_header_scope":
        headers.pop()
    elif defect == "boolean_span":
        cells[0] = replace(cells[0], row_span=True)
    elif defect == "foreign_cell":
        cells[0] = replace(cells[0], cell_id="foreign")
    else:
        table = replace(
            table,
            regions=tuple(
                replace(r, start=r.start + 1) if r.id == "v1" else r for r in table.regions
            ),
        )
    table = replace(table, grid=replace(g, cells=tuple(cells), headers=tuple(headers)))
    with pytest.raises(ValueError):
        vector_fragments(text, Characters(), table, text_revision="v")


def test_explicit_blank_slots_have_no_fabricated_source_text():
    text, table = sample()
    table = replace(
        table, grid=replace(table.grid, column_count=3, blank_slots=((0, 2), (1, 2), (2, 2)))
    )
    validate_tables(text, (table,), text_revision="v")
    assert (
        "".join(
            text[p.start : p.end]
            for p in vector_fragments(text, Characters(), table, text_revision="v")
        )
        == text
    )


def test_column_span_and_combined_span_are_rectangles_not_duplicate_sources():
    text = "H\nMerged\n"
    regions = (
        TableRegion("h", "header", 0, 2, "t"),
        TableRegion("r", "row", 2, len(text), "t"),
        TableRegion("c", "cell", 2, len(text) - 1, "r"),
    )
    table = TableBlock(
        "t",
        0,
        len(text),
        hashlib.sha256(text.encode()).hexdigest(),
        regions,
        text_revision="v",
        grid=TableGrid(("r",), 3, (CellSpan("c", 0, 0, 1, 3),), (HeaderScope("h", 0, 1, 0, 3),)),
    )
    part = vector_fragments(text, Characters(), table, text_revision="v")[0]
    assert part.shared_cell_ids == ("c",) and part.header_ids == ("h",)


def real_p4():
    import json
    from pathlib import Path

    data = json.loads((Path(__file__).parents[1] / "fixtures/table-spans-p4.json").read_text())
    raw = data["table"]
    g = raw["grid"]
    grid = TableGrid(
        tuple(g["row_ids"]),
        g["column_count"],
        tuple(CellSpan(**c) for c in g["cells"]),
        tuple(HeaderScope(**h) for h in g["headers"]),
        tuple(tuple(s) for s in g["blank_slots"]),
    )
    return data["text"], TableBlock(
        **{**raw, "regions": tuple(TableRegion(**r) for r in raw["regions"]), "grid": grid}
    )


def test_p4_real_group_headers_and_six_row_labels_are_not_copied():
    text, table = real_p4()
    parts = vector_fragments(text, Characters(), table, text_revision=table.text_revision)
    assert "".join(text[p.start : p.end] for p in parts) == text[table.start : table.end]
    by_id = {p.structure_id: p for p in parts}
    assert len(table.grid.row_ids) == 36
    assert set(by_id["r13"].header_ids) == {
        "h2",
        "h1-dataset",
        "g2-label",
        "column-dataset",
        "column-prompt",
    }
    assert set(by_id["r25"].header_ids) == {
        "h4",
        "h4-dataset",
        "g4-label",
        "column-dataset",
        "column-prompt",
    }
    assert by_id["r13"].shared_cell_ids == ("g2-label",)
    assert "3-hop" not in text[by_id["r13"].start : by_id["r13"].end]
    assert "Hotpot" not in text[by_id["r1"].start : by_id["r1"].end]
    assert all(
        len([c for c in table.grid.cells if c.row <= r < c.row + c.row_span and c.column == 0]) == 1
        for r in range(36)
    )


def test_grid_cap_and_invalid_blank_coordinates_fail_closed():
    text, table = sample()
    for grid in [
        replace(table.grid, column_count=100_001),
        replace(table.grid, column_count=3, blank_slots=((True, 2),)),
        replace(table.grid, column_count=3, blank_slots=((3, 2),)),
    ]:
        with pytest.raises(ValueError):
            validate_tables(text, (replace(table, grid=grid),), text_revision="v")


def test_combined_span_reference_does_not_leak_another_rows_header():
    text = "H0\nJoined " + "a" * 250 + "\nH1\n" + "b" * 250 + "\n"
    first = text.index("Joined")
    value = text.index("a")
    h1 = text.index("H1")
    second = h1 + 3
    regions = (
        TableRegion("h0", "header", 0, first, "t"),
        TableRegion("r0", "row", first, h1, "t"),
        TableRegion("joined", "cell", first, first + 6, "r0"),
        TableRegion("a", "cell", value, h1 - 1, "r0"),
        TableRegion("h1", "header", h1, second, "t"),
        TableRegion("r1", "row", second, len(text), "t"),
        TableRegion("b", "cell", second, len(text) - 1, "r1"),
    )
    table = TableBlock(
        "t",
        0,
        len(text),
        hashlib.sha256(text.encode()).hexdigest(),
        regions,
        text_revision="v",
        grid=TableGrid(
            ("r0", "r1"),
            3,
            (CellSpan("joined", 0, 0, 2, 2), CellSpan("a", 0, 2), CellSpan("b", 1, 2)),
            (HeaderScope("h0", 0, 1, 0, 3), HeaderScope("h1", 1, 2, 0, 3)),
        ),
    )
    parts = vector_fragments(text, Characters(), table, text_revision="v")
    second_part = next(p for p in parts if p.structure_id == "r1")
    assert second_part.shared_cell_ids == ("joined",)
    assert second_part.header_ids == ("h1",)
    assert next(p for p in parts if p.structure_id == "r0").header_ids == ("h0", "h1")
    assert "".join(text[p.start : p.end] for p in parts) == text


def test_column_scope_is_respected_after_long_row_splits_into_cells():
    text = "Header A\nHeader B\n" + "a" * 250 + " " + "b" * 250
    start = len("Header A\nHeader B\n")
    split = start + 251
    regions = (
        TableRegion("ha", "header", 0, 9, "t"),
        TableRegion("hb", "header", 9, start, "t"),
        TableRegion("r", "row", start, len(text), "t"),
        TableRegion("a", "cell", start, split - 1, "r"),
        TableRegion("b", "cell", split, len(text), "r"),
    )
    table = TableBlock(
        "t",
        0,
        len(text),
        hashlib.sha256(text.encode()).hexdigest(),
        regions,
        text_revision="v",
        grid=TableGrid(
            ("r",),
            2,
            (CellSpan("a", 0, 0), CellSpan("b", 0, 1)),
            (HeaderScope("ha", 0, 1, 0, 1), HeaderScope("hb", 0, 1, 1, 2)),
        ),
    )
    parts = {
        p.structure_id: p for p in vector_fragments(text, Characters(), table, text_revision="v")
    }
    assert parts["a"].header_ids == ("ha",)
    assert parts["b"].header_ids == ("hb",)


@pytest.mark.parametrize(
    "defect",
    [
        "owner_outside",
        "zero_column_span",
        "column_outside",
        "header_column_outside",
        "header_boolean",
        "duplicate_scope",
    ],
)
def test_invalid_applicability_and_span_boundaries(defect):
    text, table = sample()
    g = table.grid
    cells = list(g.cells)
    headers = list(g.headers)
    if defect == "owner_outside":
        cells[0] = replace(cells[0], row=1, row_span=1)
    elif defect == "zero_column_span":
        cells[0] = replace(cells[0], column_span=0)
    elif defect == "column_outside":
        cells[0] = replace(cells[0], column=2)
    elif defect == "header_column_outside":
        headers[0] = replace(headers[0], column_end=3)
    elif defect == "header_boolean":
        headers[0] = replace(headers[0], row_start=False)
    else:
        headers.append(headers[0])
    with pytest.raises(ValueError):
        validate_tables(
            text,
            (replace(table, grid=replace(g, cells=tuple(cells), headers=tuple(headers))),),
            text_revision="v",
        )


def test_reference_order_is_stable_when_declaration_order_changes():
    text, table = sample()
    g = table.grid
    reordered = replace(
        table, grid=replace(g, cells=tuple(reversed(g.cells)), headers=tuple(reversed(g.headers)))
    )
    assert vector_fragments(text, Characters(), table, text_revision="v") == vector_fragments(
        text, Characters(), reordered, text_revision="v"
    )


def test_middle_source_owner_still_references_full_logical_cell_span():
    text = "H0\n" + "a" * 200 + "\nH1\nMerged " + "b" * 200 + "\nH2\n" + "c" * 200
    a = text.index("a")
    h1 = text.index("H1")
    merged = text.index("Merged")
    b = merged + 7
    h2 = text.index("H2")
    c = h2 + 3
    regions = (
        TableRegion("h0", "header", 0, a, "t"),
        TableRegion("r0", "row", a, h1, "t"),
        TableRegion("a", "cell", a, h1 - 1, "r0"),
        TableRegion("h1", "header", h1, merged, "t"),
        TableRegion("r1", "row", merged, h2, "t"),
        TableRegion("m", "cell", merged, merged + 6, "r1"),
        TableRegion("b", "cell", b, h2 - 1, "r1"),
        TableRegion("h2", "header", h2, c, "t"),
        TableRegion("r2", "row", c, len(text), "t"),
        TableRegion("c", "cell", c, len(text), "r2"),
    )
    grid = TableGrid(
        ("r0", "r1", "r2"),
        2,
        (CellSpan("m", 0, 0, 3), CellSpan("a", 0, 1), CellSpan("b", 1, 1), CellSpan("c", 2, 1)),
        tuple(HeaderScope("h" + str(i), i, i + 1, 0, 2) for i in range(3)),
    )
    table = TableBlock(
        "t",
        0,
        len(text),
        hashlib.sha256(text.encode()).hexdigest(),
        regions,
        text_revision="v",
        grid=grid,
    )
    parts = {
        p.structure_id: p for p in vector_fragments(text, Characters(), table, text_revision="v")
    }
    assert parts["r1"].header_ids == ("h0", "h1", "h2")
    assert parts["r0"].header_ids == ("h0",)
    assert parts["r2"].header_ids == ("h2",)
