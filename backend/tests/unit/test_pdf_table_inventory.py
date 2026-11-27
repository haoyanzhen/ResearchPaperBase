"""Boundary evidence must never become an implicit publication permit."""
import re
import pytest
from types import SimpleNamespace

from rpb.adapters.pdf_table_inventory import (
    _caption_match, caption_inventory, internal_note_links, ruling_tail_warnings,
)


class Page:
    bbox = (0, 0, 200, 800)

    def __init__(self, lines):
        self.lines = lines

    def search(self, pattern, **kwargs):
        return [dict(x0=10, top=y, x1=150, bottom=y+10,
                     chars=[dict(text=c, size=10) for c in text])
                for y, text in self.lines if re.fullmatch(pattern, text)]

    def crop(self, box):
        return SimpleNamespace(extract_text_lines=lambda **kwargs: [
            dict(top=y, text=text) for y, text in self.lines if box[1] <= y < box[3]])


def inventory(text, page, regions=(), links=()):
    return caption_inventory(page, text, dict(page=1, start=0, end=len(text)), regions, links)


def test_body_mentions_are_not_explicit_captions():
    text = 'Table 3 shows results\nTable 4 contains data\nTable 13 for details\nTable 1: actual'
    result = inventory(text, Page([(100, 'Table 1: actual')]))
    assert [r['number'] for r in result] == [1]
    assert text[result[0]['start']:result[0]['end']] == 'Table 1: actual'
    assert result[0]['publication_allowed'] is False
    assert result[0]['caption_extent_verified'] is False


def test_repeated_continuation_requires_unique_geometric_context():
    page = Page([(100, 'Table 1: results'), (112, 'same line'), (400, 'same line')])
    text = 'Table 1: results\nsame line'
    assert _caption_match(page, 'same line') is None
    assert inventory(text, page)[0]['end'] == len(text)
    page.lines.append((113, 'same line'))
    assert inventory(text, page)[0]['end'] == len('Table 1: results')


def test_ligatures_are_not_silently_repaired():
    page = Page([(100, 'Table 1: results'), (112, 'ﬁve models')])
    result = inventory('Table 1: results\nfive models', page)[0]
    assert result['end'] == len('Table 1: results')
    assert not result['caption_extent_verified']


def test_repeated_reference_to_same_multichar_glyph_is_counted_once():
    glyph = dict(text='fi', size=10)
    match = dict(x0=0, top=10, x1=10, bottom=20, chars=[glyph, glyph])
    page = SimpleNamespace(search=lambda *args, **kwargs: [match])
    assert _caption_match(page, 'fi') is not None
    # Different native objects at the same coordinates must not be collapsed.
    match['chars'] = [glyph, dict(glyph)]
    assert _caption_match(page, 'fi') is None
    assert _caption_match(page, 'fifi') is not None


def test_caption_limit_precedes_geometry_search():
    page = SimpleNamespace(search=lambda *args, **kwargs: pytest.fail('searched over budget'))
    with pytest.raises(ValueError, match='caption limit'):
        inventory('Table 1: data\n' * 2001, page)


def test_region_limit_precedes_inventory_or_crop(monkeypatch):
    from test_pdf_table_source import fixture
    import rpb.adapters.pdf_table_source as adapter
    args = fixture(monkeypatch)
    monkeypatch.setattr(adapter, 'ruled_regions', lambda page: [(0, 0, 50, 50)] * 201)
    monkeypatch.setattr(adapter, 'caption_inventory', lambda *args: pytest.fail('searched over budget'))
    with pytest.raises(ValueError, match='region limit'):
        adapter.inspect_pdf_tables(**args)


def test_last_ruling_is_not_complete_table_boundary():
    page = Page([(210, 'Directness 4 5'), (230, 'Directness 6 7')])
    warnings = ruling_tail_warnings(page, [(10, 20, 150, 200)])
    assert warnings[0]['text_after_last_rule'] == ['Directness 4 5']
    assert warnings[0]['status'] == 'unclassified'
    assert warnings[0]['publication_allowed'] is False


def test_nonadjacent_note_keeps_separate_coordinates_and_pending():
    text = 'Table 1: datasets'
    page = Page([(100, text)])
    link = dict(page=1, anchor_bbox=[20, 30, 25, 40], target_page=1,
                target_point=[20, 740], destination='Hfootnote.1')
    result = inventory(text, page, [(10, 20, 150, 90)], [link])[0]
    assert result['boundary_reason'] == 'nonadjacent_linked_note_requires_verification'
    assert result['note_links'][0]['target_relation'] == 'nonadjacent'
    assert result['end'] == len(text)
    assert result['status'] == 'pending' and result['publication_allowed'] is False


def test_unmatched_or_equal_distance_regions_never_approve():
    page = Page([(100, 'Table 1: data')])
    text = 'Table 1: data'
    assert not inventory(text, page, [(10, 300, 150, 400)])[0]['body_associations']
    result = inventory(text, page, [(10, 20, 150, 90), (10, 120, 150, 180)])[0]
    assert len(result['body_associations']) == 2
    assert result['publication_allowed'] is False


def test_unknown_note_destination_is_not_reported_as_nonadjacent():
    text = 'Table 1: datasets'
    link = dict(page=1, anchor_bbox=[20, 30, 25, 40], destination='missing.footnote')
    result = inventory(text, Page([(100, text)]), [(10, 20, 150, 90)], [link])[0]
    assert result['boundary_reason'] == 'linked_note_requires_verification'
    assert result['note_links'][0]['target_relation'] == 'nearby_or_unknown'
    assert result['publication_allowed'] is False


def test_native_note_link_coordinates_are_diagnostic_only(monkeypatch):
    import pypdf
    class NativePage(dict):
        mediabox = SimpleNamespace(height=800)
    annotation = {'/A': {'/S': '/GoTo', '/D': 'Hfootnote.1'}, '/Rect': [20, 760, 25, 770]}
    page = NativePage({'/Annots': [SimpleNamespace(get_object=lambda: annotation)]})
    reader = SimpleNamespace(pages=[page], named_destinations={'Hfootnote.1': {'/Left': 20, '/Top': 60}},
                             get_destination_page_number=lambda target: 0)
    monkeypatch.setattr(pypdf, 'PdfReader', lambda *args, **kwargs: reader)
    link = internal_note_links(b'fixture')[0]
    assert link['anchor_bbox'] == [20, 30, 25, 40]
    assert link['target_point'] == [20, 740]
    assert link['status'] == 'unresolved_note_link'
    page['/Rotate'] = 90
    link = internal_note_links(b'fixture')[0]
    assert 'anchor_bbox' not in link and 'target_point' not in link
    reader.named_destinations.clear()
    assert 'target_page' not in internal_note_links(b'fixture')[0]
