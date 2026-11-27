import hashlib
import json

import pytest
from test_table_notes import sample

from rpb.adapters.reviewed_table_source import ReviewedTableSource
from rpb.modules.knowledge.domain.table_manifest import TableManifest, freeze_manifest


def fixture():
    text, table = sample()
    pdf = b"%PDF fixed reviewed source"
    manifest = TableManifest(
        hashlib.sha256(pdf).hexdigest(), table.source_digest, "v1", "review-a", (table,)
    )
    body, digest = freeze_manifest(text, manifest)
    raw = json.dumps(
        dict(revision="reviewed-corpus-tables-v1", documents=[dict(manifest=body, digest=digest)])
    ).encode()
    return pdf, text, raw


def test_host_pinned_source_rebinds_only_exact_pdf_and_text_revision():
    pdf, text, raw = fixture()
    source = ReviewedTableSource(raw, expected_digest=hashlib.sha256(raw).hexdigest())
    result = source.resolve(pdf, text, text_revision="real-text-object")
    assert (
        result.text_revision
        == result.tables[0].text_revision
        == result.tables[0].notes[0].text_revision
        == "real-text-object"
    )
    assert result.verifier_revision == source.revision
    assert source.resolve(pdf + b"changed", text, text_revision="real-text-object") is None
    assert source.resolve(pdf, text + "changed", text_revision="real-text-object") is None


def test_external_bundle_replacement_and_boolean_approval_cannot_install_source():
    _, _, raw = fixture()
    with pytest.raises(ValueError, match="integrity"):
        ReviewedTableSource(raw + b" ", expected_digest=hashlib.sha256(raw).hexdigest())
    payload = json.loads(raw)
    payload["verified"] = True
    raw = json.dumps(payload).encode()
    with pytest.raises(ValueError, match="unsupported"):
        ReviewedTableSource(raw, expected_digest=hashlib.sha256(raw).hexdigest())


def test_duplicate_document_or_duplicate_json_field_refuses():
    _, _, raw = fixture()
    payload = json.loads(raw)
    payload["documents"] *= 2
    raw = json.dumps(payload).encode()
    with pytest.raises(ValueError, match="duplicate reviewed document"):
        ReviewedTableSource(raw, expected_digest=hashlib.sha256(raw).hexdigest())
    raw = b'{"revision":"a","revision":"b","documents":[]}'
    with pytest.raises(ValueError, match="duplicate reviewed source field"):
        ReviewedTableSource(raw, expected_digest=hashlib.sha256(raw).hexdigest())


def test_manifest_integrity_is_rechecked_even_with_valid_bundle_pin():
    pdf, text, raw = fixture()
    payload = json.loads(raw)
    payload["documents"][0]["manifest"]["tables"][0]["end"] -= 1
    raw = json.dumps(payload).encode()
    source = ReviewedTableSource(raw, expected_digest=hashlib.sha256(raw).hexdigest())
    with pytest.raises(ValueError, match="integrity"):
        source.resolve(pdf, text, text_revision="actual")
