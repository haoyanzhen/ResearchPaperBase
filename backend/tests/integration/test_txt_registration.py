from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
import sqlalchemy as sa
from test_project_commands import signed_in
from test_search_terms import subject  # noqa: F401

from rpb.adapters.txt_supplements import uploads


def test_txt_registration(subject):  # noqa: F811
    client, headers, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements/upload"
    fields = {"kind": "material", "title": "观测"}
    key = {"Idempotency-Key": "k3-registration-key-1"}

    def post(content, *, h=None):
        return client.post(
            path,
            headers=headers | key if h is None else h,
            data=fields,
            files={"file": ("notes.txt", content, "text/plain")},
        )

    assert post(b"hi", h=key).status_code == 403
    assert post(b"hi", h=headers).status_code == 400
    assert post(b"a,b\n1,2").status_code == 415
    barrier = Barrier(2)

    def concurrent(_):
        barrier.wait()
        return post(b"observation")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first, replay = pool.map(concurrent, range(2))
    assert first.status_code == replay.status_code == 202, (first.text, replay.text)
    item = first.json()["data"]
    assert replay.json()["data"] == item
    assert item["supplement"]["confirmation_status"] == "unconfirmed"
    assert item["task"]["target"] == {"type": "supplement", "id": item["supplement"]["id"]}
    assert first.headers["Location"] == item["task"]["status_url"]
    assert client.get(first.headers["Location"]).json()["data"] == item["task"]
    detail = path.removesuffix("/upload") + "/" + item["supplement"]["id"]
    assert client.get(detail).json()["data"] == item["supplement"]
    assert post(b"changed").status_code == 409
    other, oh = signed_in(engine, "Other")
    assert other.get(detail).status_code == 404
    assert other.get(first.headers["Location"]).status_code == 404
    assert (
        other.post(
            path, headers=oh | key, data=fields, files={"file": ("notes.txt", b"other")}
        ).status_code
        == 404
    )
    with engine.connect() as conn:
        assert conn.execute(sa.select(uploads.c.content)).scalars().all() == [b"observation"]
    assert item["task"]["target_location"] == {
        "parent_type": "project",
        "parent_id": root.rsplit("/", 1)[1],
        "read_url": detail,
    }
    assert (
        client.get(root + "/construction-workspace").json()["data"]["pending_supplement_count"] == 1
    )
    doc = item["supplement"]["document_refs"][0]
    access = client.get(detail + "/file-access", params={"document_asset_id": doc}).json()["data"]
    assert access["scope"]["run_id"] is None
    assert client.get(access["download_url"]).content == b"observation"
    assert other.get(access["download_url"]).status_code == 404
    from rpb.adapters.txt_supplements import prepare_one

    assert prepare_one(engine)
    assert not prepare_one(engine)
    result = client.get(detail).json()["data"]
    assert (
        result["processing"]["status"] == "available"
        and result["confirmation_status"] == "unconfirmed"
    )
    assert result["processing_basis"]["confirmed_revision"] is None
    assert client.get(first.headers["Location"]).json()["data"]["execution_status"] == "succeeded"
    with engine.connect() as conn:
        prepared = conn.scalar(sa.select(uploads.c.prepared))
        assert prepared["text_revision_id"] == result["processing_basis"]["text_revision_id"]
        assert prepared["text"] == "observation"
        assert prepared["segments"][0]["end_offset"] == len("observation")
    replayed = post(b"observation").json()["data"]["supplement"]
    assert replayed["id"] == result["id"] and replayed["revision"] == result["revision"]


def test_txt_registration_rolls_back_and_rechecks_project(subject, monkeypatch):  # noqa: F811
    from test_project_maintenance import archive, confirmed, preview

    from rpb.adapters import txt_supplements

    c, h, root, _, engine, _ = subject

    def submit():
        return c.post(
            root + "/construction-workspace/supplements/upload",
            headers=h | {"Idempotency-Key": "repeat-after-rollback"},
            data={"kind": "material"},
            files={"file": ("note.txt", b"notes")},
        )

    original = txt_supplements.register

    def fail_after_insert(*args):
        original(*args)
        raise RuntimeError("simulated transaction interruption")

    with monkeypatch.context() as patch:
        patch.setattr(txt_supplements, "register", fail_after_insert)
        assert submit().status_code == 500
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(uploads)) == 0
    accepted = submit()
    assert accepted.status_code == 202
    project = c.get(root).json()["data"]
    confirmation = preview(c, h, root, project).json()["data"]
    assert archive(c, h, root, confirmed(confirmation)).status_code == 200
    assert submit().status_code == 409
    assert txt_supplements.prepare_one(engine)
    task = c.get(accepted.headers["Location"]).json()["data"]
    assert task["execution_status"] == "cancelled"
    assert task["started_at"] is None


def test_txt_registration_missing_title_and_empty_text(subject):  # noqa: F811
    from rpb.adapters.txt_supplements import prepare_one

    c, h, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements/upload"
    for idx, (raw, title, resolution, processing, state) in enumerate(
        [
            (b"notes", None, "ambiguous", "available", "succeeded"),
            (b" \n", "Observed", "resolved", "failed", "failed"),
        ]
    ):
        data = {"kind": "material"}
        if title:
            data["title"] = title
        headers = h | {"Idempotency-Key": f"prepare-txt-case-{idx}"}
        accepted = c.post(path, headers=headers, data=data, files={"file": ("note.txt", raw)})
        assert accepted.status_code == 202
        assert prepare_one(engine)
        task = c.get(accepted.headers["Location"]).json()["data"]
        doc = c.get(task["target_location"]["read_url"]).json()["data"]
        assert (
            doc["resolution_status"],
            doc["processing"]["status"],
            task["execution_status"],
        ) == (resolution, processing, state)
        assert doc["confirmation_status"] == "unconfirmed"
        assert doc["processing"]["participates_in_knowledge"] is False
        assert (doc["processing_basis"]["text_revision_id"] is None) == (processing == "failed")
        if title:
            confirm_body = {
                "expected_revision": doc["revision"],
                "acknowledged_risk_ids": [],
                "confirmation_token": doc["confirmations"][0]["confirmation_token"],
            }
            confirmed = c.post(
                task["target_location"]["read_url"] + "/confirm", headers=headers, json=confirm_body
            )
            assert confirmed.status_code == 200
            value = confirmed.json()["data"]
            assert value["confirmation_status"] == "confirmed"
            assert (
                value["processing"]["status"] == "failed" and value["published_version_id"] is None
            )


def test_txt_registration_epoch_and_downgrade_protection(subject, db):  # noqa: F811
    from uuid import UUID

    import pytest
    from alembic import command

    from rpb.adapters.project import projects
    from rpb.adapters.txt_supplements import prepare_one

    c, h, root, _, engine, _ = subject
    response = c.post(
        root + "/construction-workspace/supplements/upload",
        headers=h | {"Idempotency-Key": "supplement-before-epoch"},
        data={"kind": "material"},
        files={"file": ("a.txt", b"data")},
    )
    assert response.status_code == 202
    with pytest.raises(RuntimeError, match="supplement records exist"):
        with engine.begin() as conn:
            db[1].attributes["connection"] = conn
            command.downgrade(db[1], "0032_review_final_components")
    with engine.begin() as conn:
        conn.execute(
            projects.update()
            .where(projects.c.id == UUID(root.rsplit("/", 1)[1]))
            .values(authority_epoch=projects.c.authority_epoch + 1)
        )
    assert prepare_one(engine)
    task = c.get(response.headers["Location"]).json()["data"]
    assert task["execution_status"] == "cancelled" and task["started_at"] is None
    assert not prepare_one(engine)
    with engine.connect() as conn:
        assert conn.scalar(sa.select(uploads.c.prepared)) is None


def test_txt_registration_correction_confirmation_and_replay(subject, monkeypatch):  # noqa: F811
    from rpb.adapters.txt_supplements import prepare_one

    c, h, root, _, engine, _ = subject
    upload = c.post(
        root + "/construction-workspace/supplements/upload",
        headers=h | {"Idempotency-Key": "upload-for-confirmation"},
        data={"kind": "material"},
        files={"file": ("anonymous.txt", "真实观测记录".encode())},
    )
    assert upload.status_code == 202
    path = upload.json()["data"]["task"]["target_location"]["read_url"]
    assert prepare_one(engine)
    missing = c.get(path).json()["data"]
    assert missing["confirmations"] == []

    def edit(item, title):
        return c.patch(
            path, headers=h, json={"title": title, "expected_revision": item["revision"]}
        )

    first = edit(missing, "初稿").json()["data"]
    assert edit(missing, "过时修改").status_code == 412
    second = edit(first, "人工核对的标题").json()["data"]

    def body(item):
        return dict(
            expected_revision=item["revision"],
            confirmation_token=item["confirmations"][0]["confirmation_token"],
            acknowledged_risk_ids=[],
        )

    key = h | {"Idempotency-Key": "metadata-confirmation-1"}
    stale = body(first) | {"expected_revision": second["revision"]}
    assert c.post(path + "/confirm", headers=key, json=stale).status_code == 409
    from datetime import UTC, datetime, timedelta

    from rpb.adapters import txt_supplement_confirmation as confirmation_module

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(minutes=16)

    with monkeypatch.context() as patch:
        patch.setattr(confirmation_module, "datetime", Later)
        assert c.post(path + "/confirm", headers=key, json=body(second)).status_code == 409
    other, other_headers = signed_in(engine, "Elsewhere")
    assert (
        other.post(
            path + "/confirm",
            headers=other_headers | {"Idempotency-Key": "outside-project-key"},
            json=body(second),
        ).status_code
        == 404
    )
    result = c.post(path + "/confirm", headers=key, json=body(second))
    assert result.status_code == 200, result.text
    expires = result.json()["meta"]["idempotency_expires_at"]
    assert datetime.fromisoformat(expires) >= datetime.now(UTC) + timedelta(hours=23, minutes=59)
    assert (
        c.post(path + "/confirm", headers=key, json=body(second)).json()["meta"][
            "idempotency_expires_at"
        ]
        == expires
    )
    confirmed = result.json()["data"]
    assert confirmed["title"] == "人工核对的标题"
    assert confirmed["confirmed_revision"] == second["revision"]
    assert confirmed["confirmation_status"] == "confirmed"
    assert confirmed["inclusion_status"] == "pending" and confirmed["published_version_id"] is None
    assert confirmed["processing_basis"]["confirmed_revision"] is None
    assert c.post(path + "/confirm", headers=key, json=body(second)).json()["data"] == confirmed
    assert c.post(path + "/confirm", headers=key, json=stale).status_code == 409
    edited = edit(confirmed, "再修订").json()["data"]
    assert edited["confirmation_status"] == "unconfirmed" and edited["confirmed_revision"] is None
    assert c.get(path).json()["data"]["title"] == "再修订"


def test_txt_supplement_list_selection(subject):  # noqa: F811
    from test_project_commands import create

    c, h, root, _, _, _ = subject
    path = root + "/construction-workspace/supplements"
    assert c.get(path).json()["data"]["items"] == []
    ids = []
    for i in range(3):
        result = c.post(
            path + "/upload",
            headers=h | {"Idempotency-Key": f"list-upload-request-{i}"},
            data={"kind": "material", "title": f"观测{i}"},
            files={"file": ("notes.txt", b"Record")},
        )
        assert result.status_code == 202
        ids.append(result.json()["data"]["supplement"]["id"])
    first = c.get(path, params={"page_size": 2}).json()
    assert [r["id"] for r in first["data"]["items"]] == ids[:2]
    cursor = first["meta"]["next_cursor"]
    second = c.get(path, params={"page_size": 2, "cursor": cursor}).json()
    assert [r["id"] for r in second["data"]["items"]] == ids[2:]
    assert not second["meta"]["has_more"]
    assert c.get(path, params={"cursor": cursor + "x"}).status_code == 400
    another = create(c, h, key="separate-project-for-list").json()["data"]["id"]
    assert (
        c.get(
            f"/api/v1/projects/{another}/construction-workspace/supplements",
            params={"cursor": cursor},
        ).status_code
        == 400
    )


def test_txt_freeze_under_run_slot(subject):  # noqa: F811
    from datetime import UTC, datetime
    from uuid import UUID, uuid4

    import pytest

    from rpb.adapters.construction_slots import acquire
    from rpb.adapters.project import projects
    from rpb.adapters.run_tables import runs
    from rpb.adapters.runs import persist
    from rpb.adapters.txt_supplements import prepare_one
    from rpb.modules.account_config.application.ports import AccountError

    c, h, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"

    def upload(title, ordinal):
        response = c.post(
            path + "/upload",
            headers=h | {"Idempotency-Key": f"freeze-upload-key-{ordinal}"},
            data={"kind": "material", "title": title},
            files={"file": ("notes.txt", b"data")},
        )
        assert response.status_code == 202
        assert prepare_one(engine)
        return c.get(response.json()["data"]["task"]["target_location"]["read_url"]).json()["data"]

    first = upload("观测", 1)
    pending = upload("另一份", 2)
    identity = first["id"]
    confirmed = c.post(
        path + "/" + identity + "/confirm",
        headers=h | {"Idempotency-Key": "freeze-confirm-first"},
        json={
            "expected_revision": first["revision"],
            "acknowledged_risk_ids": [],
            "confirmation_token": first["confirmations"][0]["confirmation_token"],
        },
    )
    assert confirmed.status_code == 200
    project = UUID(root.rsplit("/", 1)[1])

    def queued(conn, ids):
        actor = conn.scalar(sa.select(projects.c.owner_id).where(projects.c.id == project))
        rid, revision = uuid4(), uuid4()
        run = dict(id=str(rid), project_id=str(project), revision=str(revision), status="queued")
        run["request"] = {"mode": "revision_only", "supplement_ids": ids}
        conn.execute(
            runs.insert().values(
                id=rid,
                project_id=project,
                owner_id=actor,
                status="queued",
                revision=revision,
                payload=run,
                created_at=datetime.now(UTC),
            )
        )
        return run

    def freeze(conn, run, ids):
        acquire(conn, run)
        run.update(
            status="running", input_snapshot={"mode": "revision_only", "supplement_ids": ids}
        )
        persist(conn, run)

    with pytest.raises(AccountError):
        with engine.begin() as conn:
            freeze(conn, queued(conn, [pending["id"]]), [identity])
    with pytest.raises(AccountError):
        with engine.begin() as conn:
            freeze(conn, queued(conn, [identity]), [])
    with pytest.raises(AccountError):
        with engine.begin() as conn:
            freeze(conn, queued(conn, [identity, pending["id"]]), [identity, pending["id"]])
    assert c.get(path + "/" + identity).json()["data"]["inclusion_status"] == "pending"
    with engine.begin() as conn:
        run = queued(conn, [identity])
        freeze(conn, run, [identity])
        (pin,) = run["frozen_supplements"]
        assert pin["confirmed_revision"] == first["revision"]
        assert pin["processing_basis"] == first["processing_basis"]
        assert pin["processing_basis"]["confirmed_revision"] is None
    assigned = c.get(path + "/" + identity).json()["data"]
    assert assigned["assigned_run_id"] == run["id"]
    assert assigned["inclusion_status"] == "processing"
    assert (
        c.patch(
            path + "/" + identity,
            headers=h,
            json={"expected_revision": assigned["revision"], "title": "改写"},
        ).status_code
        == 409
    )
    with pytest.raises(AccountError):
        with engine.begin() as conn:
            freeze(conn, queued(conn, [identity]), [identity])
    assert c.get(path + "/" + identity).json()["data"]["assigned_run_id"] == run["id"]

    # A queued request never gains ownership of another Run's frozen file.
    with engine.begin() as conn:
        other = queued(conn, [identity])
        persist(conn, dict(other, status="cancelled"))
    assert c.get(path + "/" + identity).json()["data"]["assigned_run_id"] == run["id"]
    url = path + "/" + identity
    download = c.get(
        url + "/file-access", params={"document_asset_id": first["document_refs"][0]}
    ).json()["data"]["download_url"]
    with pytest.raises(RuntimeError):
        with engine.begin() as conn:
            persist(conn, dict(run, status="cancelled"))
            raise RuntimeError("roll back cancellation")
    assert c.get(download).content == b"data"
    with engine.begin() as conn:
        persist(conn, dict(run, status="cancelled"))
    assert c.get(download).status_code == 404
    assert c.get(url).status_code == 404
    assert c.get(path + "/" + pending["id"]).status_code == 200
    stale = c.post(
        path + "/upload",
        headers=h | {"Idempotency-Key": "freeze-upload-key-1"},
        data={"kind": "material", "title": "观测"},
        files={"file": ("notes.txt", b"data")},
    )
    assert stale.status_code == 409
    again = upload("观测", 3)
    assert again["id"] != identity
    with engine.begin() as conn:
        queued_only = queued(conn, [again["id"]])
        persist(conn, dict(queued_only, status="cancelled"))
    assert c.get(path + "/" + again["id"]).status_code == 404

    with engine.begin() as conn:
        failed = queued(conn, [pending["id"]])
        persist(conn, dict(failed, status="failed"))
    assert c.get(path + "/" + pending["id"]).status_code == 200
    # A stale selection cannot delete a supplement marked as published.
    with engine.begin() as conn:
        conn.execute(
            uploads.update()
            .where(uploads.c.id == UUID(pending["id"]))
            .values(
                supplement=dict(
                    pending, inclusion_status="published", published_version_id=str(uuid4())
                )
            )
        )
        stale_run = queued(conn, [pending["id"]])
        persist(conn, dict(stale_run, status="cancelled"))
    assert c.get(path + "/" + pending["id"]).json()["data"]["inclusion_status"] == "published"


def test_txt_same_title_different_body_requires_rename(subject):  # noqa: F811
    from rpb.adapters.txt_supplements import prepare_one

    client, headers, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"

    def upload(title, body, key):
        response = client.post(
            path + "/upload",
            headers=headers | {"Idempotency-Key": key},
            data={"kind": "material", "title": title},
            files={"file": ("notes.txt", body)},
        )
        assert response.status_code == 202
        assert prepare_one(engine)
        return client.get(response.json()["data"]["task"]["target_location"]["read_url"]).json()[
            "data"
        ]

    def confirm(item):
        return client.post(
            path + "/" + item["id"] + "/confirm",
            headers=headers | {"Idempotency-Key": item["revision"]},
            json={
                "expected_revision": item["revision"],
                "acknowledged_risk_ids": [],
                "confirmation_token": item["confirmations"][0]["confirmation_token"],
            },
        )

    a = upload("Report", b"one", "title-conflict-upload-1")
    b = upload(" REPORT.txt ", b"two", "title-conflict-upload-2")
    barrier = Barrier(2)

    def simultaneous(item):
        barrier.wait()
        return confirm(item)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(simultaneous, [a, b]))
    assert sorted(r.status_code for r in results) == [200, 409]
    loser = next(i for i, r in enumerate(results) if r.status_code == 409)
    assert "请修改标题" in results[loser].json()["error"]["message"]
    rejected = [a, b][loser]
    url = path + "/" + rejected["id"]
    assert client.get(url).json()["data"]["revision"] == rejected["revision"]
    renamed = client.patch(
        url,
        headers=headers,
        json={
            "expected_revision": rejected["revision"],
            "title": "New report",
        },
    )
    assert confirm(renamed.json()["data"]).status_code == 200
    same = upload(
        "report.TXT", b"\xef\xbb\xbf" + [b"two", b"one"][loser], "title-conflict-upload-3"
    )
    assert confirm(same).status_code == 200


@pytest.mark.parametrize("publish", [False, True])
def test_public_material_run_claim_and_cancel(subject, tmp_path, publish, monkeypatch):  # noqa: F811
    from test_construction_runs import Papers, setup
    from test_project_commands import create
    from test_search_terms import post

    from rpb.adapters.run_worker import RunWorker
    from rpb.adapters.txt_supplements import prepare_one

    c, h, root, app, engine, _ = subject
    retrieval, _ = setup(subject)
    model = retrieval["model_selection"]
    original_root = root
    other = create(c, h, {"name": "资料项目"}, key="public-material-project").json()["data"]
    root = "/api/v1/projects/" + other["id"]
    path = root + "/construction-workspace/supplements"
    item = c.post(
        path + "/upload",
        headers=h | {"Idempotency-Key": "public-material-upload"},
        data={"kind": "material", "title": "资料"},
        files={"file": ("notes.txt", b"material evidence")},
    ).json()["data"]["supplement"]
    classification_url = root + "/material-sources/" + item["document_refs"][0] + "/classification"
    classification = c.get(classification_url).json()["data"]
    assert classification["confirmation_status"] == "unconfirmed"
    assert classification["classification"] == "private"
    assert classification["provenance"]["kind"] == "uploaded_file"
    assert classification["source"]["content_revision"] == item["input_revision"]
    assert c.get(classification_url.replace(root, original_root)).status_code == 404
    assert (
        post(
            c,
            h,
            classification_url + "/confirm",
            {
                "expected_revision": classification["revision"],
                "content_revision": item["input_revision"],
                "classification": "private",
                "basis": "用户上传",
                "explicit_confirmation": True,
            },
            "classify-material-upload",
        ).status_code
        == 200
    )
    assert prepare_one(engine)
    url = path + "/" + item["id"]
    item = c.get(url).json()["data"]
    body = {"mode": "revision_only", "supplement_ids": [item["id"]], "model_selection": model}
    runs_path = root + "/construction-runs"
    assert post(c, h, runs_path, body, "public-before-confirm").status_code == 409
    assert (
        post(
            c,
            h,
            url + "/confirm",
            {
                "expected_revision": item["revision"],
                "acknowledged_risk_ids": [],
                "confirmation_token": item["confirmations"][0]["confirmation_token"],
            },
            "public-material-confirm",
        ).status_code
        == 200
    )
    for ids in ([], [item["id"], item["id"]]):
        assert (
            post(
                c, h, runs_path, {**body, "supplement_ids": ids}, "invalid-material-input"
            ).status_code
            == 422
        )

    duplicate = c.post(
        path + "/upload",
        headers=h | {"Idempotency-Key": "material-duplicate-upload"},
        data={"kind": "material", "title": "资料.txt"},
        files={"file": ("again.txt", b"\xef\xbb\xbfmaterial evidence")},
    ).json()["data"]["supplement"]
    assert prepare_one(engine)
    du = path + "/" + duplicate["id"]
    d = c.get(du).json()["data"]
    assert (
        post(
            c,
            h,
            du + "/confirm",
            {
                "expected_revision": d["revision"],
                "acknowledged_risk_ids": [],
                "confirmation_token": d["confirmations"][0]["confirmation_token"],
            },
            "confirm-duplicate-material",
        ).status_code
        == 200
    )
    body["supplement_ids"].append(d["id"])

    def start(key):
        response = post(c, h, runs_path, body, key)
        assert response.status_code == 202, response.text
        return response.json()["data"]["run"]

    assert (
        post(
            c, h, original_root + "/construction-runs", retrieval, "other-retrieval-run"
        ).status_code
        == 202
    )
    first = start("public-material-start")
    assert start("public-material-start")["id"] == first["id"]
    second = start("public-material-queued")
    papers = Papers()
    worker = RunWorker(app.state.run_store, papers)
    assert worker.run_once() and len(papers.calls) == 1
    assert worker.run_once()
    url1 = runs_path + "/" + first["id"]
    run = c.get(url1).json()["data"]
    assert run["status"] == "waiting_user" and run["phase"] == "processing"
    assert run["input_snapshot"]["supplement_ids"] == [item["id"], d["id"]]
    assert run["material_inputs"][0]["confirmed_revision"] == item["revision"]
    assert run["steps"][0]["result_summary"]["sources"] == []
    assert not worker.run_once()
    wait = run["waiting_items"][0]
    proof = wait["confirmation"]
    response = post(
        c,
        h,
        url1 + "/waiting-items/" + wait["id"] + "/confirm",
        {
            "expected_revision": wait["revision"],
            "subject_revision": proof["subject_revision"],
            "candidate_revision": proof["candidate_revision"],
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [],
        },
        "public-processing-confirm",
    )
    assert response.status_code == 200, response.text
    run = response.json()["data"]["run"]
    assert run["phase"] == "analysis"
    # An older worker persisted this waiting point before material candidates existed.
    from uuid import UUID

    from rpb.adapters.run_tables import runs as run_table

    with engine.begin() as conn:
        old = conn.scalar(sa.select(run_table.c.payload).where(run_table.c.id == UUID(run["id"])))
        old.pop("material_candidates")
        conn.execute(
            run_table.update().where(run_table.c.id == UUID(run["id"])).values(payload=old)
        )
    run = c.get(url1).json()["data"]
    (candidate,) = run["material_candidates"]
    assert candidate["supplement_ids"] == body["supplement_ids"]
    assert candidate["source_supplement_id"] == item["id"]
    assert run["waiting_items"][0]["confirmation"] is None
    patch = {
        "expected_revision": candidate["revision"],
        "analysis": {"important_summary": "已核对原文", "relevance_points": ["直接的资料依据"]},
    }
    edit_url = url1 + "/candidates/" + candidate["id"]
    response = c.patch(
        edit_url, headers=h | {"Idempotency-Key": "material-analysis-edit"}, json=patch
    )
    assert response.status_code == 200, response.text
    assert (
        c.patch(
            edit_url, headers=h | {"Idempotency-Key": "material-analysis-stale"}, json=patch
        ).status_code
        == 412
    )
    run = c.get(url1).json()["data"]
    wait = run["waiting_items"][0]
    proof = wait["confirmation"]
    response = post(
        c,
        h,
        url1 + "/waiting-items/" + wait["id"] + "/confirm",
        {
            "expected_revision": wait["revision"],
            "candidate_revision": proof["candidate_revision"],
            "subject_revision": proof["subject_revision"],
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [],
        },
        "confirm-material-analysis",
    )
    assert response.status_code == 200, response.text
    run = response.json()["data"]["run"]
    assert run["phase"] == "ingestion_preview"
    preview = c.get(url1 + "/ingestion-preview")
    assert preview.status_code == 200, preview.text
    assert preview.json()["data"]["valid_materials"] == [candidate["id"]]

    if publish:
        from test_incremental_vector_view import EmptyGraph
        from test_ingestion_preview import FakePort

        from rpb.adapters.first_publication_worker import FirstPublicationWorker
        from rpb.adapters.immutable_files import ImmutableFileStore
        from rpb.adapters.knowledge_tables import versions

        publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
        app.state.research_store.files = ImmutableFileStore(tmp_path)
        classification = c.get(classification_url).json()["data"]
        assert (
            post(
                c,
                h,
                classification_url + "/correct",
                {
                    "expected_revision": classification["revision"],
                    "content_revision": item["input_revision"],
                    "classification": "public",
                    "explicit_confirmation": True,
                    "basis": "合成公开验证资料",
                },
                "public-synthetic-material",
            ).status_code
            == 200
        )
        wait = c.get(url1 + "/ingestion-preview").json()["data"]["waiting_item"]
        proof = wait["confirmation"]
        response = post(
            c,
            h,
            url1 + "/waiting-items/" + wait["id"] + "/confirm",
            {
                **{
                    k: proof[k]
                    for k in ("subject_revision", "candidate_revision", "confirmation_token")
                },
                "expected_revision": wait["revision"],
                "acknowledged_risk_ids": [],
            },
            "publish-material-confirm",
        )
        assert response.status_code == 200, response.text

        def unexpected_failure(*args):
            raise args[-1]

        monkeypatch.setattr(
            "rpb.adapters.first_publication_worker.record_failure", unexpected_failure
        )
        assert publisher.run_once()
        finished = c.get(url1).json()["data"]
        assert finished["status"] == "succeeded", finished.get("error") or finished
        version = c.get(root).json()["data"]["default_knowledge_version_id"]
        with engine.connect() as conn:
            manifest = conn.scalar(
                sa.select(versions.c.manifest).where(versions.c.id == UUID(version))
            )
        (member,) = manifest["materials"]
        with engine.connect() as conn:
            stored = conn.scalar(
                sa.select(run_table.c.payload).where(run_table.c.id == UUID(run["id"]))
            )
            (alternative,) = stored["candidate_sources"]
            assert alternative["supplement_id"] == duplicate["id"]
            assert c.get(du).json()["data"]["inclusion_status"] == "duplicate"
            assert alternative["asset_id"] == member["asset_id"]
            assert "candidate_sources" not in member
        from importlib.util import module_from_spec, spec_from_file_location
        from pathlib import Path

        from alembic.migration import MigrationContext
        from alembic.operations import Operations

        migration = (
            Path(__file__).resolve().parents[2] / "migrations/versions/0035_duplicate_uploads.py"
        )
        spec = spec_from_file_location("duplicate_upgrade", migration)
        upgrade = module_from_spec(spec)
        spec.loader.exec_module(upgrade)
        with engine.begin() as conn, Operations.context(MigrationContext.configure(conn)):
            upgrade.downgrade()

            def status(supplement):
                return conn.scalar(
                    sa.select(uploads.c.supplement["inclusion_status"].astext).where(
                        uploads.c.id == UUID(supplement["id"])
                    )
                )

            assert status(duplicate) == "processing"
            upgrade.upgrade()
            assert status(duplicate) == "duplicate" and status(item) == "published"
        assert not publisher.run_once()
        repeated = c.post(
            path + "/upload",
            headers=h | {"Idempotency-Key": "same-published-title-upload"},
            data={"kind": "material", "title": "资料.txt"},
            files={"file": ("repeat.txt", b"material evidence")},
        ).json()["data"]["supplement"]
        assert prepare_one(engine)
        repeated_url = path + "/" + repeated["id"]
        detail = c.get(repeated_url).json()["data"]
        assert (
            post(
                c,
                h,
                repeated_url + "/confirm",
                {
                    "expected_revision": detail["revision"],
                    "acknowledged_risk_ids": [],
                    "confirmation_token": detail["confirmations"][0]["confirmation_token"],
                },
                "confirm-known-material",
            ).status_code
            == 200
        )
        from rpb.adapters.txt_supplements import candidate_sources, freeze_selected
        from rpb.modules.account_config.application.ports import AccountError

        with engine.begin() as conn:
            with pytest.raises(AccountError) as stale:
                freeze_selected(
                    conn,
                    {
                        "project_id": other["id"],
                        "accepted_supplement_revisions": [str(UUID(int=0))],
                    },
                    [repeated["id"]],
                )
            assert stale.value.status == 412 and stale.value.code == "STATE_REVISION_CONFLICT"
            assert not conn.scalar(
                sa.select(
                    sa.exists().where(candidate_sources.c.supplement_id == UUID(repeated["id"]))
                )
            )
        denied = post(
            c, h, runs_path, {**body, "supplement_ids": [repeated["id"]]}, "start-known-material"
        )
        assert (
            denied.status_code == 409
            and denied.json()["error"]["details"]["reason"] == "material_already_published"
        )

        assert manifest["papers"] == []
        detail = c.get(
            root + "/materials/" + member["asset_id"], params={"knowledge_version_id": version}
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["data"]["title"] == "资料"
        assert {src["supplement_id"] for src in detail.json()["data"]["candidate_sources"]} == {
            duplicate["id"],
            repeated["id"],
        }
        (node_id,) = detail.json()["data"]["graph_refs"]
        graph = c.get(
            root + "/graph", params={"knowledge_version_id": version, "focus_node_id": node_id}
        )
        assert graph.status_code == 200, graph.text
        asset_node = next(n for n in graph.json()["data"]["nodes"] if n["id"] == node_id)
        assert asset_node["kind"] == "material" and asset_node["label"] == "资料"

        download = c.get(
            root + "/files/" + member["objects"]["file"] + "/download",
            params={"knowledge_version_id": version},
        )
        assert download.status_code == 200 and download.content == b"material evidence"
        return

    assert (
        post(
            c,
            h,
            url1 + "/cancel",
            {"attempt_id": run["task"]["attempt_id"], "expected_revision": run["revision"]},
            "public-material-cancel",
        ).status_code
        == 200
    )
    assert c.get(classification_url).status_code == 404
    assert c.get(url).status_code == 404
    assert worker.run_once()
    assert c.get(runs_path + "/" + second["id"]).json()["data"]["status"] == "failed"

    # Failed text preparation does not require a model, but still needs an explicit review.
    upload = c.post(
        path + "/upload",
        headers=h | {"Idempotency-Key": "no-text-upload-key"},
        data={"kind": "material", "title": "空资料"},
        files={"file": ("notes.txt", b"  ")},
    )
    bad_id = upload.json()["data"]["supplement"]["id"]
    assert prepare_one(engine)
    item = c.get(path + "/" + bad_id).json()["data"]
    assert (
        post(
            c,
            h,
            path + "/" + bad_id + "/confirm",
            {
                "expected_revision": item["revision"],
                "acknowledged_risk_ids": [],
                "confirmation_token": item["confirmations"][0]["confirmation_token"],
            },
            "no-text-confirm-key",
        ).status_code
        == 200
    )
    queued = post(
        c, h, runs_path, {"mode": "revision_only", "supplement_ids": [bad_id]}, "no-text-start-key"
    ).json()["data"]["run"]
    assert worker.run_once()
    bad_url = runs_path + "/" + queued["id"]
    bad = c.get(bad_url).json()["data"]
    assert bad["config_snapshot"]["model_selection"] is None
    wait = bad["waiting_items"][0]
    proof = wait["confirmation"]
    done = post(
        c,
        h,
        bad_url + "/waiting-items/" + wait["id"] + "/confirm",
        {
            "expected_revision": wait["revision"],
            "candidate_revision": proof["candidate_revision"],
            "subject_revision": proof["subject_revision"],
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [],
        },
        "no-text-review-key",
    ).json()["data"]["run"]
    assert done["status"] == "failed"
    assert done["published_knowledge_version_id"] is None
