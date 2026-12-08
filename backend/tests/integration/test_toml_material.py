"""Exercise TOML registration and preparation at the Project boundary."""

from uuid import UUID, uuid4

import sqlalchemy as sa
from test_project_commands import signed_in
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.material_toml import MAX_TOML_DEPTH
from rpb.adapters.txt_supplements import prepare_one, uploads


def test_toml_material_registration_preparation_and_download(subject):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"
    source = '[samples]\r\n"温度" = "低温观测🌞"\r\nvalue = 1_000\r\n'
    raw = b"\xef\xbb\xbf" + source.encode()

    def upload(suffix="TOML", content=raw, key=None):
        return client.post(
            path + "/upload",
            headers=headers | {"Idempotency-Key": key or str(uuid4())},
            data={"kind": "material", "title": "低温资料"},
            files={"file": (f"observations.{suffix}", content, "application/octet-stream")},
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

    cases = [
        (b"Time,Temperature\r\n9:00,18\r\n", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b"A\tB\n1\t2", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b'{"a":1}', 422, "VALIDATION_FILE_UNREADABLE"),
        (b"secret_value = [", 422, "VALIDATION_FILE_UNREADABLE"),
        (b'secret_value = "\xff"', 422, "VALIDATION_FILE_UNREADABLE"),
        (b"x." * MAX_TOML_DEPTH + b"value = 1", 422, "VALIDATION_FILE_UNREADABLE"),
        (
            b"first = "
            + b"[" * MAX_TOML_DEPTH
            + b"[0,1]"
            + b"]" * MAX_TOML_DEPTH
            + b"\nsecond = [2,3]\n",
            422,
            "VALIDATION_FILE_UNREADABLE",
        ),
    ]
    for content, status, code in cases:
        response = upload(content=content)
        assert response.status_code == status, response.text
        assert response.json()["error"]["code"] == code
        assert "secret_value" not in response.text
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0

    key = str(uuid4())
    response = upload(key=key)
    assert response.status_code == 202, response.text
    receipt = response.json()["data"]
    assert upload("toml", key=key).json()["data"] == receipt
    assert upload("txt", key=key).status_code == 409
    item = receipt["supplement"]
    access = client.get(
        path + "/" + item["id"] + "/file-access",
        params={"document_asset_id": item["document_refs"][0]},
    ).json()["data"]
    assert access["filename"].endswith(".toml")
    assert access["media_type"] == "application/toml"
    download = client.get(access["download_url"])
    assert download.content == raw
    assert download.headers["Content-Type"] == "application/toml"
    assert download.headers["Content-Disposition"] == f'attachment; filename="{access["filename"]}"'
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert download.headers["Cache-Control"] == "no-store"
    other, _ = signed_in(engine, name="OtherUser")
    assert other.get(access["download_url"]).status_code == 404

    assert prepare_one(engine)
    assert (
        client.get(receipt["task"]["status_url"]).json()["data"]["execution_status"] == "succeeded"
    )
    with engine.connect() as conn:
        prepared = conn.scalar(
            sa.select(uploads.c.prepared).where(uploads.c.id == UUID(item["id"]))
        )
    assert prepared["text"] == source
    [span] = prepared["segments"]
    assert source[span["start_offset"] : span["end_offset"]] == source
    assert confirm(item).status_code == 200

    conflict = upload(content=b"value = 2").json()["data"]["supplement"]
    assert prepare_one(engine)
    rejected = confirm(conflict)
    assert rejected.status_code == 409
    assert rejected.json()["error"]["details"]["reason"] == "same_title_different_text"

    for suffix, content in [("txt", raw), ("json", b'{"value":1}')]:
        distinct = upload(suffix, content).json()["data"]["supplement"]
        assert prepare_one(engine)
        assert confirm(distinct).status_code == 200

    whitespace = upload(content=b" \t\r\n").json()["data"]
    assert prepare_one(engine)
    task = client.get(whitespace["task"]["status_url"]).json()["data"]
    assert task["execution_status"] == "failed"
    assert client.get(root).json()["data"]["default_knowledge_version_id"] is None
