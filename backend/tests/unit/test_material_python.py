import codecs

import pytest

from rpb.adapters.material_text import (
    MaterialTextError,
    prepare_material_text,
    validate_material_upload,
)
from rpb.modules.account_config.application.ports import AccountError


@pytest.mark.parametrize(
    ("raw", "body"),
    [
        (
            codecs.BOM_UTF8 + "def 读数():\r\n    return 42\r\n".encode(),
            "def 读数():\r\n    return 42\r\n",
        ),
        (
            b"#!/usr/bin/python\r# coding: latin-1\rmeasur\xe9 = 42\r",
            "#!/usr/bin/python\r# coding: latin-1\rmeasuré = 42\r",
        ),
        (b"# coding: utf-8\r\n\fvalue = 4\r\n", "# coding: utf-8\r\n\fvalue = 4\r\n"),
        ("def f():\n    数据 = (".encode(), "def f():\n    数据 = ("),
    ],
)
def test_python_material_keeps_source_text_and_offsets(raw, body):
    validate_material_upload("material", "source.PY", raw)
    assert prepare_material_text(raw, "py") == body


@pytest.mark.parametrize(
    "raw",
    [
        b"value = '\xff'\n",
        b"# coding: missing-codec\nvalue = 42\n",
        b"\xef\xbb\xbf# coding: latin-1\nvalue = 42\n",
        b"# coding: utf-16\nvalue = 42\n",
        b"# coding: unicode_escape\nvalue = 42\n",
        b"# coding: raw_unicode_escape\nvalue = r'\\u0041'\n",
        b"# coding: idna\nvalue = 'xn--bcher-kva'\n",
        b"# coding: base64_codec\nvalue = 42\n",
        b"PK\x03\x04\x00",
        b"script = '\x00'\n",
    ],
)
def test_python_material_rejects_unreadable_and_binary_input(raw):
    with pytest.raises(AccountError) as error:
        validate_material_upload("material", "source.py", raw)
    assert (error.value.status, error.value.code) == (422, "VALIDATION_FILE_UNREADABLE")
    with pytest.raises(MaterialTextError):
        prepare_material_text(raw, "py")


def test_python_material_reports_empty_content_after_receipt():
    validate_material_upload("material", "blank.py", b" \r\n\t")
    with pytest.raises(MaterialTextError, match="empty text content"):
        prepare_material_text(b" \r\n\t", "py")


def test_python_material_reads_code_without_execution(tmp_path):
    sentinel = tmp_path / "must-not-exist"
    script = f"from pathlib import Path\nPath({str(sentinel)!r}).touch()\n"
    validate_material_upload("material", "source.py", script.encode())
    assert prepare_material_text(script.encode(), "py") == script
    assert not sentinel.exists()


@pytest.mark.parametrize(
    "source",
    [
        "x, y = (1, 2)\na, b = (3, 4)\n",
        "print(1, 2)\nprint(3, 4)\n",
        "len(x), len(y)\nlen(z), len(w)\n",
        "# unit, note\n# mode, sweep\n",
        "x, y = 1, 2\n" * 2000,
        "x, y = 1, 2\n"
        + ("# t,a,b\n" * 1900)
        + "x, y = (1,\n"
        + ("    2, 3,\n" * 200)
        + "    4, 5, 6)\n",
    ],
)
def test_statements_remain_python_when_shaped_like_a_table(source):
    validate_material_upload("material", "calculation.py", source.encode())
    assert prepare_material_text(source.encode(), "py") == source


@pytest.mark.parametrize("source", ["x,y\na,b\n", "x\ty\n1\t2\n"])
def test_delimited_bare_fields_still_require_table_upload(source):
    with pytest.raises(AccountError) as error:
        validate_material_upload("material", "table.py", source.encode())
    assert (error.value.status, error.value.code) == (415, "VALIDATION_UNSUPPORTED_FORMAT")
