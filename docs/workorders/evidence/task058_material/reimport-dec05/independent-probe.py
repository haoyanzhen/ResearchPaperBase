from uuid import UUID, uuid4

import sqlalchemy as sa
from fastapi.testclient import TestClient
from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_project_commands import create
from test_search_terms import subject

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.run_tables import runs, slots
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import candidate_sources, prepare_one


def test_reimport_independent_rechecks_target_at_slot(subject, tmp_path):
    checked, h, root, app, engine, _ = subject
    retrieve, _ = setup(subject)
    model = retrieve["model_selection"]
    # The probe inspects raw responses independently of the generated schema assertions.
    c = TestClient(app, base_url=checked.base_url, cookies=checked.cookies)
    cw = root + "/construction-workspace"
    supplements = cw + "/supplements"
    run_path = root + "/construction-runs"
    objects = tmp_path / "objects"
    publisher = FirstPublicationWorker(app.state.run_store, objects, FakePort, EmptyGraph())
    app.state.research_store.files = ImmutableFileStore(objects)
    worker = RunWorker(app.state.run_store, object())

    def write(method, path, payload, expected=200):
        result = c.request(method, path, json=payload, headers=h | {"Idempotency-Key": str(uuid4())})
        assert result.status_code == expected, result.json().get("error", {}).get("code")
        return result.json().get("data", {})

    def upload(title, contents, destination=root):
        path = destination + "/construction-workspace/supplements"
        r = c.post(path + "/upload", data={"kind": "material", "title": title},
                   files={"file": ("history.txt", contents)}, headers=h | {"Idempotency-Key": str(uuid4())})
        assert r.status_code == 202
        assert prepare_one(engine)
        upload_item = r.json()["data"]["supplement"]
        source = destination + "/material-sources/" + upload_item["document_refs"][0] + "/classification"
        cls = c.get(source).json()["data"]
        write("POST", source + "/confirm", {
            "expected_revision": cls["revision"], "content_revision": upload_item["input_revision"],
            "classification": "public", "basis": "isolated synthetic sheet", "explicit_confirmation": True,
        })
        return path + "/" + upload_item["id"]

    def confirm(path, expected=200, proof=None, risks=None):
        view = c.get(path).json()["data"] if proof is None else proof
        token = view["confirmations"][0]
        return write("POST", path + "/confirm", {
            "expected_revision": view["revision"], "confirmation_token": token["confirmation_token"],
            "acknowledged_risk_ids": [x["id"] for x in token["risks"]] if risks is None else risks,
        }, expected)

    def select_target(path, asset, expected=200):
        state = c.get(path).json()["data"]
        return write("PATCH", path, {"expected_revision": state["revision"], "reimport_asset_id": asset}, expected)

    def start(*items, expected=202):
        data = write("POST", run_path, {
            "mode": "revision_only", "supplement_ids": [item["id"] for item in items], "model_selection": model,
        }, expected)
        if expected == 202:
            return run_path + "/" + data["run"]["id"]

    def confirm_stage(url, waiting):
        proof = waiting["confirmation"]
        return write("POST", url + "/waiting-items/" + waiting["id"] + "/confirm", {
            "expected_revision": waiting["revision"], "subject_revision": proof["subject_revision"],
            "candidate_revision": proof["candidate_revision"], "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in proof["risks"]],
        })

    def publish(url, summary):
        assert worker.run_once()
        run = c.get(url).json()["data"]
        assert run["phase"] == "processing"
        assert run["material_candidates"][0]["analysis"] is None
        run = confirm_stage(url, run["waiting_items"][0])["run"]
        candidate = run["material_candidates"][0]
        write("PATCH", url + "/candidates/" + candidate["id"], {
            "expected_revision": candidate["revision"],
            "analysis": {"important_summary": summary, "relevance_points": ["test evidence"]},
        })
        confirm_stage(url, c.get(url).json()["data"]["waiting_items"][0])
        confirm_stage(url, c.get(url + "/ingestion-preview").json()["data"]["waiting_item"])
        assert publisher.run_once()
        final = c.get(url).json()["data"]
        assert final["status"] == "succeeded", final.get("error")
        return c.get(root).json()["data"]["default_knowledge_version_id"]

    def remove(asset):
        preview = write("POST", cw + "/association-clear-preview", {
            "expected_revision": c.get(cw).json()["data"]["revision"],
            "selection": {"scope": "selected", "targets": [{"kind": "material", "id": asset}]},
        })
        accepted = write("POST", cw + "/association-clear-confirm", {
            "expected_revision": preview["subject_revision"],
            "confirmation_token": preview["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in preview["risks"]],
        }, 202)
        assert publisher.run_once()
        assert c.get(run_path + "/" + accepted["run"]["id"]).json()["data"]["status"] == "succeeded"
        return c.get(root).json()["data"]["default_knowledge_version_id"]

    initial_bytes = b"Original isolated evidence."
    initial = confirm(upload("Original title", initial_bytes))
    first_version = publish(start(initial), "Initial human-confirmed summary")
    first = c.get(root + "/materials", params={"knowledge_version_id": first_version}).json()["data"]["items"][0]
    asset = first["id"]
    initial_file = root + "/files/" + first["document_refs"][0] + "/download"
    assert c.get(initial_file, params={"knowledge_version_id": first_version}).content == initial_bytes

    blocked = upload("Original title", b"Revised evidence, not the old file.")
    ordinary_preview = c.get(blocked).json()["data"]
    assert ordinary_preview["confirmations"][0]["risks"] == []
    select_target(blocked, asset, expected=409)

    removed_version = remove(asset)
    assert c.get(root + "/materials").json()["data"]["items"] == []
    assert c.get(initial_file, params={"knowledge_version_id": removed_version}).status_code == 409
    confirm(blocked, expected=409, proof=ordinary_preview)
    confirm(blocked, expected=409, risks=[])
    response = c.get(blocked).json()["data"]
    assert response["reimport_target"]["asset_id"] == asset
    assert response["reimport_target"]["removed_in_version_id"] == removed_version
    retired = c.get(cw + "/pending-revisions", params={"reimport_only": True}).json()["data"]["items"]
    assert [item["reimport_target"] for item in retired] == [response["reimport_target"]]
    plain_retired = c.get(cw + "/pending-revisions").json()["data"]["items"]
    assert all("reimport_target" not in item for item in plain_retired)

    unrelated = create(c, h, {"name": "Other isolated project"}, key=str(uuid4())).json()["data"]
    other = "/api/v1/projects/" + unrelated["id"]
    foreign_upload = upload("Other project's title", b"Other project's evidence.", other)
    select_target(foreign_upload, asset, expected=409)
    assert c.get(other + "/construction-workspace/pending-revisions", params={"reimport_only": True}).json()["data"]["items"] == []
    forged = select_target(blocked, str(uuid4()), expected=409)
    assert "confirmed_reimport" not in forged

    chosen = confirm(blocked)
    race_path = upload("Renamed independent option", b"Independent alternative evidence.")
    select_target(race_path, asset)
    race = confirm(race_path)
    start(chosen, race, expected=409)
    first_run = start(chosen)
    queued = start(race)
    later = start(race)
    reimported_version = publish(first_run, "Distinct replacement summary")
    assert worker.run_once()
    rejected = c.get(queued).json()["data"]
    assert rejected["status"] == "failed"
    with engine.connect() as conn:
        error = conn.scalar(sa.select(runs.c.payload["error"].astext).where(runs.c.id == UUID(queued.rsplit("/", 1)[1])))
    assert error == "STATE_CONFIRMATION_STALE"

    assert c.get(race_path).json()["data"]["inclusion_status"] == "pending"
    assert c.get(root).json()["data"]["default_knowledge_version_id"] == reimported_version
    with engine.connect() as conn:
        assert conn.scalar(sa.select(slots.c.occupant_run_id)) is None
        assert not conn.scalar(sa.select(sa.func.count()).select_from(candidate_sources))
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 3
    current = c.get(root + "/materials").json()["data"]["items"]
    assert len(current) == 1 and current[0]["id"] == asset
    assert current[0]["asset_revision"] != first["asset_revision"]
    assert current[0]["analysis"]["important_summary"] == "Distinct replacement summary"
    new_file = root + "/files/" + current[0]["document_refs"][0] + "/download"
    assert c.get(new_file, params={"knowledge_version_id": reimported_version}).content == b"Revised evidence, not the old file."
    assert c.get(initial_file, params={"knowledge_version_id": reimported_version}).status_code == 409
    assert c.get(initial_file, params={"knowledge_version_id": first_version}).content == initial_bytes

    removed_again = remove(asset)
    assert removed_again != removed_version
    assert worker.run_once()
    assert c.get(later).json()["data"]["status"] == "failed"
    with engine.connect() as conn:
        error = conn.scalar(sa.select(runs.c.payload["error"].astext).where(runs.c.id == UUID(later.rsplit("/", 1)[1])))
        assert error == "STATE_CONFIRMATION_STALE"
        assert conn.scalar(sa.select(slots.c.occupant_run_id)) is None
        assert conn.scalar(sa.select(sa.func.count()).select_from(versions)) == 4
    assert c.get(root).json()["data"]["default_knowledge_version_id"] == removed_again
    refreshed = select_target(race_path, asset)
    assert refreshed["reimport_target"]["removed_in_version_id"] == removed_again
    assert refreshed["reimport_target"]["asset_revision"] == current[0]["asset_revision"]
    renamed_version = publish(start(confirm(race_path)), "Renewed explicit confirmation")
    latest = c.get(root + "/materials").json()["data"]["items"]
    assert len(latest) == 1 and latest[0]["id"] == asset
    assert latest[0]["title"] == "Renamed independent option"
    assert latest[0]["asset_revision"] not in {first["asset_revision"], current[0]["asset_revision"]}
    assert c.get(new_file, params={"knowledge_version_id": reimported_version}).content == b"Revised evidence, not the old file."
    assert c.get(initial_file, params={"knowledge_version_id": first_version}).content == initial_bytes
    assert c.get(initial_file, params={"knowledge_version_id": renamed_version}).status_code == 409
