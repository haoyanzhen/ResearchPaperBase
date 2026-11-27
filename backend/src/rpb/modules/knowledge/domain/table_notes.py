"""Independent source ranges belonging to a verified logical table.

Association provenance is supplied by a trusted parser/review boundary, never a
model's declaration. These domain checks do not certify PDF layout completeness.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from rpb.modules.knowledge.domain.table_structure import TableBlock


@dataclass(frozen=True)
class TableNoteReference:
    id: str
    start: int
    end: int
    source_digest: str
    text_revision: str
    anchor_start: int
    anchor_end: int
    association_source: str


def validate_note_references(
    text: str, tables: tuple[TableBlock, ...], ids: set[str], digest: str, text_revision: str
) -> None:
    occupied = [(table.start, table.end) for table in tables]
    for table in tables:
        for note in table.notes:
            if (
                not isinstance(note.id, str) or not note.id or note.id in ids
                or any(type(v) is not int for v in
                       (note.start, note.end, note.anchor_start, note.anchor_end))
                or not 0 <= note.start < note.end <= len(text)
                or not table.start <= note.anchor_start < note.anchor_end <= table.end
                or note.source_digest != digest or note.text_revision != text_revision
                or not isinstance(note.association_source, str) or not note.association_source.strip()
                or not text[note.start:note.end].strip()
                or not text[note.anchor_start:note.anchor_end].strip()
                or any(note.start < end and start < note.end for start, end in occupied)
            ):
                raise ValueError('invalid independent table note reference')
            ids.add(note.id)
            occupied.append((note.start, note.end))


@dataclass(frozen=True)
class TableEvidenceRange:
    table_id: str
    structure_id: str
    kind: str
    start: int
    end: int
    source_digest: str
    text_revision: str
    text: str


def table_evidence_ranges(
    text: str, table: TableBlock, *, text_revision: str
) -> tuple[TableEvidenceRange, ...]:
    """Return body and notes separately; never include intervening prose."""
    from rpb.modules.knowledge.domain.table_structure import validate_tables

    validate_tables(text, (table,), text_revision=text_revision)
    sources = [(table.id, 'table', table.start, table.end)]
    sources.extend((n.id, 'note', n.start, n.end) for n in table.notes)
    return tuple(TableEvidenceRange(table.id, identity, kind, start, end,
                                   table.source_digest, text_revision, text[start:end])
                 for identity, kind, start, end in sources)
