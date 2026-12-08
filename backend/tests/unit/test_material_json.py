import codecs
import json

import pytest

from rpb.adapters.material_json import MAX_JSON_DEPTH
from rpb.adapters.material_text import MaterialTextError, prepare_material_text


def test_json_preparation_keeps_original_lexemes_and_codepoint_offsets():
    source = (
        '{\r\n  "记录": "样本🌞",\r\n  "值": 9007199254740993,\r\n'
        '  "值": 1.234567890123456789e+400,\r\n'
        '  "$ref": "https://example.invalid/reference"\r\n}\r\n'
    )
    prepared = prepare_material_text(codecs.BOM_UTF8 + source.encode(), "json")
    assert prepared == source
    assert prepared[12:15] == "样本🌞"
    assert prepared.count('"值"') == 2


@pytest.mark.parametrize(
    "source",
    [
        "{}",
        "[]",
        '["第一项", {"第二项": null}]',
        '"scalar text"',
        "true",
        "null",
        "-42",
        "1" * 5000,
        '"Escaped control: \\u0000"',
        '"Valid JSON string with \u007f\u0085\u009f"',
        json.dumps('"\\' + "[" * (MAX_JSON_DEPTH + 1) + "]", ensure_ascii=False),
    ],
)
def test_json_accepts_standard_values_without_materializing_numbers(source):
    assert prepare_material_text(source.encode(), "json") == source


@pytest.mark.parametrize(
    "source",
    [
        b"",
        b"  \r\n",
        b'{"key":}',
        b'{"key": 1,}',
        b"{key: 1}",
        b'{"key": 1} {"key": 2}',
        b'{"key": NaN}',
        b'{"key": Infinity}',
        b'{"key": -Infinity}',
        b'"raw\x00control"',
        b'"bad\xffencoding"',
        b'"raw\nnewline"',
    ],
)
def test_invalid_json_has_no_prepared_text(source):
    with pytest.raises(MaterialTextError):
        prepare_material_text(source, "json")


def test_json_depth_limit_counts_containers_and_ignores_quoted_brackets():
    payload = json.dumps('"\\' + "{[" * MAX_JSON_DEPTH)
    allowed = "[" * MAX_JSON_DEPTH + payload + "]" * MAX_JSON_DEPTH
    assert prepare_material_text(allowed.encode(), "json") == allowed
    with pytest.raises(MaterialTextError, match="invalid JSON structure"):
        prepare_material_text(("[" + allowed + "]").encode(), "json")


def test_json_control_rules_do_not_change_static_plain_text_validation():
    source = '"Valid JSON string with \u0085"'.encode()
    assert prepare_material_text(source, "json") == source.decode()
    with pytest.raises(MaterialTextError, match="binary text"):
        prepare_material_text(source, "txt")
