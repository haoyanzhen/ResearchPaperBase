# ruff: noqa: F811
"""Human original-version graph/file navigation against real sealed publication."""

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from test_account_auth import ORIGIN, csrf, login, register
from test_incremental_graph_view import Extractor
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort, accepted_full_text_run, accepted_vector_run  # noqa: F401
from test_project_commands import create
from test_search_terms import subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.knowledge_tables import heads


def test_published_asset_lists_preserve_query_and_access_rules(
    subject, accepted_full_text_run, tmp_path
):
    client, _, root, app, engine, _ = subject
    actor = accepted_full_text_run[0][0]
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    with engine.connect() as conn:
        version = str(conn.scalar(sa.select(heads.c.version_id)))

    anonymous = TestClient(app, base_url=ORIGIN)
    other = TestClient(app, base_url=ORIGIN)
    assert register(other, csrf(other), "Bob", "bob@example.invalid").status_code == 201
    assert login(other, csrf(other), "Bob").status_code == 200
    other_project = create(other, csrf(other)).json()["data"]["id"]
    other_root = "/api/v1/projects/" + other_project

    def denied(response, status, code):
        assert response.status_code == status, response.text
        assert response.json()["error"]["code"] == code

    for kind in ("papers", "materials"):
        url = f"{root}/{kind}"
        result = client.get(url, headers={"X-Expected-Actor": str(actor)})
        assert result.status_code == 200, result.text
        payload = result.json()
        assert set(payload["meta"]) == {"request_id", "next_cursor", "has_more"}
        assert payload["meta"]["next_cursor"] is None and payload["meta"]["has_more"] is False
        assert payload["data"]["knowledge_version_id"] == version
        assert len(payload["data"]["items"]) == (1 if kind == "papers" else 0)
        assert (
            client.get(url, params={"knowledge_version_id": version}).json()["data"]
            == payload["data"]
        )
        denied(anonymous.get(url), 401, "AUTH_SESSION_INVALID")
        denied(
            client.get(url, headers={"X-Expected-Actor": str(uuid4())}),
            401,
            "AUTH_SESSION_INVALID",
        )
        denied(other.get(url), 404, "PERMISSION_RESOURCE_UNAVAILABLE")
        denied(other.get(f"{other_root}/{kind}"), 404, "PERMISSION_RESOURCE_UNAVAILABLE")
        denied(
            other.get(f"{other_root}/{kind}", params={"knowledge_version_id": version}),
            404,
            "PERMISSION_RESOURCE_UNAVAILABLE",
        )
        denied(client.get(url, params={"unknown": "x"}), 400, "VALIDATION_BAD_REQUEST")
        for page_size in (0, 101):
            denied(client.get(url, params={"page_size": page_size}), 400, "VALIDATION_BAD_REQUEST")
        denied(client.get(url, params={"cursor": "invalid"}), 400, "VALIDATION_CURSOR_MISMATCH")


def test_published_original_file_access_download_and_missing(
    subject, accepted_full_text_run, tmp_path
):
    c, h, root, app, engine, _ = subject
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    with engine.connect() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
    asset = c.get(root + "/papers", params={"knowledge_version_id": str(version)}).json()["data"][
        "items"
    ][0]
    document = asset["document_refs"][0]
    path = root + "/papers/" + asset["id"] + "/file-access"
    params = {"knowledge_version_id": str(version), "document_asset_id": document}
    response = c.get(path, params=params)
    assert response.status_code == 200, response.text
    meta = response.json()["data"]
    download = c.get(meta["download_url"])
    assert download.content == accepted_full_text_run[2]
    assert download.headers["content-type"] == "application/pdf"
    assert download.headers["x-content-type-options"] == "nosniff"
    assert download.headers["cache-control"] == "no-store"
    assert download.headers["content-disposition"].startswith("attachment;")
    assert (
        c.get(root + "/papers/" + str(uuid4()) + "/file-access", params=params).status_code == 404
    )
    assert c.get(path, params={**params, "document_asset_id": str(uuid4())}).status_code == 404
    with engine.connect() as conn:
        obj = (
            conn.execute(sa.select(objects).where(objects.c.id == UUID(document))).mappings().one()
        )
    (tmp_path / str(obj["project_id"]) / str(obj["attempt_id"]) / document).unlink()
    assert c.get(meta["download_url"]).status_code == 410
    assert c.get(path, params=params).status_code == 410


def test_published_graph_focus_pagination_support_and_wrong_scope(
    subject, accepted_vector_run, tmp_path
):
    c, h, root, app, engine, _ = subject
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, Extractor()).run_once()
    with engine.connect() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
    asset = c.get(root + "/papers", params={"knowledge_version_id": str(version)}).json()["data"][
        "items"
    ][0]
    # Agent-private denial does not revoke the owner's original human read.
    from rpb.adapters.project import projects
    from rpb.adapters.search_terms import load, policy_view, save

    with engine.begin() as conn:
        project = conn.execute(sa.select(projects)).mappings().one()
        state = load(conn, project)
        assert policy_view(state, accepted_vector_run[0], project)["mode"] == "public_only"
        for source in state["sources"].values():
            source["classification"].update(
                classification="private", confirmation_status="confirmed", revision=str(uuid4())
            )
        save(conn, project, state)
    focus = asset["graph_refs"][0]
    params = {"knowledge_version_id": str(version), "focus_node_id": focus, "page_size": 1}
    from rpb.adapters.knowledge_graph_read import graph_page

    with engine.begin() as conn:
        graph_page(
            conn,
            app.state.research_store.files,
            UUID(root.rsplit("/", 1)[1]),
            version,
            accepted_vector_run[0],
            "test-secret",
            {"focus_node_id": UUID(focus), "page_size": 1},
        )
    r = c.get(root + "/graph", params=params)
    assert r.status_code == 200, r.text
    first = r.json()
    assert focus in {n["id"] for n in first["data"]["nodes"]}
    ids = []
    while True:
        for edge in first["data"]["edges"]:
            ids.append(edge["id"])
            assert focus in (edge["source"], edge["target"])
            for eid in edge["evidence_ids"]:
                resolved = c.get(
                    root + "/evidence/" + eid, params={"knowledge_version_id": str(version)}
                )
                assert resolved.status_code == 200, resolved.text
                assert resolved.json()["data"]["knowledge_version_id"] == str(version)
        cursor = first["meta"]["next_cursor"]
        if not cursor:
            break
        assert c.get(
            root + "/graph", params={**params, "focus_node_id": str(uuid4()), "cursor": cursor}
        ).status_code in (400, 404)
        first = c.get(root + "/graph", params={**params, "cursor": cursor}).json()
    assert len(ids) == len(set(ids)) and ids
    assert (
        c.get(root + "/graph", params={**params, "focus_node_id": str(uuid4())}).status_code == 404
    )
    assert (
        c.get(
            root + "/evidence/" + str(uuid4()), params={"knowledge_version_id": str(version)}
        ).status_code
        == 404
    )


@pytest.mark.parametrize("action", ["archive", "delete", "disable"])
def test_download_url_rechecks_project_governance(
    subject, accepted_full_text_run, tmp_path, action
):
    from test_project_maintenance import archive, confirmed, delete, preview

    c, h, root, app, engine, _ = subject
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    assert FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph()).run_once()
    with engine.connect() as conn:
        version = conn.scalar(sa.select(heads.c.version_id))
    asset = c.get(root + "/papers", params={"knowledge_version_id": str(version)}).json()["data"][
        "items"
    ][0]
    meta = c.get(
        root + "/papers/" + asset["id"] + "/file-access",
        params={
            "knowledge_version_id": str(version),
            "document_asset_id": asset["document_refs"][0],
        },
    ).json()["data"]
    if action == "disable":
        from rpb.adapters.account import accounts

        with engine.begin() as conn:
            conn.execute(
                accounts.update()
                .where(accounts.c.id == accepted_full_text_run[0][0])
                .values(enabled=False)
            )
    else:
        project = c.get(root).json()["data"]
        pre = preview(c, h, root, project, action).json()["data"]
        result = (archive if action == "archive" else delete)(c, h, root, confirmed(pre))
        assert result.status_code == (200 if action == "archive" else 204)
    downloaded = c.get(meta["download_url"])
    if action == "archive":
        assert downloaded.status_code == 200 and downloaded.content == accepted_full_text_run[2]
    else:
        assert downloaded.status_code == (401 if action == "disable" else 404)
        assert downloaded.content != accepted_full_text_run[2]
    for kind in ("papers", "materials"):
        result = c.get(f"{root}/{kind}", params={"knowledge_version_id": str(version)})
        assert result.status_code == {"archive": 200, "delete": 404, "disable": 401}[action]
        if action == "archive":
            assert result.json()["data"]["knowledge_version_id"] == str(version)
        else:
            assert (
                result.json()["error"]["code"]
                == {
                    "delete": "PERMISSION_RESOURCE_UNAVAILABLE",
                    "disable": "AUTH_ACCOUNT_DISABLED",
                }[action]
            )
