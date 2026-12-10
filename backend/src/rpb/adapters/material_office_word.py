"""Bind native Word table ranges to the exact extracted document text."""

import re
from collections import Counter
from collections.abc import Callable, Iterator
from typing import Any
from xml.etree import ElementTree as ET

from rpb.adapters.material_office_legacy import OfficeError
from rpb.modules.knowledge.domain.table_review import table_candidates

_MAX_TEXT = 200_000
_EXPLICIT_CAPTION = re.compile(
    r"^\s*(?:table\s*(?:[a-z]?\d+(?:\.\d+)*|[ivxlcdm]+)|表\s*\d+(?:\.\d+)*)\s*[:：.。]",
    re.IGNORECASE,
)


def visible_office_nodes(
    element: ET.Element, ns: str, *, inside_paragraph: bool = False
) -> Iterator[ET.Element]:
    excluded = {ns + "del", ns + "moveFrom"}
    if inside_paragraph:
        excluded.add(ns + "p")
    stack = list(reversed(element))
    while stack:
        child = stack.pop()
        if child.tag not in excluded:
            yield child
            stack.extend(reversed(child))


def _span(
    element: ET.Element, paragraph: str, offsets: dict[ET.Element, tuple[int, int]]
) -> tuple[int, int] | None:
    spans = [offsets[p] for p in element.iter(paragraph) if p in offsets]
    return (spans[0][0], spans[-1][1]) if spans else None


def _native_int(element: ET.Element, path: str, namespace: str, default: int) -> int:
    node = element.find(path)
    if node is None:
        return default
    value = int(node.attrib[namespace + "val"])
    if not 0 <= value <= 1000:
        raise ValueError("invalid native Word grid measurement")
    return value


def _grid(
    table: ET.Element,
    ns: str,
    offsets: dict[ET.Element, tuple[int, int]],
    identity: str,
) -> dict[str, Any]:
    column_count = len(table.findall(f"{ns}tblGrid/{ns}gridCol"))
    rows = table.findall(ns + "tr")
    if (
        not rows
        or not column_count
        or len(rows) * column_count > 100_000
        or len(list(table.iter(ns + "tbl"))) != 1
        or table.find(f".//{ns}vMerge") is not None
        or table.find(f".//{ns}hMerge") is not None
    ):
        raise ValueError("Word table structure cannot be verified")
    regions = []
    row_ids = []
    cells = []
    blank_slots: list[tuple[int, int]] = []
    covered = set()
    paragraph = ns + "p"
    for row_index, row in enumerate(rows):
        region = _span(row, paragraph, offsets)
        if region is None:
            # A whole empty row has no source text interval in the derived document.
            raise ValueError("Word table has an unsupported empty row")
        row_id = f"{identity}-r{row_index + 1}"
        row_ids.append(row_id)
        regions.append(
            dict(id=row_id, kind="row", start=region[0], end=region[1], parent_id=identity)
        )
        column = _native_int(row, f"{ns}trPr/{ns}gridBefore", ns, 0)
        blank_slots.extend((row_index, c) for c in range(column))
        for index, cell in enumerate(row.findall(ns + "tc"), 1):
            width = _native_int(cell, f"{ns}tcPr/{ns}gridSpan", ns, 1)
            if not 0 < width <= column_count - column:
                raise ValueError("Word cell exceeds native grid")
            paragraphs = [offsets[p] for p in cell.iter(paragraph) if p in offsets]
            if paragraphs:
                cell_id = f"{row_id}-c{index}"
                cells.append(dict(cell_id=cell_id, row=row_index, column=column, column_span=width))
                regions.append(
                    dict(
                        id=cell_id,
                        kind="cell",
                        start=paragraphs[0][0],
                        end=paragraphs[-1][1],
                        parent_id=row_id,
                    )
                )
                regions.extend(
                    dict(
                        id=f"{cell_id}-p{part}",
                        kind="paragraph",
                        start=start,
                        end=end,
                        parent_id=cell_id,
                    )
                    for part, (start, end) in enumerate(paragraphs, 1)
                )
                covered.update(paragraphs)
            else:
                blank_slots.extend((row_index, c) for c in range(column, column + width))
            column += width
        after = _native_int(row, f"{ns}trPr/{ns}gridAfter", ns, 0)
        if column + after != column_count:
            raise ValueError("Word table row does not cover its native grid")
        blank_slots.extend((row_index, c) for c in range(column, column + after))
    if covered != {offsets[p] for p in table.iter(paragraph) if p in offsets}:
        raise ValueError("Word table has unmapped text")
    return dict(
        regions=regions,
        row_ids=row_ids,
        column_count=column_count,
        cells=cells,
        blank_slots=blank_slots,
    )


def _superscript(run: ET.Element, ns: str, label: str) -> str | None:
    align = run.find(f"{ns}rPr/{ns}vertAlign")
    if (
        align is not None
        and align.get(ns + "val") == "superscript"
        and re.fullmatch(r"[0-9]{1,4}", label)
    ):
        return label
    return None


def _visible_runs(paragraph: ET.Element, ns: str) -> Iterator[tuple[ET.Element, str]]:
    for node in visible_office_nodes(paragraph, ns, inside_paragraph=True):
        if node.tag == ns + "r":
            text = "".join(part.text or "" for part in node.findall(ns + "t")).strip()
            if text:
                yield node, text


def _superscript_markers(paragraph: ET.Element, ns: str) -> list[str]:
    return [
        marker
        for run, text in _visible_runs(paragraph, ns)
        if (marker := _superscript(run, ns, text)) is not None
    ]


def _leading_superscript(paragraph: ET.Element, ns: str) -> str | None:
    first = next(_visible_runs(paragraph, ns), None)
    return _superscript(first[0], ns, first[1]) if first is not None else None


def _native_tables(
    body: ET.Element, ns: str, text: str, offsets: dict[ET.Element, tuple[int, int]]
) -> dict[str, Any]:
    blocks = [(node, span) for node in body if (span := _span(node, ns + "p", offsets)) is not None]
    tables: list[dict[str, Any]] = []
    native = [table for table in body.iter(ns + "tbl") if _span(table, ns + "p", offsets)]
    markers = {node: _superscript_markers(node, ns) for node in offsets}
    marker_counts = Counter(marker for group in markers.values() for marker in group)
    for index, (node, (start, end)) in enumerate(blocks):
        if node.tag != ns + "tbl":
            continue
        identity = f"word-table-{len(tables) + 1}"
        try:
            layout = _grid(node, ns, offsets, identity)
        except KeyError, ValueError:
            continue
        regions = layout["regions"]
        if index:
            prior, (left, right) = blocks[index - 1]
            if (
                prior.tag == ns + "p"
                and right == start
                and _EXPLICIT_CAPTION.match(text[left:right])
                and len(table_candidates(text[left:right])) == 1
            ):
                start = left
                regions.insert(
                    0,
                    dict(
                        id=identity + "-caption",
                        kind="caption",
                        start=left,
                        end=right,
                        parent_id=identity,
                    ),
                )
                if index + 1 < len(blocks):
                    after, (note_start, note_end) = blocks[index + 1]
                    marker = _leading_superscript(after, ns) if after.tag == ns + "p" else None
                    if (
                        marker is not None
                        and note_start == end
                        and marker in markers[prior]
                        and marker_counts[marker] == 2
                    ):
                        regions.append(
                            dict(
                                id=identity + "-note",
                                kind="note",
                                start=note_start,
                                end=note_end,
                                parent_id=identity,
                            )
                        )
                        end = note_end
        if any(
            element.tag in {ns + "footnoteReference", ns + "endnoteReference"}
            for element in node.iter()
        ):
            continue
        tables.append(dict(id=identity, start=start, end=end, **layout))
    # A validated native layout must account for every physical table and every
    # independent caption candidate. Unresolved content stays behind the gate.
    complete = len(tables) == len(native) and all(
        any(table["start"] <= match["start"] < match["end"] <= table["end"] for table in tables)
        for match in table_candidates(text)
    )
    return dict(complete=complete, tables=tables)


def extract_word(
    body: ET.Element,
    ns: str,
    paragraph_text: Callable[[ET.Element], str],
) -> tuple[str, dict[str, Any]]:
    text: list[str] = []
    offsets = {}
    end = 0
    for paragraph in visible_office_nodes(body, ns):
        if paragraph.tag != ns + "p":
            continue
        value = paragraph_text(paragraph)
        if value.strip():
            start = end
            end += len(value) + 1
            if end > _MAX_TEXT:
                raise OfficeError("safety_limit")
            text.extend((value, "\n"))
            offsets[paragraph] = (start, end)
    if not offsets:
        raise OfficeError("no_usable_text")
    body_text = "".join(text)
    return body_text, _native_tables(body, ns, body_text, offsets)
