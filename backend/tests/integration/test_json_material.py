"""Structured text registration and safe byte-preserving downloads."""

from uuid import UUID, uuid4

import sqlalchemy as sa
from test_project_commands import signed_in
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.material_json import MAX_JSON_DEPTH
from rpb.adapters.txt_supplements import prepare_one, uploads


def test_json_registration_preparation_and_download(subject):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"
    source = '{\r\n  "低温观测": "材料完整🌞\u0085",\r\n  "value": 1.0200e-5\r\n}\r\n'
    raw = b"\xef\xbb\xbf" + source.encode()

    def upload(suffix, content=raw, key=None):
        return client.post(
            path + "/upload",
            headers=headers | {"Idempotency-Key": key or str(uuid4())},
            data={"kind": "material", "title": "低温资料"},
            files={"file": (f"observations.{suffix}", content, "application/octet-stream")},
        )

    def confirm(supplement):
        ident = supplement["id"]
        item = client.get(path + "/" + ident).json()["data"]
        return post(
            client,
            headers,
            path + "/" + ident + "/confirm",
            {
                "expected_revision": item["revision"],
                "confirmation_token": item["confirmations"][0]["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        )

    cases = [
        (b"Time,Temperature\r\n9:00,18\r\n", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b"A\tB\n1\t2", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b'"label","payload"\n"a","{""t"":1}"', 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b"{broken", 422, "VALIDATION_FILE_UNREADABLE"),
        (b'{"reading": NaN}', 422, "VALIDATION_FILE_UNREADABLE"),
        (b'{"secret_value": "\xff"}', 422, "VALIDATION_FILE_UNREADABLE"),
        (
            b"[" * (MAX_JSON_DEPTH + 1) + b"]" * (MAX_JSON_DEPTH + 1),
            422,
            "VALIDATION_FILE_UNREADABLE",
        ),
    ]
    for content, status, code in cases:
        result = upload("JSON", content)
        assert result.status_code == status, result.text
        assert result.json()["error"]["code"] == code
        assert "secret_value" not in result.text
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0

    key = str(uuid4())
    receipt = upload("JSON", key=key)
    assert receipt.status_code == 202, receipt.text
    result = receipt.json()["data"]
    assert upload("json", key=key).json()["data"] == result
    assert upload("txt", key=key).status_code == 422
    item = result["supplement"]
    access = client.get(
        path + "/" + item["id"] + "/file-access",
        params={"document_asset_id": item["document_refs"][0]},
    ).json()["data"]
    assert access["filename"].endswith(".json")
    assert access["media_type"] == "application/json"
    download = client.get(access["download_url"])
    assert download.content == raw
    assert download.headers["Content-Type"] == "application/json"
    assert download.headers["Content-Disposition"] == f'attachment; filename="{access["filename"]}"'
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert download.headers["Cache-Control"] == "no-store"
    other, _ = signed_in(engine, name="OtherUser")
    assert other.get(access["download_url"]).status_code == 404

    assert prepare_one(engine)
    assert (
        client.get(result["task"]["status_url"]).json()["data"]["execution_status"] == "succeeded"
    )
    with engine.connect() as conn:
        prepared = conn.scalar(
            sa.select(uploads.c.prepared).where(uploads.c.id == UUID(item["id"]))
        )
    assert prepared["text"] == source
    [span] = prepared["segments"]
    assert source[span["start_offset"] : span["end_offset"]] == source
    assert confirm(item).status_code == 200

    conflict = upload("json", b'{"value":2}').json()["data"]["supplement"]
    assert prepare_one(engine)
    ref = confirm(conflict)
    assert ref.status_code == 409 and ref.json()["error"]["details"]["reason"] == (
        "same_title_different_text"
    )

    plain = upload("txt", "独立的文本正文".encode()).json()["data"]["supplement"]
    assert prepare_one(engine)
    assert confirm(plain).status_code == 200

    shared = b'{"value":3}'
    shared_key = str(uuid4())
    assert upload("json", shared, shared_key).status_code == 202
    assert upload("txt", shared, shared_key).status_code == 409
