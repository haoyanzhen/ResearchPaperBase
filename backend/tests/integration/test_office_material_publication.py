"""Publish the four explicitly supplied Office samples against isolated storage."""

import hashlib
import json
import os
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4
from zipfile import ZipFile

import olefile
import pytest
import sqlalchemy as sa
from jsonschema import Draft202012Validator, FormatChecker
from test_account_auth import SPEC
from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_material_analysis import MANUAL, candidate, setup_txt, view
from test_paper_analysis import manual
from test_paper_processing import confirm
from test_paper_screening import classify
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import graph_supports
from rpb.adapters.knowledge_evidence import register
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.knowledge_table_storage import table_manifests
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.material_office import extract_office_material
from rpb.adapters.run_tables import runs
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import prepare_one


@pytest.fixture
def office_samples(monkeypatch):
    manifest = os.environ.get("OFFICE_TEST_SAMPLE_MANIFEST")
    if manifest is None:
        pytest.skip("real Office acceptance requires the explicitly supplied sample manifest")
    if converter := os.environ.get("OFFICE_TEST_SOFFICE"):
        monkeypatch.setenv("RPB_OFFICE_SOFFICE", converter)
    data = json.loads(Path(manifest).read_bytes())
    records = [
        data["word"]["original_doc"],
        data["word"]["derived_docx"],
        data["powerpoint"]["derived_ppt"],
        data["powerpoint"]["original_pptx"],
    ]
    return {Path(record["path"]).suffix[1:]: record for record in records}


@pytest.mark.parametrize(
    ("extension", "mime"),
    [
        ("doc", "application/msword"),
        ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        ("ppt", "application/vnd.ms-powerpoint"),
        ("pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation"),
    ],
)
def test_real_office_material_publication_and_historical_evidence(
    office_samples,
    subject,  # noqa: F811
    tmp_path,
    monkeypatch,
    extension,
    mime,
):
    record = office_samples[extension]
    raw = Path(record["path"]).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == record["sha256"]
    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    store = app.state.run_store
    store.first_publication_enabled = True
    files = ImmutableFileStore(tmp_path)
    app.state.research_store.files = files
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())

    def publish(suffix, raw, *, first=True):
        url, _, _ = setup_txt(
            c,
            h,
            root,
            store,
            engine,
            config["model_selection"],
            extension=suffix,
            raw=raw,
            classify_topic=first,
        )
        assert confirm(c, h, url)[0].status_code == 200
        assert manual(c, h, url, MANUAL, candidate(c, url)).status_code == 200
        for _ in range(2):
            result, *_ = confirm(c, h, url)
            assert result.status_code == 200, result.text
        from rpb.adapters import first_publication_worker

        original_failure = first_publication_worker.record_failure
        failures = []

        def capture_failure(*args):
            failures.append(args[-1])
            return original_failure(*args)

        with monkeypatch.context() as context:
            context.setattr(first_publication_worker, "record_failure", capture_failure)
            assert publisher.run_once()
        if failures:
            raise AssertionError("Office fixture publication failed") from failures[0]
        detail = view(c, url)
        assert detail["status"] == "succeeded", detail
        return view(c, root)["default_knowledge_version_id"]

    first = publish(extension, raw)
    assert first
    (published,) = c.get(root + "/materials", params={"knowledge_version_id": first}).json()[
        "data"
    ]["items"]
    assert published["content_format"] == extension
    assert published["analysis"] == MANUAL
    assert "slide_map_digest" not in published
    (document,) = published["document_refs"]
    file_url = root + "/files/" + document + "/download"

    with engine.connect() as conn:
        manifest = conn.scalar(sa.select(versions.c.manifest).where(versions.c.id == UUID(first)))
        (member,) = manifest["materials"]
        assert member["asset_revision"] == published["asset_revision"]
        text_id = UUID(member["objects"]["text"])
        obj = conn.execute(sa.select(objects).where(objects.c.id == text_id)).mappings().one()
        body = files.read(obj["project_id"], obj["attempt_id"], text_id, obj["sha256"]).decode()
        support = (
            conn.execute(
                sa.select(graph_supports)
                .where(
                    graph_supports.c.kind == "text",
                    graph_supports.c.view_id == UUID(manifest["graph_view_id"]),
                    graph_supports.c.text_revision_id == text_id,
                )
                .order_by(graph_supports.c.start_offset)
            )
            .mappings()
            .first()
        )
    assert support is not None
    if extension.startswith("pp"):
        assert "DeepSeek" in body
        assert [loc["page"] for loc in obj["locators"]] == list(range(1, 22))
    else:
        assert "table s1" in body.casefold()
        assert obj["locators"] == [{"start_offset": 0, "end_offset": len(body), "page": None}]
        with engine.connect() as conn:
            table_proof = conn.scalar(
                sa.select(table_manifests.c.body).where(
                    table_manifests.c.text_revision_id == text_id
                )
            )
        assert table_proof["pdf_digest"] == record["sha256"]
        assert table_proof["text_revision"] == str(text_id)
        (native_table,) = table_proof["tables"]
        assert len(native_table["grid"]["row_ids"]) == 22
        assert native_table["grid"]["column_count"] == 5
        (caption,) = [r for r in native_table["regions"] if r["kind"] == "caption"]
        assert body[caption["start"] : caption["end"]].startswith("Table S1.")
    graph_reference = root + "/evidence/" + str(support["id"])

    def read_reference(url, version):
        response = c.get(url, params={"knowledge_version_id": version})
        assert response.status_code == 200, response.text
        ref = response.json()["data"]
        assert ref["document_asset_id"] == document
        assert ref["knowledge_version_id"] == first
        assert ref["asset_revision"] == published["asset_revision"]
        assert ref["asset_kind"] == "material"
        start, end = ref["locator"]["start_offset"], ref["locator"]["end_offset"]
        assert ref["excerpt"] == body[start:end] and ref["excerpt"].strip()
        assert "source_pages" not in ref
        if extension.startswith("pp"):
            assert ref["source_slides"] == sorted(
                {
                    loc["page"]
                    for loc in obj["locators"]
                    if loc["start_offset"] < end and loc["end_offset"] > start
                }
            )
            assert 1 in ref["source_slides"]
        else:
            assert "source_slides" not in ref
        Draft202012Validator(
            {
                "$ref": "#/components/schemas/ResolvedPublishedEvidence",
                "components": SPEC["components"],
            },
            format_checker=FormatChecker(),
        ).validate(ref)
        return ref

    # Check the route used by graph evidence, then the registered text reference
    # resolved by the same API for Review and Research outputs.
    graph = read_reference(graph_reference, first)
    registered = {
        k: value
        for k, value in graph.items()
        if k not in {"resolution", "excerpt", "source_slides", "direction", "endpoint_mentions"}
    }
    registered["id"] = str(uuid4())
    with engine.begin() as conn:
        register(
            conn,
            obj["project_id"],
            UUID(first),
            [{"evidence": registered, "excerpt": graph["excerpt"]}],
        )
    text_reference = root + "/evidence/" + registered["id"]
    assert read_reference(text_reference, first)["excerpt"] == graph["excerpt"]

    next_version = publish(
        "txt", b"A later knowledge version records a different observation.", first=False
    )
    assert next_version and next_version != first
    workspace = root + "/construction-workspace"
    preview = post(
        c,
        h,
        workspace + "/association-clear-preview",
        {
            "expected_revision": view(c, workspace)["revision"],
            "selection": {
                "scope": "selected",
                "targets": [{"kind": "material", "id": published["id"]}],
            },
        },
        str(uuid4()),
    )
    assert preview.status_code == 200, preview.text
    validated = preview.json()["data"]
    removed = post(
        c,
        h,
        workspace + "/association-clear-confirm",
        {
            "expected_revision": view(c, workspace)["revision"],
            "confirmation_token": validated["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in validated["risks"]],
        },
        str(uuid4()),
    )
    assert removed.status_code == 202, removed.text
    assert publisher.run_once()
    latest = view(c, root)["default_knowledge_version_id"]
    assert latest not in {None, first, next_version}
    assert c.get(file_url, params={"knowledge_version_id": latest}).status_code == 409
    for url in (graph_reference, text_reference):
        assert c.get(url, params={"knowledge_version_id": latest}).status_code == 404
        assert read_reference(url, first)["excerpt"] == graph["excerpt"]
    historical = c.get(file_url, params={"knowledge_version_id": first})
    assert historical.status_code == 200
    assert historical.headers["content-type"] == mime
    assert historical.headers["content-disposition"].endswith(f'.{extension}"')
    assert historical.content == raw
    with engine.connect() as conn:
        attachment = (
            conn.execute(sa.select(objects).where(objects.c.id == UUID(document))).mappings().one()
        )
    (tmp_path / str(obj["project_id"]) / str(attachment["attempt_id"]) / document).unlink()
    for url in (graph_reference, text_reference):
        assert c.get(url, params={"knowledge_version_id": first}).status_code == 410


@pytest.mark.parametrize(
    ("extension", "name", "offset", "size"),
    [("doc", "WordDocument", 10, 2), ("ppt", "Current User", 12, 4)],
)
def test_legacy_office_detects_the_original_encryption_indicator(
    office_samples, tmp_path, monkeypatch, extension, name, offset, size
):
    original = Path(office_samples[extension]["path"]).read_bytes()
    monkeypatch.setenv("RPB_OFFICE_SOFFICE", str(tmp_path / "missing"))
    assert extract_office_material(original, extension)["reason"] == "parser_unavailable"
    protected = tmp_path / ("protected." + extension)
    protected.write_bytes(original)
    with olefile.OleFileIO(protected, write_mode=True) as compound:
        with compound.openstream(name) as stream:
            data = bytearray(stream.read())
        flag = (
            int.from_bytes(data[offset : offset + size], "little") | 0x0100
            if extension == "doc"
            else 0xF3D1C4DF
        )
        data[offset : offset + size] = flag.to_bytes(size, "little")
        compound.write_stream(name, bytes(data))
    assert extract_office_material(protected.read_bytes(), extension) == {
        "reason": "encrypted_content",
        "text": None,
        "segments": [],
    }


def test_word_unmatched_table_caption_keeps_publication_gate(subject, tmp_path):  # noqa: F811
    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    store = app.state.run_store
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr(
            "[Content_Types].xml",
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Override PartName="/word/document.xml" ContentType='
            '"application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
            "</Types>",
        )
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            "<w:body><w:p><w:r><w:t>Table 1. Missing rows</w:t></w:r></w:p></w:body></w:document>",
        )

    def no_embedding(_):
        pytest.fail("Unmatched Word table candidate must block before embeddings")

    publisher = FirstPublicationWorker(store, tmp_path, no_embedding, EmptyGraph())
    url, _, _ = setup_txt(
        c, h, root, store, engine, config["model_selection"], extension="docx", raw=data.getvalue()
    )
    assert confirm(c, h, url)[0].status_code == 200
    assert manual(c, h, url, MANUAL, candidate(c, url)).status_code == 200
    for _ in range(2):
        assert confirm(c, h, url)[0].status_code == 200
    assert publisher.run_once()
    assert view(c, url)["status"] == "failed"
    assert candidate(c, url)["analysis"] == MANUAL
    assert view(c, root)["default_knowledge_version_id"] is None
    with engine.connect() as conn:
        run = conn.scalar(sa.select(runs.c.payload).where(runs.c.id == UUID(url.rsplit("/", 1)[1])))
        assert run["table_structure_review"]["status"] == "pending"
        (asset,) = run["table_structure_review"]["assets"]
        assert len(asset["candidates"]) == 1


def test_real_office_formats_can_be_appended_together_to_existing_knowledge(
    office_samples,
    subject,  # noqa: F811
    tmp_path,
):
    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    store = app.state.run_store
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    selection = config["model_selection"]
    initial, _, _ = setup_txt(c, h, root, store, engine, selection)
    assert confirm(c, h, initial)[0].status_code == 200
    assert manual(c, h, initial, MANUAL, candidate(c, initial)).status_code == 200
    for _ in range(2):
        assert confirm(c, h, initial)[0].status_code == 200
    assert publisher.run_once()
    original = view(c, root)["default_knowledge_version_id"]
    assert original

    workspace = root + "/construction-workspace"
    uploads = []
    for extension, record in office_samples.items():
        raw = Path(record["path"]).read_bytes()
        response = c.post(
            workspace + "/supplements/upload",
            headers=h | {"Idempotency-Key": str(uuid4())},
            data={"kind": "material", "title": "Office 验证原件"},
            files={"file": ("original." + extension, raw)},
        )
        assert response.status_code == 202, response.text
        supplement = response.json()["data"]["supplement"]
        classify(c, h, root, supplement["document_refs"][0])
        assert prepare_one(engine)
        path = workspace + "/supplements/" + supplement["id"]
        prepared = view(c, path)
        (proof,) = prepared["confirmations"]
        result = post(
            c,
            h,
            path + "/confirm",
            {
                "expected_revision": prepared["revision"],
                "confirmation_token": proof["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        )
        assert result.status_code == 200, result.text
        uploads.append(supplement["id"])
    response = post(
        c,
        h,
        root + "/construction-runs",
        {"mode": "revision_only", "supplement_ids": uploads, "model_selection": selection},
        str(uuid4()),
    )
    assert response.status_code == 202, response.text
    url = root + "/construction-runs/" + response.json()["data"]["run"]["id"]
    assert RunWorker(store, object()).run_once()
    assert confirm(c, h, url)[0].status_code == 200
    items = view(c, url)["material_candidates"]
    assert len(items) == 4 and all(item["state"] == "available" for item in items)
    for item in items:
        saved = manual(c, h, url, MANUAL, item)
        assert saved.status_code == 200, saved.text
    for _ in range(2):
        result, *_ = confirm(c, h, url)
        assert result.status_code == 200, result.text
    assert publisher.run_once()
    current = view(c, root)["default_knowledge_version_id"]
    assert current and current != original, view(c, url)
    current_items = c.get(root + "/materials", params={"knowledge_version_id": current}).json()[
        "data"
    ]["items"]
    assert len(current_items) == 5
    assert {item["content_format"] for item in current_items} == {"txt", *office_samples}
    assert (
        len(
            c.get(root + "/materials", params={"knowledge_version_id": original}).json()["data"][
                "items"
            ]
        )
        == 1
    )
    for item in current_items:
        extension = item["content_format"]
        if extension == "txt":
            continue
        (document,) = item["document_refs"]
        download = c.get(
            root + "/files/" + document + "/download", params={"knowledge_version_id": current}
        )
        assert download.status_code == 200
        assert hashlib.sha256(download.content).hexdigest() == office_samples[extension]["sha256"]
