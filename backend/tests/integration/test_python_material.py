"""Check static Python source registration and access through the project API."""

from uuid import UUID, uuid4

import sqlalchemy as sa
from test_project_commands import signed_in
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.txt_supplements import prepare_one, uploads


def test_python_material_registration_and_offsets(subject):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"
    body = "# coding: latin-1\r\nprint('mesuré')\r\n"
    raw = body.encode("latin-1")

    def upload(payload, name="source.PY", key=None):
        return client.post(
            path + "/upload",
            headers=headers | {"Idempotency-Key": key or str(uuid4())},
            data={"kind": "material", "title": "观测代码"},
            files={"file": (name, payload, "application/octet-stream")},
        )

    def confirm(item):
        url = path + "/" + item["id"]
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

    for payload, status, code in [
        (b"time,reading\n9:00,18\n", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b"time\treading\n9:00\t18\n", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b"PK\x03\x04\x00", 422, "VALIDATION_FILE_UNREADABLE"),
        (b"# coding: secret-invalid-codec\nvalue = 1\n", 422, "VALIDATION_FILE_UNREADABLE"),
    ]:
        result = upload(payload)
        assert result.status_code == status, result.text
        assert result.json()["error"]["code"] == code
        assert "secret-invalid-codec" not in result.text
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0

    key = str(uuid4())
    response = upload(raw, key=key)
    assert response.status_code == 202, response.text
    receipt = response.json()["data"]
    assert upload(raw, "source.py", key).json()["data"] == receipt
    item = receipt["supplement"]
    access = client.get(
        path + "/" + item["id"] + "/file-access",
        params={"document_asset_id": item["document_refs"][0]},
    ).json()["data"]
    download = client.get(access["download_url"])
    assert download.content == raw
    assert download.headers["Content-Type"] == "application/octet-stream"
    assert download.headers["Content-Disposition"] == f'attachment; filename="{access["filename"]}"'
    assert access["filename"].endswith(".py")
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    other, _ = signed_in(engine, name="OtherUser")
    assert other.get(access["download_url"]).status_code == 404

    assert prepare_one(engine)
    with engine.connect() as conn:
        prepared = conn.scalar(
            sa.select(uploads.c.prepared).where(uploads.c.id == UUID(item["id"]))
        )
    assert prepared["text"] == body
    [segment] = prepared["segments"]
    assert body[segment["start_offset"] : segment["end_offset"]] == body
    assert confirm(item).status_code == 200

    other_group = upload(body.encode(), "source.txt").json()["data"]["supplement"]
    assert prepare_one(engine)
    assert confirm(other_group).status_code == 200
    conflict = upload(b"reading = 42\n").json()["data"]["supplement"]
    assert prepare_one(engine)
    failed = confirm(conflict)
    assert failed.status_code == 409
    assert failed.json()["error"]["details"]["reason"] == "same_title_different_text"

    blank = upload(b" \r\n\t").json()["data"]
    assert prepare_one(engine)
    assert client.get(blank["task"]["status_url"]).json()["data"]["execution_status"] == "failed"
    table_shaped_code = b"x, y = (1, 2)\na, b = (3, 4)\n"
    assert upload(table_shaped_code).status_code == 202
    assert prepare_one(engine)
    assert client.get(root).json()["data"]["default_knowledge_version_id"] is None
