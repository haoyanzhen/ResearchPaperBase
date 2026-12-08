"""YAML static text, grouping, and parser limits."""

from codecs import BOM_UTF8

import pytest

from rpb.adapters.material_text import (
    MaterialTextError,
    prepare_material_text,
    validate_material_upload,
)
from rpb.adapters.material_yaml import MAX_YAML_DEPTH, MAX_YAML_NODES
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import material_format_group


@pytest.mark.parametrize("suffix", ["yaml", "yml"])
def test_yaml_keeps_source_and_offsets_for_each_suffix(suffix):
    source = (
        "# 原始配置\r\n---\r\nstation: &station\r\n  注释: >-\r\n    记录观测🌞\r\n"
        "  values: [0.0200, 1_000]\r\n  source: https://example.invalid/samples\r\n"
        "sample: *station\r\n---\r\nversion: !!str 012\r\n"
    )
    raw = BOM_UTF8 + source.encode()
    validate_material_upload("material", f"observations.{suffix.upper()}", raw)
    read = prepare_material_text(raw, suffix)
    assert read == source
    offset = source.index("观测🌞")
    assert read[offset : offset + 3] == "观测🌞"
    assert material_format_group(suffix) == material_format_group("yaml")
    assert material_format_group(suffix) != material_format_group("json")


@pytest.mark.parametrize(
    "raw, diagnostic",
    [
        (b"value: [1, 2", "invalid YAML structure"),
        (b"value: \xff", "invalid text encoding"),
        (b"value: \x00", "invalid YAML structure"),
        (b"value: !custom value", "invalid YAML structure"),
        (b"value: !!python/name:sentinel ''", "invalid YAML structure"),
        (b"value: !!map not-a-mapping", "invalid YAML structure"),
        (b"value: *absent", "invalid YAML structure"),
        (b"value: &loop [*loop]", "invalid YAML structure"),
        (b"value: &anchor 1\nother: &anchor 2", "invalid YAML structure"),
        (b"value: &anchor 1\n---\nother: *anchor", "invalid YAML structure"),
    ],
)
def test_yaml_invalid_content_is_unreadable_at_upload_and_prepare(raw, diagnostic):
    with pytest.raises(AccountError) as rejected:
        validate_material_upload("material", "observations.yaml", raw)
    assert (rejected.value.status, rejected.value.code) == (422, "VALIDATION_FILE_UNREADABLE")
    with pytest.raises(MaterialTextError, match=diagnostic):
        prepare_material_text(raw, "yaml")


@pytest.mark.parametrize("raw", [b"", b" \r\n", b"# comment only", b"---\n# comment\n..."])
def test_yaml_stream_without_nodes_has_no_prepared_text(raw):
    validate_material_upload("material", "observations.yml", raw)
    with pytest.raises(MaterialTextError):
        prepare_material_text(raw, "yml")


@pytest.mark.parametrize("delimiter", [",", "\t"])
def test_yaml_table_disguise_does_not_block_mapping_syntax(delimiter):
    table = f"Time{delimiter}Temperature\n9:00{delimiter}18\n".encode()
    with pytest.raises(AccountError) as rejected:
        validate_material_upload("material", "observations.yml", table)
    assert (rejected.value.status, rejected.value.code) == (415, "VALIDATION_UNSUPPORTED_FORMAT")
    source = "first: [0,1]\nsecond: [2,3]\n"
    validate_material_upload("material", "observations.yml", source.encode())
    assert prepare_material_text(source.encode(), "yml") == source


def test_yaml_bounds_depth_node_count_and_alias_expansion():
    at_depth = "[" * MAX_YAML_DEPTH + "0" + "]" * MAX_YAML_DEPTH
    at_count = "[" + ",".join(["0"] * (MAX_YAML_NODES - 1)) + "]"
    for source in (at_depth, at_count):
        assert prepare_material_text(source.encode(), "yaml") == source
    aliases = ["base: &base [0, 1, 2, 3, 4, 5, 6, 7, 8, 9]"]
    previous = "base"
    for name in ("second", "third", "fourth"):
        aliases.append(f"{name}: &{name} [{', '.join([f'*{previous}'] * 10)}]")
        previous = name
    assert prepare_material_text("\n".join(aliases).encode(), "yaml")
    aliases.append(f"overflow: [{', '.join([f'*{previous}'] * 10)}]")
    for source in (f"[{at_depth}]", f"[0,{at_count[1:]}", "\n".join(aliases)):
        with pytest.raises(AccountError) as rejected:
            validate_material_upload("material", "observations.yaml", source.encode())
        assert (rejected.value.status, rejected.value.code) == (422, "VALIDATION_FILE_UNREADABLE")
