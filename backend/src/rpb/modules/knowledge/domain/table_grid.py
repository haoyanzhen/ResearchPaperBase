"""Logical cell spans and explicit header scopes, independent of source ownership."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rpb.modules.knowledge.domain.table_structure import TableBlock


@dataclass(frozen=True)
class CellSpan:
    cell_id: str
    row: int
    column: int
    row_span: int = 1
    column_span: int = 1


@dataclass(frozen=True)
class HeaderScope:
    header_id: str
    row_start: int
    row_end: int
    column_start: int
    column_end: int


@dataclass(frozen=True)
class TableGrid:
    row_ids: tuple[str, ...]
    column_count: int
    cells: tuple[CellSpan, ...]
    headers: tuple[HeaderScope, ...]
    blank_slots: tuple[tuple[int, int], ...] = ()


def validate_grid(table: TableBlock, text: str) -> None:
    grid = table.grid
    if grid is None:
        return
    rows = grid.row_ids
    regions = {r.id: r for r in table.regions}
    if (
        not rows
        or len(set(rows)) != len(rows)
        or set(rows) != {r.id for r in table.regions if r.kind == "row"}
        or type(grid.column_count) is not int
        or grid.column_count <= 0
        or len(rows) * grid.column_count > 100_000
    ):
        raise ValueError("invalid logical table grid")
    if list(rows) != sorted(rows, key=lambda identity: regions[identity].start):
        raise ValueError("logical rows must follow verified canonical row order")
    row_positions = {identity: index for index, identity in enumerate(rows)}
    cells_by_row = {identity: [] for identity in rows}
    for region in table.regions:
        if region.kind == "cell" and region.parent_id in row_positions:
            cells_by_row[region.parent_id].append(region)
    required = {cell.id for group in cells_by_row.values() for cell in group}
    if (
        len({c.cell_id for c in grid.cells}) != len(grid.cells)
        or {c.cell_id for c in grid.cells} != required
    ):
        raise ValueError("each data cell needs exactly one placement")
    for identity in rows:
        row = regions[identity]
        cursor = row.start
        for cell in sorted(
            cells_by_row[identity],
            key=lambda r: r.start,
        ):
            if text[cursor : cell.start].strip():
                raise ValueError("unclassified source content in logical row")
            cursor = cell.end
        if text[cursor : row.end].strip():
            raise ValueError("unclassified source content in logical row")
    occupied = set()
    for cell in grid.cells:
        if (
            any(
                type(x) is not int for x in (cell.row, cell.column, cell.row_span, cell.column_span)
            )
            or not 0 <= cell.row < cell.row + cell.row_span <= len(rows)
            or not 0 <= cell.column < cell.column + cell.column_span <= grid.column_count
        ):
            raise ValueError("invalid cell span")
        owner = row_positions[regions[cell.cell_id].parent_id]
        if not cell.row <= owner < cell.row + cell.row_span:
            raise ValueError("source owner must belong to the logical span")
        slots = {
            (r, c)
            for r in range(cell.row, cell.row + cell.row_span)
            for c in range(cell.column, cell.column + cell.column_span)
        }
        if occupied & slots:
            raise ValueError("overlapping logical cells")
        occupied.update(slots)
    for slot in grid.blank_slots:
        if (
            len(slot) != 2
            or any(type(x) is not int for x in slot)
            or not 0 <= slot[0] < len(rows)
            or not 0 <= slot[1] < grid.column_count
            or slot in occupied
        ):
            raise ValueError("invalid or overlapping explicit blank slot")
        occupied.add(slot)
    if len(occupied) != len(rows) * grid.column_count:
        raise ValueError("unclassified logical slot")
    placements = {c.cell_id: c for c in grid.cells}
    seen = set()
    for scope in grid.headers:
        region = regions.get(scope.header_id)
        values = (scope.row_start, scope.row_end, scope.column_start, scope.column_end)
        if (
            region is None
            or region.kind not in {"header", "cell"}
            or scope in seen
            or any(type(x) is not int for x in values)
            or not 0 <= scope.row_start < scope.row_end <= len(rows)
            or not 0 <= scope.column_start < scope.column_end <= grid.column_count
        ):
            raise ValueError("invalid header applicability")
        if region.kind == "cell" and region.parent_id in row_positions:
            cell = placements[region.id]
            if not cell.row <= scope.row_start < scope.row_end <= cell.row + cell.row_span:
                raise ValueError("row header cannot apply outside its span")
        seen.add(scope)
    scoped = {h.header_id for h in grid.headers}
    for header in (r for r in table.regions if r.kind == "header"):
        if header.id in scoped:
            continue  # Historical explicitly scoped whole headers remain readable.
        children = sorted(
            (r for r in table.regions if r.parent_id == header.id and r.kind == "cell"),
            key=lambda r: r.start,
        )
        cursor = header.start
        for child in children:
            if child.id not in scoped or text[cursor : child.start].strip():
                raise ValueError("compound header requires fully scoped source cells")
            cursor = child.end
        if not children or text[cursor : header.end].strip():
            raise ValueError("every header requires explicit applicability")


def fragment_references(
    table: TableBlock, start: int, end: int
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """References only: never concatenate labels into evidence or embedding text."""
    grid = table.grid
    if grid is None:
        return tuple(
            r.id for r in sorted(table.regions, key=lambda r: r.start) if r.kind == "header"
        ), ()
    regions = {r.id: r for r in table.regions}
    targets = [
        c for c in grid.cells if regions[c.cell_id].start < end and regions[c.cell_id].end > start
    ]
    row_indexes = {i for c in targets for i in range(c.row, c.row + c.row_span)}
    shared = tuple(
        c.cell_id
        for c in grid.cells
        if (c.row_span > 1 or c.column_span > 1)
        and any(row in row_indexes for row in range(c.row, c.row + c.row_span))
    )
    shared_set = set(shared)
    relevant = targets + [c for c in grid.cells if c.cell_id in shared_set]
    slots = {
        (r, col)
        for c in relevant
        for r in range(c.row, c.row + c.row_span)
        if r in row_indexes
        for col in range(c.column, c.column + c.column_span)
    }
    headers = tuple(
        dict.fromkeys(
            h.header_id
            for h in grid.headers
            if any(
                h.row_start <= r < h.row_end and h.column_start <= c < h.column_end
                for r, c in slots
            )
        )
    )

    def source_order(identity):
        return regions[identity].start, regions[identity].end, identity

    return tuple(sorted(headers, key=source_order)), tuple(sorted(shared, key=source_order))
