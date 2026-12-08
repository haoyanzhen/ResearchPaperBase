"""Check Notebook upload through the real API and isolated storage."""

import json
from uuid import UUID, uuid4

import sqlalchemy as sa
from test_project_commands import signed_in
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.txt_supplements import prepare_one, uploads


def notebook_file(*cells):
    return json.dumps(
        {"nbformat": 4, "nbformat_minor": 2, "metadata": {}, "cells": cells}, ensure_ascii=False
    )


def notebook_markdown(text):
    return {"cell_type": "markdown", "metadata": {}, "source": text}


def test_notebook_material_registration_and_offsets(subject):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"
    body = "观测🌞\r\n结论"
    raw = b"\xef\xbb\xbf" + notebook_file(notebook_markdown(["观测🌞\r\n", "结论"])).encode()

    def upload(content, filename="observations.IPYNB", key=None):
        return client.post(
            path + "/upload",
            headers=headers | {"Idempotency-Key": key or str(uuid4())},
            data={"kind": "material", "title": "Notebook 观测"},
            files={"file": (filename, content, "application/octet-stream")},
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
        (b"t,value\n2,7\n", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b"t\tvalue\n2\t7\n", 415, "VALIDATION_UNSUPPORTED_FORMAT"),
        (b'{"private_key":"hidden","cells":[]}', 422, "VALIDATION_FILE_UNREADABLE"),
        (b'{"cells": "\xff"}', 422, "VALIDATION_FILE_UNREADABLE"),
        (b"[" * 257 + b"0" + b"]" * 257, 422, "VALIDATION_FILE_UNREADABLE"),
    ]:
        failed = upload(payload)
        assert failed.status_code == status, failed.text
        assert failed.json()["error"]["code"] == code and "private_key" not in failed.text
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0

    key = str(uuid4())
    response = upload(raw, key=key)
    assert response.status_code == 202, response.text
    receipt = response.json()["data"]
    assert upload(raw, "observations.ipynb", key).json()["data"] == receipt
    assert upload(raw, "observations.json", key).status_code == 409
    item = receipt["supplement"]
    access = client.get(
        path + "/" + item["id"] + "/file-access",
        params={"document_asset_id": item["document_refs"][0]},
    ).json()["data"]
    download = client.get(access["download_url"])
    assert download.content == raw
    assert download.headers["Content-Type"] == "application/x-ipynb+json"
    assert download.headers["Content-Disposition"] == f'attachment; filename="{access["filename"]}"'
    assert access["filename"].endswith(".ipynb")
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert download.headers["Cache-Control"] == "no-store"
    other, _ = signed_in(engine, name="OtherUser")
    assert other.get(access["download_url"]).status_code == 404

    assert prepare_one(engine)
    with engine.connect() as conn:
        prepared = conn.scalar(
            sa.select(uploads.c.prepared).where(uploads.c.id == UUID(item["id"]))
        )
    assert prepared["text"] == "[单元格 1 · Markdown]\n" + body
    [span] = prepared["notebook_spans"]
    assert span["cell"] == 1 and span["kind"] == "markdown"
    assert prepared["text"][span["start_offset"] : span["end_offset"]] == body
    assert confirm(item).status_code == 200

    distinct = upload(raw, "observations.json").json()["data"]["supplement"]
    assert prepare_one(engine)
    assert confirm(distinct).status_code == 200
    conflict = upload(notebook_file(notebook_markdown("新正文")).encode()).json()["data"][
        "supplement"
    ]
    assert prepare_one(engine)
    rejected = confirm(conflict)
    assert rejected.status_code == 409
    assert rejected.json()["error"]["details"]["reason"] == "same_title_different_text"

    no_text = upload(notebook_file().encode()).json()["data"]
    assert prepare_one(engine)
    assert client.get(no_text["task"]["status_url"]).json()["data"]["execution_status"] == "failed"
    assert client.get(root).json()["data"]["default_knowledge_version_id"] is None
