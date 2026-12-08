"""Markup text registration and original download use the same Project authority as TXT."""

from uuid import uuid4

import pytest
import sqlalchemy as sa
from test_project_commands import signed_in
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.txt_supplements import prepare_one, uploads


@pytest.mark.parametrize(
    ("extension", "media_type", "raw"),
    [
        ("md", "text/markdown", b"\xef\xbb\xbf# Observations\r\n\r\n\xc2\xb5 = 1.\r\n"),
        ("rst", "text/x-rst", b"\xef\xbb\xbfObservations\r\n============\r\n\r\n\xc2\xb5 = 1.\r\n"),
    ],
)
def test_static_markup_registration_has_distinct_idempotency_and_exact_bytes(
    subject,  # noqa: F811
    extension,
    media_type,
    raw,
):
    client, headers, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"

    def upload(suffix, content=raw, key="markup-exact-upload"):
        return client.post(
            path + "/upload",
            headers=headers | {"Idempotency-Key": key},
            data={"kind": "material", "title": "观测"},
            files={"file": (f"observations.{suffix}", content, "application/octet-stream")},
        )

    for suffix, content, status in (
        (extension.upper(), b"a,b\r\n1,2\r\n", 415),
        (extension, b"a\tb\n1\t2", 415),
        (extension, b"binary\x00", 422),
        (extension, b"\xff", 422),
        ("csv", b"a,b\r\n1,2\r\n", 415),
    ):
        assert upload(suffix, content, str(uuid4())).status_code == status
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0
    result = upload(extension.upper())
    assert result.status_code == 202, result.text
    data = result.json()["data"]
    assert upload(extension).json()["data"] == data
    assert upload("txt").status_code == 409
    assert upload("rst" if extension == "md" else "md").status_code == 409
    item, task = data["supplement"], data["task"]
    detail = path + "/" + item["id"]
    access = client.get(
        detail + "/file-access", params={"document_asset_id": item["document_refs"][0]}
    )
    assert access.status_code == 200
    access = access.json()["data"]
    assert access["media_type"] == media_type and access["filename"].endswith("." + extension)
    download = client.get(access["download_url"])
    assert download.content == raw
    assert download.headers["Content-Type"] == media_type + "; charset=utf-8"
    assert download.headers["Content-Disposition"] == f'attachment; filename="{access["filename"]}"'
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert download.headers["Cache-Control"] == "no-store"
    other, _ = signed_in(engine, name="OtherUser")
    assert other.get(access["download_url"]).status_code == 404
    assert prepare_one(engine)
    assert client.get(task["status_url"]).json()["data"]["execution_status"] == "succeeded"
    item = client.get(detail).json()["data"]
    assert item["content_format"] == extension
    (metadata,) = item["metadata_candidates"]
    assert metadata["metadata"]["content_format"] == extension
    assert item["confirmation_status"] == "unconfirmed"
    assert (
        post(
            client,
            headers,
            detail + "/confirm",
            {
                "expected_revision": item["revision"],
                "confirmation_token": item["confirmations"][0]["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        ).status_code
        == 200
    )

    conflict = upload("txt", b"another text", "markup-group-conflict").json()["data"]["supplement"]
    assert prepare_one(engine)
    url = path + "/" + conflict["id"]
    conflict = client.get(url).json()["data"]
    refused = post(
        client,
        headers,
        url + "/confirm",
        {
            "expected_revision": conflict["revision"],
            "confirmation_token": conflict["confirmations"][0]["confirmation_token"],
            "acknowledged_risk_ids": [],
        },
        str(uuid4()),
    )
    assert refused.status_code == 409
    assert refused.json()["error"]["details"]["reason"] == "same_title_different_text"
    assert client.get(url).json()["data"]["confirmation_status"] == "unconfirmed"
