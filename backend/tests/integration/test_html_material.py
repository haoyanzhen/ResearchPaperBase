"""HTML receipt, preparation, title scope and inert original downloads."""

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_project_commands import signed_in
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.txt_supplements import prepare_one, uploads


@pytest.mark.parametrize("extension", ["html", "htm"])
def test_html_registration_and_confirmation_format_group(
    subject,  # noqa: F811
    extension,
):
    client, headers, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"
    alternate = "htm" if extension == "html" else "html"
    raw = b"\xef\xbb\xbf<html><body><p>Measured &amp; checked.</p>\r\n</body></html>"

    def upload(suffix, content=raw, key=None, *, title="观测"):
        return client.post(
            path + "/upload",
            headers=headers | {"Idempotency-Key": key or str(uuid4())},
            data={"kind": "material", "title": title},
            files={"file": (f"observations.{suffix}", content, "application/octet-stream")},
        )

    def confirm(item_id):
        url = path + "/" + item_id
        item = client.get(url).json()["data"]
        return post(
            client,
            headers,
            url + "/confirm",
            {
                "expected_revision": item["revision"],
                "confirmation_token": item["confirmations"][0]["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        )

    for content, status in (
        (b"a,b\r\n1,2\r\n", 415),
        (b"a\tb\n1\t2", 415),
        (b'sample,notes\nA,"<p>Observation</p>"\nB,"Keep unchanged"\n', 415),
        (b"<p>A</p>\t1\n<p>B</p>\t2", 415),
        (b"ordinary text, no HTML", 415),
        (b"<svg><title>Image</title></svg>", 415),
        (b"<p>\xff</p>", 422),
        (b"<p>binary\x00</p>", 422),
    ):
        assert upload(extension, content).status_code == status
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0

    key = str(uuid4())
    registered = upload(extension.upper(), key=key)
    assert registered.status_code == 202, registered.text
    data = registered.json()["data"]
    assert upload(extension, key=key).json()["data"] == data
    assert upload(alternate, key=key).status_code == 409
    item = data["supplement"]
    detail = path + "/" + item["id"]
    response = client.get(
        detail + "/file-access", params={"document_asset_id": item["document_refs"][0]}
    )
    assert response.status_code == 200
    access = response.json()["data"]
    assert access["media_type"] == "text/html"
    assert access["filename"].endswith("." + extension)
    download = client.get(access["download_url"])
    assert download.content == raw
    assert download.headers["Content-Type"] == "text/html; charset=utf-8"
    assert download.headers["Content-Disposition"] == f'attachment; filename="{access["filename"]}"'
    assert download.headers["Content-Security-Policy"] == "sandbox; default-src 'none'"
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert download.headers["Cache-Control"] == "no-store"
    other, _ = signed_in(engine, name="OtherUser")
    assert other.get(access["download_url"]).status_code == 404

    assert prepare_one(engine)
    assert client.get(data["task"]["status_url"]).json()["data"]["execution_status"] == "succeeded"
    with engine.connect() as conn:
        prepared = conn.scalar(
            sa.select(uploads.c.prepared).where(uploads.c.id == UUID(item["id"]))
        )
    assert prepared["text"] == "Measured & checked."
    [segment] = prepared["segments"]
    assert (segment["start_offset"], segment["end_offset"]) == (0, len("Measured & checked."))
    assert confirm(item["id"]).status_code == 200

    conflicting = upload(alternate, b"<p>Different measurement.</p>").json()["data"]["supplement"]
    assert prepare_one(engine)
    refusal = confirm(conflicting["id"])
    assert refusal.status_code == 409
    assert refusal.json()["error"]["details"]["reason"] == "same_title_different_text"
    assert client.get(path + "/" + conflicting["id"]).json()["data"]["confirmation_status"] == (
        "unconfirmed"
    )

    plain = upload("txt", b"A different plain-text asset.").json()["data"]["supplement"]
    assert prepare_one(engine)
    assert confirm(plain["id"]).status_code == 200
