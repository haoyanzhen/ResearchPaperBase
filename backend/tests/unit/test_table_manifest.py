import copy
import json
from dataclasses import replace

import pytest
from test_table_notes import sample

from rpb.modules.knowledge.domain.table_manifest import (
    TableManifest,
    freeze_manifest,
    restore_manifest,
)


def fixture():
    text, table = sample()
    manifest = TableManifest("a" * 64, table.source_digest, "v1", "verified-source-v1", (table,))
    return text, manifest


def restore(text, body, digest):
    return restore_manifest(
        text,
        body,
        digest,
        pdf_digest="a" * 64,
        text_revision="v1",
        verifier_revision="verified-source-v1",
    )


def test_round_trip_preserves_note_source_identity_and_returns_detached_payload():
    text, manifest = fixture()
    body, digest = freeze_manifest(text, manifest)
    assert restore(text, body, digest) == manifest
    body["tables"][0]["notes"][0]["start"] += 1
    assert manifest.tables[0].notes[0].start != body["tables"][0]["notes"][0]["start"]
    with pytest.raises(ValueError):
        restore(text, body, digest)


@pytest.mark.parametrize(
    "field,value",
    [
        ("pdf_digest", "b" * 64),
        ("text_digest", "b" * 64),
        ("text_revision", "v0"),
        ("verifier_revision", "old"),
        ("revision", "old"),
    ],
)
def test_source_parser_or_schema_revision_mismatch_refuses(field, value):
    text, manifest = fixture()
    body, digest = freeze_manifest(text, manifest)
    body[field] = value
    with pytest.raises(ValueError):
        restore(text, body, digest)


def test_hash_does_not_authorize_structurally_invalid_ranges_or_verified_flags():
    text, manifest = fixture()
    with pytest.raises(ValueError):
        freeze_manifest(
            text, replace(manifest, tables=(replace(manifest.tables[0], end=len(text)),))
        )
    body, digest = freeze_manifest(text, manifest)
    body["verified"] = True
    with pytest.raises(ValueError):
        restore(text, body, digest)


def test_changed_table_note_provenance_changes_frozen_identity():
    text, manifest = fixture()
    table = manifest.tables[0]
    changed = replace(table, notes=(replace(table.notes[0], association_source="reviewed:other"),))
    assert (
        freeze_manifest(text, manifest)[1]
        != freeze_manifest(text, replace(manifest, tables=(changed,)))[1]
    )


def test_bounded_manifest_refuses_before_structure_reconstruction(monkeypatch):
    import rpb.modules.knowledge.domain.table_manifest as module

    text, manifest = fixture()
    body, digest = freeze_manifest(text, manifest)
    monkeypatch.setattr(module, "MAX_BYTES", 10)
    with pytest.raises(ValueError, match="storage budget"):
        restore(text, body, digest)


def test_exact_byte_budget_is_symmetric_for_freeze_and_restore(monkeypatch):
    import rpb.modules.knowledge.domain.table_manifest as module

    text, manifest = fixture()
    body, digest = freeze_manifest(text, manifest)
    size = len(json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode())
    monkeypatch.setattr(module, "MAX_BYTES", size)
    assert freeze_manifest(text, manifest) == (body, digest)
    assert restore(text, body, digest) == manifest
    monkeypatch.setattr(module, "MAX_BYTES", size - 1)
    with pytest.raises(ValueError, match="storage budget"):
        freeze_manifest(text, manifest)
    with pytest.raises(ValueError, match="storage budget"):
        restore(text, body, digest)


def test_unknown_nested_fields_and_stale_source_text_refuse():
    text, manifest = fixture()
    body, digest = freeze_manifest(text, manifest)
    corrupt = copy.deepcopy(body)
    corrupt["tables"][0]["notes"][0]["verified"] = True
    with pytest.raises(ValueError):
        restore(text, corrupt, digest)
    with pytest.raises(ValueError):
        restore(text + "changed", body, digest)
