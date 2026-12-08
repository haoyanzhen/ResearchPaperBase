"""Verify the YAML HTTP registration and preparation boundary."""

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_project_commands import signed_in
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.txt_supplements import prepare_one, uploads


@pytest.mark.parametrize("extension", ["YAML", "YML"])
def test_yaml_upload_diagnostics_and_empty_preparation(subject, extension):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    supplements = root + "/construction-workspace/supplements"

    def upload(raw):
        return client.post(
            supplements + "/upload",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            data={"kind": "material", "title": "观测资料"},
            files={"file": (f"observations.{extension}", raw, "application/octet-stream")},
        )

    for raw, status, code in (
        (b"readings: [test-marker", 422, "VALIDATION_FILE_UNREADABLE"),
        (b"readings: !private test-marker", 422, "VALIDATION_FILE_UNREADABLE"),
        (b"name,reading\ntest-marker,2", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
    ):
        rejected = upload(raw)
        assert rejected.status_code == status, rejected.text
        assert rejected.json()["error"]["code"] == code
        assert "test-marker" not in rejected.text
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0

    accepted = upload(b"# No YAML document\r\n")
    assert accepted.status_code == 202, accepted.text
    receipt = accepted.json()["data"]
    assert prepare_one(engine)
    task = client.get(receipt["task"]["status_url"]).json()["data"]
    assert task["execution_status"] == "failed"
    item = client.get(supplements + "/" + receipt["supplement"]["id"]).json()["data"]
    assert item["processing"]["status"] == "failed"
    assert item["processing"]["failure_reason"] == "no_usable_text"
    assert item["processing"]["participates_in_knowledge"] is False
    assert item["processing_basis"]["text_revision_id"] is None
    assert not item["metadata_candidates"]
    assert client.get(root).json()["data"]["default_knowledge_version_id"] is None


def test_yaml_cross_suffix_title_conflict_and_original_file_access(subject):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    supplements = root + "/construction-workspace/supplements"

    def upload(filename, raw):
        response = client.post(
            supplements + "/upload",
            headers=headers | {"Idempotency-Key": str(uuid4())},
            data={"kind": "material", "title": "低温观测"},
            files={"file": (filename, raw, "application/octet-stream")},
        )
        assert response.status_code == 202, response.text
        return response.json()["data"]["supplement"]

    def confirm(item):
        url = supplements + "/" + item["id"]
        view = client.get(url).json()["data"]
        return post(
            client,
            headers,
            url + "/confirm",
            {
                "expected_revision": view["revision"],
                "confirmation_token": view["confirmations"][0]["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        )

    source = "# 注释\r\n读数: 1_200\r\n"
    original = b"\xef\xbb\xbf" + source.encode()
    primary = upload("observations.YML", original)
    assert prepare_one(engine)
    with engine.connect() as conn:
        prepared = conn.scalar(
            sa.select(uploads.c.prepared).where(uploads.c.id == UUID(primary["id"]))
        )
    [span] = prepared["segments"]
    assert prepared["text"] == source
    assert source[span["start_offset"] : span["end_offset"]] == source
    access = client.get(
        supplements + "/" + primary["id"] + "/file-access",
        params={"document_asset_id": primary["document_refs"][0]},
    )
    assert access.status_code == 200, access.text
    file = access.json()["data"]
    assert file["media_type"] == "application/yaml"
    downloaded = client.get(file["download_url"])
    assert downloaded.content == original
    assert downloaded.headers["Content-Type"] == "application/yaml"
    assert downloaded.headers["Content-Disposition"].endswith('.yml"')
    assert downloaded.headers["X-Content-Type-Options"] == "nosniff"
    other, _ = signed_in(engine, name="OtherUser")
    assert other.get(file["download_url"]).status_code == 404

    assert confirm(primary).status_code == 200
    conflict = upload("other.yaml", b"reading: 300")
    assert prepare_one(engine)
    rejected = confirm(conflict)
    assert rejected.status_code == 409, rejected.text
    assert rejected.json()["error"]["details"]["reason"] == "same_title_different_text"
    assert client.get(root).json()["data"]["default_knowledge_version_id"] is None
