"""Offline-ready operations on verified table structure, never inferred model spans.

The caller supplies parser/verified source ranges tied to the exact text digest.
Automatic PDF structure discovery and persistence are separate integration work.
"""

import hashlib
from dataclasses import dataclass, field

from rpb.modules.knowledge.domain.chunking import (
    ChunkingError,
    PassageTokenizer,
    TextSlice,
    split_text,
)
from rpb.modules.knowledge.domain.graph_anchors import exact_span
from rpb.modules.knowledge.domain.table_grid import TableGrid, validate_grid
from rpb.modules.knowledge.domain.table_notes import TableNoteReference, validate_note_references


@dataclass(frozen=True)
class TableRegion:
    id: str
    kind: str
    start: int
    end: int
    parent_id: str


@dataclass(frozen=True)
class TableBlock:
    id: str
    start: int
    end: int
    source_digest: str
    text_revision: str = field(kw_only=True)
    regions: tuple[TableRegion, ...] = ()
    grid: TableGrid | None = field(default=None, kw_only=True)
    notes: tuple[TableNoteReference, ...] = field(default=(), kw_only=True)


def validate_tables(text: str, tables: tuple[TableBlock, ...], *, text_revision: str) -> None:
    """Reject stale, overlapping, malformed or cross-table locator declarations."""
    if not isinstance(text_revision, str) or not text_revision:
        raise ValueError("text revision required")
    digest = hashlib.sha256(text.encode()).hexdigest()
    ids: set[str] = set()
    previous_end = 0
    for table in tables:
        if (
            not isinstance(table.id, str)
            or not table.id
            or table.id in ids
            or type(table.start) is not int
            or type(table.end) is not int
            or not previous_end <= table.start < table.end <= len(text)
            or table.source_digest != digest
            or table.text_revision != text_revision
            or not text[table.start : table.end].strip()
        ):
            raise ValueError("invalid table range or source digest")
        ids.add(table.id)
        previous_end = table.end
        regions = {region.id: region for region in table.regions}
        if len(regions) != len(table.regions):
            raise ValueError("duplicate structure ID")
        for region in table.regions:
            if (
                not isinstance(region.id, str)
                or not region.id
                or region.id in ids
                or region.kind
                not in {"title", "header", "row", "cell", "caption", "note", "paragraph"}
                or type(region.start) is not int
                or type(region.end) is not int
                or not table.start <= region.start < region.end <= table.end
            ):
                raise ValueError("invalid table region")
            ids.add(region.id)
            if region.kind in {"cell", "paragraph"}:
                parent = regions.get(region.parent_id)
                if (
                    parent is None
                    or parent.kind
                    not in ({"cell"} if region.kind == "paragraph" else {"row", "header"})
                    or not (parent.start <= region.start < region.end <= parent.end)
                ):
                    raise ValueError("child must belong to its source row, header or cell")
            elif region.parent_id != table.id:
                raise ValueError("region must belong to this table")
        siblings: dict[str, list[TableRegion]] = {}
        for region in table.regions:
            siblings.setdefault(region.parent_id, []).append(region)
        for group in siblings.values():
            ordered = sorted(group, key=lambda item: item.start)
            if any(a.end > b.start for a, b in zip(ordered, ordered[1:])):
                raise ValueError("overlapping sibling regions")
        validate_grid(table, text)
    validate_note_references(text, tables, ids, digest, text_revision)


def split_table_text(
    text: str, tokenizer: PassageTokenizer, tables: tuple[TableBlock, ...], *, text_revision: str
) -> list[TextSlice]:
    """Keep verified tables whole; preserve original text and all non-table slices.

    This legacy whole-slice interface cannot represent logical table children.
    Oversize tables fail; callers needing children must use table_fragments.
    No silent fallback to ordinary token slicing or truncation is permitted.
    """
    validate_tables(text, tables, text_revision=text_revision)
    if any(table.notes for table in tables):
        raise ChunkingError('independent table notes require associated fragments')
    result: list[TextSlice] = []
    previous_end = 0
    for table in tables:
        result.extend(
            TextSlice(previous_end + part.start, previous_end + part.end)
            for part in split_text(text[previous_end : table.start], tokenizer)
        )
        content = text[table.start : table.end]
        if len(tokenizer.offsets(content)) > 384 or tokenizer.passage_length(content) > 512:
            raise ChunkingError(
                "whole table exceeds embedding limits; use associated table fragments"
            )
        result.append(TextSlice(table.start, table.end))
        previous_end = table.end
    result.extend(
        TextSlice(previous_end + part.start, previous_end + part.end)
        for part in split_text(text[previous_end:], tokenizer)
    )
    return result


def locate_table_quote(
    text: str,
    table: TableBlock,
    structure_id: str,
    quote: str,
    prefix: str = "",
    suffix: str = "",
    *,
    text_revision: str,
) -> tuple[int, int]:
    """Resolve within a trusted table/row/cell ID, then return source codepoints.

    IDs restrict the range before conditional context matching. Context cannot
    escape that range. A valid position does not prove the semantic claim.
    """
    validate_tables(text, (table,), text_revision=text_revision)
    scopes = {table.id: (table.start, table.end)}
    scopes.update({r.id: (r.start, r.end) for r in table.regions})
    scopes.update({n.id: (n.start, n.end) for n in table.notes})
    if structure_id not in scopes:
        raise ValueError("unknown structure ID")
    start, end = scopes[structure_id]
    local_start, local_end = exact_span(text[start:end], quote, prefix, suffix)
    return start + local_start, start + local_end
