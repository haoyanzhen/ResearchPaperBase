"""Non-paper PDF reception, preparation, and authority fencing."""

from io import BytesIO
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject, NumberObject
from test_project_commands import signed_in
from test_search_terms import subject  # noqa: F401

from rpb.adapters import material_pdf, pdf_processing
from rpb.adapters.auth import ACCOUNT_GOVERNANCE_LOCK
from rpb.adapters.project import projects
from rpb.adapters.txt_supplements import prepare_one, uploads


def material_pdf_file(*texts, encrypted=False, scanned=False):
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(612, 792)
        stream = DecodedStreamObject()
        if text is not None:
            font = DictionaryObject(
                {
                    NameObject("/Type"): NameObject("/Font"),
                    NameObject("/Subtype"): NameObject("/Type1"),
                    NameObject("/BaseFont"): NameObject("/Helvetica"),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
            )
            escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            stream.set_data(f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("ascii"))
        elif scanned:
            image = DecodedStreamObject()
            image.set_data(b"\xff")
            image.update(
                {
                    NameObject("/Type"): NameObject("/XObject"),
                    NameObject("/Subtype"): NameObject("/Image"),
                    NameObject("/Width"): NumberObject(1),
                    NameObject("/Height"): NumberObject(1),
                    NameObject("/ColorSpace"): NameObject("/DeviceGray"),
                    NameObject("/BitsPerComponent"): NumberObject(8),
                }
            )
            page[NameObject("/Resources")] = DictionaryObject(
                {
                    NameObject("/XObject"): DictionaryObject(
                        {NameObject("/Scan"): writer._add_object(image)}
                    )
                }
            )
            stream.set_data(b"q 612 0 0 792 0 0 cm /Scan Do Q")
        else:
            continue
        page[NameObject("/Contents")] = writer._add_object(stream)
    if encrypted:
        writer.encrypt("test-password")
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def upload(client, headers, root, raw, *, kind="material", key=None):
    return client.post(
        root + "/construction-workspace/supplements/upload",
        headers=headers | {"Idempotency-Key": key or str(uuid4())},
        data={"kind": kind, "title": "仪器校准报告"},
        files={"file": ("Calibration.PDF", raw, "application/octet-stream")},
    )


def test_pdf_material_upload_seals_original_page_locations(subject, monkeypatch):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    raw = material_pdf_file("Calibration at low temperature.", None, "Final instrument readings.")
    files = []
    parse = material_pdf.parse_pdf

    def parse_once(content):
        files.append(content)
        return parse(content)

    monkeypatch.setattr(material_pdf, "parse_pdf", parse_once)
    assert upload(client, headers, root, b"sample text").status_code == 415
    assert upload(client, headers, root, raw, kind="paper").status_code == 415
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0
    key = str(uuid4())
    response = upload(client, headers, root, raw, key=key)
    assert response.status_code == 202, response.text
    receipt = response.json()["data"]
    assert upload(client, headers, root, raw, key=key).json()["data"] == receipt
    assert files == []
    item = receipt["supplement"]
    path = root + "/construction-workspace/supplements/" + item["id"]
    file = client.get(path + "/file-access", params={"document_asset_id": item["document_refs"][0]})
    assert file.status_code == 200
    access = file.json()["data"]
    assert access["media_type"] == "application/pdf"
    downloaded = client.get(access["download_url"])
    assert downloaded.content == raw
    assert downloaded.headers["Content-Type"] == "application/pdf"
    assert downloaded.headers["Content-Disposition"].endswith('.pdf"')
    assert downloaded.headers["X-Content-Type-Options"] == "nosniff"
    other, _ = signed_in(engine, name="OtherUser")
    assert other.get(access["download_url"]).status_code == 404

    assert prepare_one(engine) and not prepare_one(engine)
    assert files == [raw]
    assert (
        client.get(receipt["task"]["status_url"]).json()["data"]["execution_status"] == "succeeded"
    )
    updated = client.get(path).json()["data"]
    assert updated["content_format"] == "pdf"
    assert (
        updated["kind"] == "material"
        and updated["processing"]["text_source_kind"] == "material_text"
    )
    with engine.connect() as conn:
        prepared = conn.scalar(
            sa.select(uploads.c.prepared).where(uploads.c.id == UUID(item["id"]))
        )
    pages = prepared["pdf_locations"]
    assert [part["page"] for part in pages] == [1, 3]
    assert [
        prepared["text"][part["start_offset"] : part["end_offset"]].strip() for part in pages
    ] == ["Calibration at low temperature.", "Final instrument readings."]
    assert [span["source_locator"] for span in prepared["segments"]] == [
        {"kind": "page", "page_number": 1},
        {"kind": "page", "page_number": 3},
    ]
    assert client.get(root).json()["data"]["default_knowledge_version_id"] is None


@pytest.mark.parametrize(
    "reason",
    [
        "corrupt_content",
        "encrypted_content",
        "no_usable_text",
        "parser_unavailable",
        "safety_limit",
    ],
)
def test_pdf_material_records_failure_without_text(subject, monkeypatch, reason):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    if reason == "corrupt_content":
        raw = b"%PDF-1.7\ninvalid-content"
    elif reason == "encrypted_content":
        raw = material_pdf_file("Confidential sample.", encrypted=True)
    elif reason == "no_usable_text":
        raw = material_pdf_file(None, scanned=True)
    else:
        raw = material_pdf_file("Visible report.")
        if reason == "parser_unavailable":
            monkeypatch.setenv("RPB_PDF_RUNNER", "docker")

            def unavailable(script, content, *, runner):
                assert script and content == raw and runner == "docker"
                return {"reason": reason, "text": None, "segments": []}

            monkeypatch.setattr(pdf_processing, "isolated", unavailable)
        else:
            monkeypatch.setattr(
                material_pdf,
                "parse_pdf",
                lambda _: {"reason": reason, "text": None, "segments": []},
            )
    accepted = upload(client, headers, root, raw)
    assert accepted.status_code == 202, accepted.text
    receipt = accepted.json()["data"]
    assert prepare_one(engine)
    task = client.get(receipt["task"]["status_url"]).json()["data"]
    assert task["execution_status"] == "failed"
    assert task["error"]["code"] == "VALIDATION_FILE_UNREADABLE"
    assert str(raw) not in task["error"]["message"]
    item = client.get(
        root + "/construction-workspace/supplements/" + receipt["supplement"]["id"]
    ).json()["data"]
    assert item["processing"] == {
        "status": "failed",
        "failure_reason": reason,
        "text_source_kind": None,
        "participates_in_knowledge": False,
    }
    assert item["preparation_notices"][0]["reason"] == reason
    assert item["processing_basis"]["text_revision_id"] is None
    assert not item["metadata_candidates"]
    with engine.connect() as conn:
        assert conn.scalar(sa.select(uploads.c.prepared)) is None
    assert client.get(root).json()["data"]["default_knowledge_version_id"] is None


@pytest.mark.parametrize("interleaving", ["revoke", "replace", "second_worker"])
def test_pdf_material_preparation_rechecks_authority_and_bytes(subject, monkeypatch, interleaving):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    original = material_pdf_file("Calibration result.")
    receipt = upload(client, headers, root, original).json()["data"]
    parse = material_pdf.parse_pdf
    calls = []

    def after_parse(raw):
        calls.append(raw)
        result = parse(raw)
        if interleaving == "second_worker":
            assert not prepare_one(engine)
            return result
        with engine.begin() as conn:
            assert conn.scalar(
                sa.select(sa.func.pg_try_advisory_xact_lock(ACCOUNT_GOVERNANCE_LOCK))
            )
            if interleaving == "revoke":
                conn.execute(
                    projects.update().values(authority_epoch=projects.c.authority_epoch + 1)
                )
            else:
                conn.execute(
                    uploads.update().values(content=material_pdf_file("Substituted result."))
                )
        return result

    monkeypatch.setattr(material_pdf, "parse_pdf", after_parse)
    assert prepare_one(engine)
    assert calls == [original]
    with engine.connect() as conn:
        state = conn.execute(
            sa.select(uploads.c.task, uploads.c.prepared).where(
                uploads.c.id == UUID(receipt["supplement"]["id"])
            )
        ).one()
    if interleaving == "second_worker":
        assert state.task["execution_status"] == "succeeded"
        assert state.prepared["text"].strip() == "Calibration result."
    else:
        assert state.prepared is None
        assert state.task["execution_status"] == (
            "cancelled" if interleaving == "revoke" else "failed"
        )
    assert client.get(root).json()["data"]["default_knowledge_version_id"] is None
