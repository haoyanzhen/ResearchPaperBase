import json
from dataclasses import replace
from pathlib import Path

import pytest

from rpb.modules.knowledge.domain.table_grid import (
    CellSpan,
    HeaderScope,
    TableGrid,
    fragment_references,
)
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion, validate_tables


def atomic_p4():
    data = json.loads((Path(__file__).parents[1] / "fixtures/table-headers-p4.json").read_text())
    raw = data["table"]
    g = raw["grid"]
    return data["text"], TableBlock(
        **{
            **raw,
            "regions": tuple(TableRegion(**r) for r in raw["regions"]),
            "grid": TableGrid(
                tuple(g["row_ids"]),
                g["column_count"],
                tuple(CellSpan(**c) for c in g["cells"]),
                tuple(HeaderScope(**h) for h in g["headers"]),
                tuple(tuple(x) for x in g["blank_slots"]),
            ),
        }
    )


def test_atomic_header_targets_column_without_wide_parent_scope():
    text, table = atomic_p4()
    validate_tables(text, (table,), text_revision=table.text_revision)
    regions = {r.id: r for r in table.regions}
    cell = next(c for c in table.grid.cells if c.row == 13 and c.column == 2)
    r = regions[cell.cell_id]
    headers, shared = fragment_references(table, r.start, r.end)
    assert "h2-c2" in headers
    assert "h2-c3" not in headers and "h2" not in headers
    assert "h1-c2" not in headers and "h3-c2" not in headers
    assert "h1-dataset" in headers and "h4-dataset" not in headers
    assert shared == ("g2-label",)
    assert text[regions["h2-c2"].start : regions["h2-c2"].end] == "1, 2, 3"
    # The full original parent remains accessible through the logical table.
    assert text[regions["h2"].start : regions["h2"].end].startswith("1, 2, 3 5, 6, 7")


@pytest.mark.parametrize("defect", ["missing_scope", "missing_cell", "extra_source_gap"])
def test_compound_header_requires_complete_scoped_children(defect):
    text, table = atomic_p4()
    if defect == "missing_scope":
        table = replace(
            table,
            grid=replace(
                table.grid, headers=tuple(h for h in table.grid.headers if h.header_id != "h2-c2")
            ),
        )
    elif defect == "missing_cell":
        table = replace(
            table,
            regions=tuple(r for r in table.regions if r.id != "h2-c2"),
            grid=replace(
                table.grid, headers=tuple(h for h in table.grid.headers if h.header_id != "h2-c2")
            ),
        )
    else:
        table = replace(
            table,
            regions=tuple(
                replace(r, start=r.start + 1) if r.id == "h2-c2" else r for r in table.regions
            ),
        )
    with pytest.raises(ValueError):
        validate_tables(text, (table,), text_revision=table.text_revision)


def test_missing_numeric_heading_stays_absent_not_invented():
    text, table = atomic_p4()
    validate_tables(text, (table,), text_revision=table.text_revision)
    assert "h2-c10" not in {r.id for r in table.regions}
    region_ids = {r.id for r in table.regions}
    assert all(h.header_id in region_ids for h in table.grid.headers)
    assert len([h for h in table.grid.headers if h.header_id.startswith("h2-c")]) == 8
