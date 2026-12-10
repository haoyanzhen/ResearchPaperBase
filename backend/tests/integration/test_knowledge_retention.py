from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import DBAPIError
from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_material_analysis import setup_txt
from test_mixed_publication_failure import accept_material
from test_paper_supplements import read
from test_research_worker import send
from test_search_terms import post
from test_search_terms import subject as subject

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_build_tables import graph_nodes, publication_events, vector_members
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.knowledge_retention import expiration, reclaim_files, sweep
from rpb.adapters.knowledge_retention_report import assess
from rpb.adapters.knowledge_retention_tables import retention
from rpb.adapters.knowledge_tables import heads, versions


def test_calendar_month_expiration_clamps_end_of_month():
    assert expiration(datetime(2024, 1, 31, 12, tzinfo=UTC), 1) == datetime(
        2024, 2, 29, 12, tzinfo=UTC
    )


def remove_material(c, h, root, identity):
    workspace = root + "/construction-workspace"
    revision = read(c, workspace)["revision"]
    preview = post(
        c,
        h,
        workspace + "/association-clear-preview",
        {
            "expected_revision": revision,
            "selection": {"scope": "selected", "targets": [{"kind": "material", "id": identity}]},
        },
        str(uuid4()),
    )
    assert preview.status_code == 200, preview.text
    proof = preview.json()["data"]
    accepted = post(
        c,
        h,
        workspace + "/association-clear-confirm",
        {
            "expected_revision": revision,
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in proof["risks"]],
        },
        str(uuid4()),
    )
    assert accepted.status_code == 202, accepted.text


def test_retention_warns_then_reclaims_only_expired_unreferenced_artifacts(
    subject, tmp_path, monkeypatch
):
    c, h, root, app, engine, _ = subject
    request, _ = setup(subject)
    model = request["model_selection"]
    store = app.state.run_store
    files = ImmutableFileStore(tmp_path)
    app.state.research_store.files = files
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())
    project = UUID(root.rsplit("/", 1)[-1])
    published = []

    def publish_material(title):
        url, _, _ = setup_txt(
            c, h, root, store, engine, model, title=title, classify_topic=not published
        )
        accept_material(c, h, url)
        assert publisher.run_once()
        published.append(UUID(read(c, root)["default_knowledge_version_id"]))

    publish_material("Protected material")
    session = post(c, h, root + "/research-sessions", {}, str(uuid4())).headers["location"]
    assert send(subject, session, model).status_code == 202
    publish_material("Old exclusive material")
    (old,) = [
        a for a in read(c, root + "/materials")["items"] if a["title"] == "Old exclusive material"
    ]
    old_path = root + "/materials/" + old["id"] + "/file-access"
    args = {"knowledge_version_id": str(published[1]), "document_asset_id": old["document_refs"][0]}
    original = c.get(old_path, params=args)
    assert original.status_code == 200
    download = original.json()["data"]["download_url"]
    assert c.get(download).content
    remove_material(c, h, root, old["id"])
    assert publisher.run_once()
    published.append(UUID(read(c, root)["default_knowledge_version_id"]))
    for title in ("Newer A", "Newer B", "Newer C"):
        publish_material(title)

    now = datetime.now(UTC)
    for protected in (published[0], published[-1]):
        with (
            pytest.raises(DBAPIError, match="knowledge version remains protected"),
            engine.begin() as conn,
        ):
            match = (retention.c.project_id == project, retention.c.version_id == protected)
            conn.execute(
                retention.insert().values(
                    project_id=project,
                    version_id=protected,
                    unprotected_since=now,
                )
            )
            conn.execute(retention.update().where(*match).values(retired_at=expiration(now, 1)))
    young = sweep(engine, project, now, apply=True)
    assert young["retention_months"] == 1 and young["capacity_versions"] == 5
    assert young["readable_versions"] == 6 and young["capacity_warning"]
    assert young["retired_versions"] == []
    assert reclaim_files(engine, project, files) == 0
    assert c.get(download).status_code == 200
    old_id = UUID(old["document_refs"][0])
    with engine.connect() as conn:
        attempt = conn.scalar(sa.select(objects.c.attempt_id).where(objects.c.id == old_id))
        old_event = (
            conn.execute(
                sa.select(publication_events).where(publication_events.c.version_id == published[1])
            )
            .mappings()
            .one()
        )
    old_file = tmp_path / str(project) / str(attempt) / str(old_id)
    assert old_file.exists()
    future = expiration(now, 1)
    preview = sweep(engine, project, future)
    assert len(preview["eligible_versions"]) == 4 and not preview["retired_versions"]
    in_read, release, sweeping = Event(), Event(), Event()
    original_read = ImmutableFileStore.read

    def hold_original(self, pid, attempt_id, object_id, digest):
        if object_id == old_id:
            in_read.set()
            assert release.wait(5)
        return original_read(self, pid, attempt_id, object_id, digest)

    def started(conn, cursor, statement, parameters, context, executemany):
        if "pg_advisory_xact_lock" in statement:
            sweeping.set()

    with monkeypatch.context() as patch, ThreadPoolExecutor(2) as pool:
        patch.setattr(ImmutableFileStore, "read", hold_original)
        reading = pool.submit(c.get, download)
        try:
            assert in_read.wait(5)
            sa.event.listen(engine, "before_cursor_execute", started)
            try:
                retiring = pool.submit(sweep, engine, project, future, apply=True)
                assert sweeping.wait(5)
                assert not retiring.done()
            finally:
                sa.event.remove(engine, "before_cursor_execute", started)
        finally:
            release.set()
        assert reading.result().status_code == 200
        result = retiring.result()
    assert result["retired_versions"] == [str(v) for v in published[1:-1]]
    assert result["readable_versions"] == 2 and not result["capacity_warning"]
    assert old_file.exists()
    assert c.get(download).status_code == 410
    with pytest.raises(DBAPIError, match="historical knowledge version is retired"):
        with engine.begin() as conn:
            conn.execute(
                heads.update().where(heads.c.project_id == project).values(version_id=published[1])
            )
    with (
        pytest.raises(DBAPIError, match="retired knowledge cannot become readable again"),
        engine.begin() as conn,
    ):
        conn.execute(
            retention.delete().where(
                retention.c.project_id == project, retention.c.version_id == published[1]
            )
        )
    assert (
        c.get(root + "/materials", params={"knowledge_version_id": str(published[1])}).status_code
        == 410
    )
    assert len(read(c, root + f"/materials?knowledge_version_id={published[0]}")["items"]) == 1
    assert len(read(c, root + "/materials")["items"]) == 4

    def fail(*args):
        raise OSError("test disk temporarily unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(ImmutableFileStore, "discard", fail)
        with pytest.raises(OSError):
            reclaim_files(engine, project, files)
    assert old_file.exists()
    assert reclaim_files(engine, project, files) == 2
    assert not old_file.exists()
    assert reclaim_files(engine, project, files) == 0
    with engine.connect() as conn:
        assert conn.scalar(sa.select(versions.c.id).where(versions.c.id == published[1]))
        diagnostic = assess(conn, project, future, retention_days=30, capacity_bytes=10**8)
        histories = {item["version_id"]: item for item in diagnostic["versions"]}
        assert histories[str(published[1])]["retired"]
        assert diagnostic["managed_bytes"] == diagnostic["protected_bytes"]
        for table, key in ((vector_members, "vector_view_id"), (graph_nodes, "graph_view_id")):
            assert not conn.scalar(sa.select(sa.exists().where(table.c.view_id == old_event[key])))
    reimports = read(c, root + "/construction-workspace/pending-revisions?reimport_only=true")
    assert reimports["items"][0]["reimport_target"]["asset_id"] == old["id"]
