"""Saved outline edits, exact revision review, cancellation and protected confirmation."""

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_account_storage import migrate
from test_research_sessions import seed_version
from test_review_commands import classify
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters.review_tables import runs, tasks
from rpb.modules.account_config.application.ports import AccountError


def test_review_existing_outline_edit_review_and_confirm(subject, db):  # noqa: F811
    c, headers, root, app, engine, _ = subject
    pid = UUID(root.split("/")[-1])
    v1 = seed_version(engine, pid)
    model = ready(subject, materials=False)
    run = post(
        c, headers, root + "/review-runs", {"topic": "Stars", "model_selection": model}
    ).json()["data"]["run"]
    store = app.state.review_store
    url = root + "/review-runs/" + run["id"]
    classify(c, headers, root + "/material-sources/" + run["brief_source_id"] + "/classification")

    def read():
        return c.get(url + "/outline").json()["data"]

    def command(path, body):
        return post(c, headers, url + path, body, str(uuid4()))

    def confirm(proof, rev, risks):
        return command(
            "/outline/confirm",
            {
                "expected_revision": rev,
                "confirmation_token": proof["confirmation_token"],
                "acknowledged_risk_ids": risks,
            },
        )

    job = store.claim()
    plan = {
        "title": "Stars",
        "type": "Methods",
        "required": True,
        "key_points": ["Mass"],
        "support_summary": "Limited",
        "risk_codes": ["low"],
    }
    store.finish(
        job,
        {
            "expanded_brief": {"topic": "Stars", "scope": "Census", "background": "Sky"},
            "title": "Outline",
            "abstract_prompt": "Describe",
            "chapters": [plan, dict(plan, title="Sources")],
            "review_issues": [{"description": "Short", "suggestion": "Expand"}],
            "input_dependencies": job["input_dependencies"],
        },
    )
    old = read()
    assert confirm(old["confirmations"][0], old["revision"], ["low"]).status_code == 200
    assert read()["content_state"] == "manual_confirm"

    def patch(plans, token=None):
        return c.patch(
            url + "/outline",
            headers=headers,
            json={
                "expected_revision": old["revision"],
                "chapters": plans,
                "confirmation_token": token,
                "acknowledged_risk_ids": [],
            },
        )

    a, b = [
        {k: v for k, v in row.items() if k not in ("risk_codes", "support_summary")}
        for row in old["chapters"]
    ]
    chapter_path = "/chapters/" + a["id"]
    chapter_request = {
        "model_selection": model,
        "acknowledged_risk_ids": [],
        "expected_revision": c.get(url + chapter_path).json()["data"]["revision"],
    }
    assert command(chapter_path + "/generate", chapter_request).status_code == 202
    writing = store.claim()
    store.finish(
        writing,
        {
            "markdown": "Original observations",
            "evidence": [],
            "review_issues": [],
            "input_dependencies": writing["input_dependencies"],
        },
    )
    chapter_request["expected_revision"] = c.get(url + chapter_path).json()["data"]["revision"]
    changed = [
        dict(b, type="Discussion", order=0),
        dict(a, title="Data", key_points=["ages"], order=1),
    ]
    assert patch(changed).status_code == 409
    for invalid in [[dict(a, id=str(uuid4())), b], [a, dict(b, id=a["id"])], [a, dict(b, order=0)]]:
        assert patch(invalid).status_code == 422
    preview = c.post(
        url + "/outline/action-preview",
        headers=headers,
        json={
            "action": "edit",
            "expected_revision": old["revision"],
            "proposed_changes": {"chapters": changed},
        },
    ).json()["data"]
    assert [
        item["confirmation_revision"]
        for item in preview["affected_items"]
        if item["kind"] == "confirmation_invalidation"
    ] == [old["revision"]]
    assert (
        patch(
            [dict(changed[0], required=False), changed[1]], preview["confirmation_token"]
        ).status_code
        == 409
    )
    saved = patch(changed, preview["confirmation_token"])
    assert saved.status_code == 200, saved.text
    new = read()
    assert new["assessment_required"] and new["confirmations"] == [] and new["review_issues"] == []
    assert [p["id"] for p in new["chapters"]] == [b["id"], a["id"]]
    assert (
        new["trace"]["source_action"] == "Review.EditOutline" and new["revision"] != old["revision"]
    )
    assert confirm(old["confirmations"][0], new["revision"], ["low"]).status_code == 409
    assert c.get(url + "/finalization-preview").json()["data"]["blocked_reasons"]
    rev = new["revision"]
    gen = {"expected_revision": rev, "model_selection": model, "acknowledged_risk_ids": []}
    assert command("/outline/review", gen).status_code == 409
    classify(c, headers, root + "/material-sources/" + rev + "/classification")
    v2 = seed_version(engine, pid)
    first = command("/outline/review", gen)
    assert first.status_code == 202, first.text
    task = first.json()["data"]
    assert task["operation_id"] == "Review.ReviewOutline" and task["knowledge_version_id"] == v2
    assert command("/outline/review", gen).status_code == 409
    running = store.claim()
    v3 = seed_version(engine, pid)
    task = c.get(task["status_url"]).json()["data"]
    cancel = post(
        c,
        headers,
        task["cancel_url"],
        {"attempt_id": task["attempt_id"], "expected_revision": task["revision"]},
        str(uuid4()),
    )
    assert cancel.status_code == 200, cancel.text
    proposal = {
        "chapters": [
            {"support_summary": "Sparse", "risk_codes": ["low_new"]},
            {"support_summary": "OK", "risk_codes": []},
        ],
        "review_issues": [{"description": "Limited sources", "suggestion": "Check new work"}],
        "input_dependencies": running["input_dependencies"],
    }
    with pytest.raises(AccountError):
        store.finish(running, proposal)
    assert read() == new
    assert command("/outline/review", gen).json()["data"]["knowledge_version_id"] == v3
    running = store.claim()
    store.finish(running, proposal)
    reviewed = read()
    assert (
        reviewed["revision"] == rev
        and reviewed["trace"] == new["trace"]
        and reviewed["knowledge_version_id"] == v1
    )
    assert not reviewed["assessment_required"] and reviewed["confirmed_revision"] is None
    record = reviewed["review_history"][-1]
    assert record["content_revision"] == rev and record["knowledge_version_id"] == v3
    assert record["chapters"][0]["id"] == b["id"] and [
        r["id"] for r in reviewed["confirmations"][0]["risks"]
    ] == ["low_new"]
    assert confirm(reviewed["confirmations"][0], rev, []).status_code == 422
    assert confirm(reviewed["confirmations"][0], rev, ["low_new"]).status_code == 200
    assert read()["confirmed_revision"] == rev and read()["content_state"] == "manual_edit"
    with engine.connect() as conn:
        state = conn.scalar(sa.select(runs.c.data).where(runs.c.id == UUID(run["id"])))
    assert state["outline_history"][0]["outline"]["review_issues"] == old["review_issues"]
    assert state["outline_confirmation_history"][0]["revision"] == old["revision"]

    assert command("/outline/review", gen).status_code == 202
    stable = store.claim()
    store.finish(stable, proposal)
    assert read()["confirmed_revision"] == rev
    assert command("/outline/review", gen).status_code == 202
    changing = store.claim()
    proposal["chapters"][1] = {"support_summary": "Additional risk", "risk_codes": ["added"]}
    store.finish(changing, proposal)
    updated = read()
    assert updated["revision"] == rev and not updated["confirmed_revision"]
    assert len(updated["review_history"]) == len(reviewed["review_history"]) + 2
    assert confirm(reviewed["confirmations"][0], rev, ["low_new"]).status_code == 409
    assert confirm(updated["confirmations"][0], rev, ["low_new", "added"]).status_code == 200
    with engine.connect() as conn:
        state = conn.scalar(sa.select(runs.c.data).where(runs.c.id == UUID(run["id"])))
    assert state["confirmation"]["assessment_id"] == updated["assessment_id"]
    assert state["outline_confirmation_history"][-1]["assessment_id"] == reviewed["assessment_id"]

    # The existing body predates the manual outline. Both operations actually send the
    # new plan to the model, so its own classification applies even after confirmation.
    source_url = root + "/material-sources/" + rev + "/classification"

    def correct(kind):
        current = c.get(source_url).json()["data"]
        result = post(
            c,
            headers,
            source_url + "/correct",
            {
                "expected_revision": current["revision"],
                "content_revision": rev,
                "classification": kind,
                "basis": "Reviewed source classification",
                "explicit_confirmation": True,
            },
            str(uuid4()),
        )
        assert result.status_code == 200, result.text

    assert reviewed["review_history"][0]["content_revision"] == old["revision"]
    for operation in ["generate", "review"]:
        correct("private")
        assert command(chapter_path + "/" + operation, chapter_request).status_code == 409
        correct("public")
        admitted = command(chapter_path + "/" + operation, chapter_request)
        assert admitted.status_code == 202, admitted.text
        current = store.claim()
        assert rev in current["input_dependencies"]["source_ids"]
        correct("private")
        correct("public")
        with pytest.raises(AccountError):
            with store.permit(current):
                pytest.fail("Model input read after classification was revoked")
        store.fail(current, "STATE_OPERATION_NOT_ALLOWED")
    assert c.get(url + chapter_path).json()["data"]["content"]["content"] == "Original observations"

    with engine.connect() as conn:
        task_rows = conn.execute(sa.select(tasks).order_by(tasks.c.id)).all()
        assert any(row.operation == "outline_review" for row in task_rows)
    migrate(engine, db[1], "downgrade", "0031_review_outline_assessment")
    with pytest.raises(RuntimeError, match="outline review records exist"):
        migrate(engine, db[1], "downgrade", "0030_review_final_tasks")
    with engine.connect() as conn:
        assert (
            conn.scalar(sa.text("SELECT version_num FROM alembic_version"))
            == "0031_review_outline_assessment"
        )
        assert conn.execute(sa.select(tasks).order_by(tasks.c.id)).all() == task_rows
    migrate(engine, db[1], "upgrade", "head")


def test_review_outline_migration_empty_round_trip(db):
    engine, config = db
    definition = sa.text(
        "SELECT pg_get_constraintdef(oid) FROM pg_constraint "
        "WHERE conrelid = 'review_generation_tasks'::regclass "
        "AND conname = 'review_generation_tasks_operation_check'"
    )
    with engine.connect() as conn:
        original = conn.scalar(definition)
        assert all(
            f"'{op}'" in original for op in ("final_components", "outline_review", "chapter_review")
        )
        assert conn.scalar(sa.select(sa.func.count()).select_from(tasks)) == 0
    migrate(engine, config, "downgrade", "0030_review_final_tasks")
    try:
        with engine.connect() as conn:
            assert (
                conn.scalar(sa.text("SELECT version_num FROM alembic_version"))
                == "0030_review_final_tasks"
            )
            previous = conn.scalar(definition)
            assert "'outline_review'" not in previous
            assert all(
                f"'{op}'" in previous
                for op in ("chapter", "outline", "chapter_review", "finalize", "final_review")
            )
    finally:
        migrate(engine, config, "upgrade", "head")
    with engine.connect() as conn:
        assert conn.scalar(definition) == original
        assert (
            conn.scalar(sa.text("SELECT version_num FROM alembic_version"))
            == "0032_review_final_components"
        )


def test_review_outline_selective_edit_and_concurrent_saves(subject, monkeypatch):  # noqa: F811
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from test_review_final_editor_browser import seed_final

    c, h, root, app, engine, _ = subject
    ready(subject, materials=False)
    pid = UUID(root.split("/")[-1])
    rid, oldfinal = seed_final(engine, pid)
    url = f"{root}/review-runs/{rid}/outline"
    query = sa.select(runs.c.data).where(runs.c.id == rid)
    with engine.begin() as conn:
        state = conn.scalar(query)
        outline = state["outline"]
        old = outline["chapters"][0]
        old["type"] = "background"
        old.update(required=False)
        first = old["id"]
        second = str(uuid4())
        state["chapters"][first]["required"] = False
        state["chapters"][second] = {**state["chapters"][first], "id": second}
        outline["chapters"].append(dict(old, id=second, order=1))
        outline.update(content_state="manual_confirm", trace={"at": "2026-12-01T00:00:00Z"})
        brief = state["brief_source_id"]
        state.update(
            secret="scope",
            outline_dependencies={"source_ids": [brief], "source_revisions": {brief: brief}},
        )
        conn.execute(runs.update().where(runs.c.id == rid).values(data=state))

    def prepare(label):
        editable = [
            {
                key: value
                for key, value in plan.items()
                if key not in {"support_summary", "risk_codes"}
            }
            for plan in outline["chapters"]
        ]
        editable[0]["title"] = label
        rev = outline["revision"]
        response = c.post(
            url + "/action-preview",
            headers=h,
            json={
                "action": "edit",
                "proposed_changes": {"chapters": editable},
                "expected_revision": rev,
            },
        )
        assert response.status_code == 200, response.text
        proof = response.json()["data"]
        impacted = {
            item["object"]["id"]
            for item in proof["affected_items"]
            if item["kind"] == "confirmation_invalidation"
        }
        assert impacted == {str(rid), first}
        return {
            "chapters": editable,
            "expected_revision": rev,
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [],
        }

    one, two = prepare("One"), prepare("Two")

    def fail_update(conn, clause, *args):
        if getattr(clause, "table", None) is runs and getattr(clause, "is_update", False):
            raise RuntimeError("Injected transaction error")

    sa.event.listen(engine, "after_execute", fail_update)
    try:
        assert c.patch(url, headers=h, json=one).status_code == 500
    finally:
        sa.event.remove(engine, "after_execute", fail_update)
    with engine.connect() as conn:
        assert conn.scalar(query) == state
    started, release, contender = Event(), Event(), Event()
    invoke = app.state.review_store.invoke

    def observe(op, token, csrf, target, data, *args):
        if op == "edit_outline" and data["body"]["chapters"][0]["title"] == "Two":
            contender.set()
        return invoke(op, token, csrf, target, data, *args)

    def hold(conn, clause, *args):
        if getattr(clause, "table", None) is runs and getattr(clause, "is_update", False):
            started.set()
            assert release.wait(10)

    monkeypatch.setattr(app.state.review_store, "invoke", observe)
    sa.event.listen(engine, "after_execute", hold)
    try:
        with ThreadPoolExecutor(max_workers=2) as workers:
            winner = workers.submit(c.patch, url, headers=h, json=one)
            try:
                assert started.wait(10)
                loser = workers.submit(c.patch, url, headers=h, json=two)
                assert contender.wait(10)
            finally:
                release.set()
            assert winner.result().status_code == 200
            assert loser.result().status_code == 412
    finally:
        sa.event.remove(engine, "after_execute", hold)
    with engine.connect() as conn:
        changed = conn.scalar(query)
    assert changed["chapters"][second] == state["chapters"][second]
    assert changed["chapters"][first]["confirmed_revision"] is None
    assert changed["chapters"][first]["outline_reconfirmation_required"]
    assert changed["chapters"][first]["content"] == state["chapters"][first]["content"]
    assert changed["finals"][oldfinal["id"]] == oldfinal
    preview = c.get(url.removesuffix("/outline") + "/finalization-preview").json()["data"]
    assert "OUTLINE_RECONFIRMATION_REQUIRED" in preview["blocked_reasons"]
