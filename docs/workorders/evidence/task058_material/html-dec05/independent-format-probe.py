import pytest

from rpb.adapters.material_html import extract_html_text
from rpb.modules.account_config.application.ports import AccountError
from test_supplement_upload import receive


def test_html_upload_distinguishes_a_table_containing_a_markup_cell():
    raw = b'sample,notes\nA,"<p>Observation</p>"\nB,"Keep unchanged"\n'
    with pytest.raises(AccountError) as rejected:
        receive([('kind', (None, 'material')), ('file', ('renamed.html', raw, 'text/html'))])
    assert rejected.value.status == 415


def test_html_fragment_with_commas_in_two_paragraphs_remains_html():
    raw = b'<p>A, B</p>\n<p>C, D</p>'
    result = receive([('kind', (None, 'material')), ('file', ('notes.htm', raw, 'text/html'))])
    assert result.content == raw
    assert extract_html_text(raw.decode()) == 'A, B\n\nC, D'
