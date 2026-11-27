import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest
from test_table_structure import Characters

from rpb.modules.knowledge.domain.chunking import ChunkingError
from rpb.modules.knowledge.domain.table_fragments import TableFragment, document_fragments, vector_fragments
from rpb.modules.knowledge.domain.table_notes import TableNoteReference, table_evidence_ranges
from rpb.modules.knowledge.domain.table_structure import (
    TableBlock, locate_table_quote, split_table_text, validate_tables,
)


def sample(note_text='dataset note 甲😀'):
    body = 'Dataset¹ score 12'
    gap = '\nUnrelated experiments and conclusions\n'
    text = body + gap + note_text
    digest = hashlib.sha256(text.encode()).hexdigest()
    note = TableNoteReference('n', len(body+gap), len(text), digest, 'v1', 0, 8,
                              'reviewed:PDF/Hfootnote.1')
    table = TableBlock('t', 0, len(body), digest, text_revision='v1', notes=(note,))
    return text, table


def test_body_and_note_remain_distinct_source_evidence_and_vector_ranges():
    text, table = sample()
    evidence = table_evidence_ranges(text, table, text_revision='v1')
    assert [(e.structure_id, e.kind, e.text) for e in evidence] == [
        ('t', 'table', 'Dataset¹ score 12'), ('n', 'note', 'dataset note 甲😀')]
    assert all(e.source_digest == table.source_digest and e.text_revision == 'v1' for e in evidence)
    pieces = vector_fragments(text, Characters(), table, text_revision='v1')
    assert [(p.start,p.end) for p in pieces] == [(e.start,e.end) for e in evidence]
    assert all(p.table_id == 't' and p.note_ids == ('n',) for p in pieces)
    assert not pieces[1].header_ids
    assert all('Unrelated' not in text[p.start:p.end] for p in pieces)
    assert locate_table_quote(text, table, 'n', '甲😀', text_revision='v1') == (len(text)-2, len(text))
    with pytest.raises(ValueError):
        locate_table_quote(text, table, 't', 'dataset note', text_revision='v1')
    with pytest.raises(ValueError):
        locate_table_quote(text, table, 'n', 'Unrelated', text_revision='v1')


@pytest.mark.parametrize('change', [
    {'start': True}, {'end': 10000}, {'start': 0}, {'source_digest': 'stale'},
    {'text_revision': 'v0'}, {'anchor_start': -1}, {'anchor_end': 50},
    {'anchor_start': False}, {'association_source': ''}, {'id': 't'},
])
def test_malformed_stale_or_overlapping_note_is_rejected(change):
    text, table = sample()
    table = replace(table, notes=(replace(table.notes[0], **change),))
    with pytest.raises(ValueError):
        validate_tables(text, (table,), text_revision='v1')


def test_duplicate_note_and_other_table_overlap_are_rejected():
    text, table = sample()
    with pytest.raises(ValueError):
        validate_tables(text, (replace(table, notes=table.notes*2),), text_revision='v1')
    other = TableBlock('other', table.notes[0].start, len(text), table.source_digest, text_revision='v1')
    with pytest.raises(ValueError):
        validate_tables(text, (table, other), text_revision='v1')


def test_legacy_interface_cannot_silently_treat_note_as_ordinary_prose():
    text, table = sample()
    with pytest.raises(ChunkingError, match='independent table notes'):
        split_table_text(text, Characters(), (table,), text_revision='v1')


def test_oversize_note_fails_without_truncation_or_token_splitting():
    text, table = sample('注'*385)
    with pytest.raises(ChunkingError, match='single table region'):
        vector_fragments(text, Characters(), table, text_revision='v1')


def test_note_before_table_keeps_original_offsets():
    text = 'Note\nUnrelated\nTable¹'
    digest = hashlib.sha256(text.encode()).hexdigest()
    start = text.index('Table')
    note = TableNoteReference('n', 0, 4, digest, 'v', start, len(text), 'reviewed:link')
    table = TableBlock('t', start, len(text), digest, text_revision='v', notes=(note,))
    evidence = table_evidence_ranges(text, table, text_revision='v')
    assert [(e.start,e.end) for e in evidence] == [(start,len(text)),(0,4)]


def test_document_retains_intervening_prose_without_overlapping_table_or_note():
    text, table = sample()
    parts = document_fragments(text, Characters(), (table,), text_revision='v1')
    plain = [p for p in parts if not isinstance(p, TableFragment)]
    assert len(plain) == 1
    assert 'Unrelated experiments and conclusions' in text[plain[0].start:plain[0].end]
    assert table.end <= plain[0].start < plain[0].end <= table.notes[0].start
    assert len([p for p in parts if isinstance(p, TableFragment)]) == 2


def test_real_p4_separated_footnote_keeps_experiments_out_of_table():
    fixture = json.loads((Path(__file__).parents[1]/'fixtures/table-note-p4.json').read_text())
    data = fixture['table']
    table = TableBlock(**{**data, 'notes': tuple(TableNoteReference(**n) for n in data['notes'])})
    text = fixture['text']
    ranges = table_evidence_ranges(text, table, text_revision=fixture['text_revision'])
    assert [(e.start, e.end) for e in ranges] == [(11292,11536), (13020,13180)]
    assert '2WikiMultihopQA' in ranges[0].text
    assert '10 distractor documents' in ranges[1].text
    assert '3 Experiments' in text[11536:13020]
    assert all('3 Experiments' not in e.text for e in ranges)
    assert locate_table_quote(text, table, 'p4-t1-note1', '10 distractor documents',
                              text_revision=fixture['text_revision']) == (13107,13130)
