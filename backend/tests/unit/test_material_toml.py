import codecs

import pytest

from rpb.adapters.material_text import (
    MaterialTextError,
    prepare_material_text,
    validate_material_upload,
)
from rpb.adapters.material_toml import MAX_TOML_DEPTH, MAX_TOML_STRUCTURE_TOKENS
from rpb.modules.account_config.application.ports import AccountError


def test_toml_preserves_lexemes_line_endings_and_offsets():
    source = (
        '# 原始注释\r\n[site."field.notes"]\r\n'
        'label = "观测🌞"\r\n'
        "readings = [1_000, 0.0200e3, 0xFF]\r\n"
        "measured_at = 2026-12-08T06:00:00Z\r\n"
        'source = {url = "https://example.invalid/observations", path = "./local.toml"}\r\n'
        "[[samples]]\r\ntext = '''Observation\r\ncontinues.'''\r\n"
    )
    result = prepare_material_text(codecs.BOM_UTF8 + source.encode(), "toml")
    assert result == source
    start = source.index("观测🌞")
    assert result[start : start + 3] == "观测🌞"


@pytest.mark.parametrize(
    "source",
    [
        b" \r\n\t ",
        b'entry = "bad\xffencoding"',
        b'entry = "bad\x00control"',
        b"entry = [1, 2",
        b"entry = 1\nentry = 2",
        b"[samples]\na = 1\n[samples]\nb = 2",
        b"entry = 2026-02-30",
        b'{"json": 42}',
    ],
)
def test_toml_preparation_rejects_unusable_text(source):
    with pytest.raises(MaterialTextError):
        prepare_material_text(source, "toml")


def test_toml_nesting_and_dotted_key_limits_check_actual_structure():
    array = "reading = " + "[" * MAX_TOML_DEPTH + "0" + "]" * MAX_TOML_DEPTH
    key = ".".join(['""'] * MAX_TOML_DEPTH) + " = true"
    for source in (array, key):
        assert prepare_material_text(source.encode(), "toml") == source
    for source in (
        array.replace("0", "[0]"),
        '"" . ' + key,
        "[" + "k." * MAX_TOML_DEPTH + "leaf]\nreading = 1",
    ):
        with pytest.raises(MaterialTextError, match="invalid TOML structure"):
            prepare_material_text(source.encode(), "toml")


def test_toml_structure_token_limit_ignores_strings_and_comments():
    markers = "[{.,=]" * MAX_TOML_STRUCTURE_TOKENS
    source = (
        f'# {markers}\nsingle = "{markers}#\\"quoted"\n'
        f"literal = '{markers}#'\n"
        f'basic = """\n{markers}#\\"""\nnext line"""""\n'
        f"multiline = '''\n{markers}#\nnext line'''''\n"
        'different.key = """ends"""\n'
    )
    assert prepare_material_text(source.encode(), "toml") == source

    # The assignment, opening bracket and closing bracket contribute three tokens.
    array = "reading = [" + "0," * (MAX_TOML_STRUCTURE_TOKENS - 3) + "]"
    assert prepare_material_text(array.encode(), "toml") == array
    with pytest.raises(MaterialTextError, match="invalid TOML structure"):
        prepare_material_text(array.replace("]", "0,]").encode(), "toml")


def test_toml_upload_distinguishes_table_shape_from_structure_limit():
    validate_material_upload("material", "data.toml", b"first = [0,1]\nsecond = [2,3]\n")
    deep_array = b"[" * MAX_TOML_DEPTH + b"[0,1]" + b"]" * MAX_TOML_DEPTH
    with pytest.raises(AccountError) as exc:
        validate_material_upload(
            "material", "data.toml", b"first = " + deep_array + b"\nsecond = [2,3]\n"
        )
    assert (exc.value.status, exc.value.code) == (422, "VALIDATION_FILE_UNREADABLE")
