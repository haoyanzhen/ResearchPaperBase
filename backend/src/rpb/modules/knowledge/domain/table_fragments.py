"""Lossless offline vector children of a verified, complete logical table.

References are metadata, not synthetic source text or implicit model context.
The production publication gate remains closed until verified layout is wired in.
"""

from dataclasses import dataclass

from rpb.modules.knowledge.domain.chunking import ChunkingError, PassageTokenizer, TextSlice, split_text
from rpb.modules.knowledge.domain.table_grid import fragment_references
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion, validate_tables


@dataclass(frozen=True)
class TableFragment:
    table_id: str
    source_digest: str
    text_revision: str
    start: int
    end: int
    structure_id: str
    header_ids: tuple[str, ...]
    shared_cell_ids: tuple[str, ...] = ()
    note_ids: tuple[str, ...] = ()


def vector_fragments(
    text: str, tokenizer: PassageTokenizer, table: TableBlock, *, text_revision: str
) -> tuple[TableFragment, ...]:
    """Keep fitting tables/rows whole; split long cells only at verified paragraphs.

    Unclassified content or a single oversize paragraph rejects the entire plan.
    Output ranges partition the table exactly, including all whitespace and notes.
    """
    validate_tables(text, (table,), text_revision=text_revision)

    def fits(start: int, end: int) -> bool:
        content = text[start:end]
        offsets = list(tokenizer.offsets(content))
        if content.strip() and not offsets:
            raise ChunkingError("nonempty table content has no tokens")
        previous = -1
        for a, b in offsets:
            if not (0 <= a < b <= len(content)) or a < previous:
                raise ChunkingError("invalid table token offsets")
            previous = a
        return len(offsets) <= 384 and tokenizer.passage_length(content) <= 512

    def partition(start: int, end: int, children: list[TableRegion]):
        """Assign whitespace to its preceding child without dropping any character."""
        children = sorted(children, key=lambda r: r.start)
        if not children or text[start : children[0].start].strip():
            raise ChunkingError("verified table structure does not cover content")
        result = []
        cursor = start
        for index, child in enumerate(children):
            stop = children[index + 1].start if index + 1 < len(children) else end
            if text[child.end : stop].strip():
                raise ChunkingError("unclassified content between table regions")
            result.append((cursor, stop, child))
            cursor = stop
        return result

    def divide(start: int, end: int, identity: str, kind: str):
        if fits(start, end):
            headers, shared = ((), ()) if kind == "independent_note" else fragment_references(table, start, end)
            return [
                TableFragment(
                    table.id,
                    table.source_digest,
                    text_revision,
                    start,
                    end,
                    identity,
                    headers,
                    shared,
                    tuple(n.id for n in table.notes),
                )
            ]
        child_kind = {"table": None, "row": "cell", "header": "cell", "cell": "paragraph"}.get(kind)
        if kind not in {"table", "row", "header", "cell"}:
            raise ChunkingError("single table region exceeds embedding limits")
        children = [
            r
            for r in table.regions
            if r.parent_id == identity and (child_kind is None or r.kind == child_kind)
        ]
        result = []
        for a, b, region in partition(start, end, children):
            result.extend(divide(a, b, region.id, region.kind))
        return result

    result = divide(table.start, table.end, table.id, "table")
    for note in table.notes:
        result.extend(divide(note.start, note.end, note.id, "independent_note"))
    return tuple(result)


def document_fragments(
    text: str, tokenizer: PassageTokenizer, tables: tuple[TableBlock, ...], *, text_revision: str
) -> tuple[TextSlice | TableFragment, ...]:
    """Keep intervening prose while excluding every table and note from overlap."""
    validate_tables(text, tables, text_revision=text_revision)
    protected = sorted([(t.start, t.end) for t in tables]
                       + [(n.start, n.end) for t in tables for n in t.notes])
    result: list[TextSlice | TableFragment] = []
    cursor = 0
    for start, end in protected + [(len(text), len(text))]:
        result.extend(TextSlice(cursor+p.start, cursor+p.end)
                      for p in split_text(text[cursor:start], tokenizer))
        cursor = end
    for table in tables:
        result.extend(vector_fragments(text, tokenizer, table, text_revision=text_revision))
    return tuple(sorted(result, key=lambda part: (part.start, part.end)))
