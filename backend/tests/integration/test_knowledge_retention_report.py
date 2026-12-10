from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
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
from rpb.adapters.knowledge_retention_report import assess


def test_retention_report_separates_age_capacity_and_protected_shared_objects(subject, tmp_path):
    c, h, root, app, engine, _ = subject
    request, _ = setup(subject)
    model = request["model_selection"]
    store = app.state.run_store
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())
    project = UUID(root.rsplit("/", 1)[-1])
    observed = datetime.now(UTC) + timedelta(days=4)

    def report(days, cap):
        with engine.connect().execution_options(
            isolation_level="REPEATABLE READ", postgresql_readonly=True
        ) as conn:
            return assess(conn, project, observed, retention_days=days, capacity_bytes=cap)

    versions = []
    for title in ("年初资料", "年末资料"):
        url, _, _ = setup_txt(
            c, h, root, store, engine, model, title=title, classify_topic=not versions
        )
        accept_material(c, h, url)
        assert publisher.run_once()
        versions.append(read(c, root)["default_knowledge_version_id"])
        if len(versions) == 1:
            first_bytes = report(1, 2**40)["managed_bytes"]
            session = post(c, h, root + "/research-sessions", {}, str(uuid4())).headers["location"]
            turn = send(subject, session, model)
            assert turn.status_code == 202, turn.text

    result = report(1, 1)
    assert result["managed_bytes"] == 2 * first_bytes
    assert result["protected_bytes"] == result["managed_bytes"]
    assert result["capacity_status"] == "protected_over_capacity"
    status = {row["version_id"]: row for row in result["versions"]}
    assert status[versions[0]]["protected_by"] == ["research"]
    assert status[versions[0]]["outside_age_window"]
    assert status[versions[1]]["protected_by"] == ["default"]
    assert not status[versions[1]]["outside_age_window"]
    longer = report(10, 2**40)
    assert longer["capacity_status"] == "within_capacity"
    assert not any(row["outside_age_window"] for row in longer["versions"])
    workspace = root + "/construction-workspace"
    for title in ("年初资料", "年末资料"):
        assets = read(c, root + "/materials")["items"]
        asset = next(asset for asset in assets if asset["title"] == title)
        revision = read(c, workspace)["revision"]
        preview = post(
            c,
            h,
            workspace + "/association-clear-preview",
            {
                "expected_revision": revision,
                "selection": {
                    "scope": "selected",
                    "targets": [
                        {"kind": "material", "id": asset["id"]},
                    ],
                },
            },
            str(uuid4()),
        )
        assert preview.status_code == 200, preview.text
        proof = preview.json()["data"]
        accept = post(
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
        assert accept.status_code == 202, accept.text
        assert publisher.run_once()
    retired = report(1, first_bytes)
    assert retired["capacity_status"] == "over_capacity"
    assert retired["managed_bytes"] == 2 * first_bytes
    assert retired["protected_bytes"] == first_bytes
    assert retired["retained_by_age_bytes"] == 0
    assert not retired["reclamation_assessed"]
    status = {row["version_id"]: row for row in retired["versions"]}
    assert status[versions[1]]["removal_history_required"]
    assert report(10, first_bytes)["retained_by_age_bytes"] == first_bytes
    with pytest.raises(ValueError):
        report(0, 1)
