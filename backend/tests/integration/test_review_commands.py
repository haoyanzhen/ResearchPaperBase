# ruff: noqa: F811
"""Browser-facing Review authorization, identity, receipts and content protection."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import sqlalchemy as sa
from test_project_commands import create
from test_research_sessions import seed_version
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters.review_tables import commands, runs, tasks


def expire_receipts(engine):
    with engine.begin() as conn:
        conn.execute(commands.update().values(expires_at=datetime.now(UTC) - timedelta(days=1)))


def classify(c, h, url):
    current = c.get(url).json()["data"]
    response = post(
        c,
        h,
        url + "/confirm",
        {
            "expected_revision": current["revision"],
            "content_revision": current["source"]["content_revision"],
            "classification": "public",
            "basis": "Published astronomy observations",
            "explicit_confirmation": True,
        },
    )
    assert response.status_code == 200, response.text


def test_create_rejection_rollback_and_cross_project_reads(subject):
    c, h, root, app, engine, _ = subject
    path = root + "/review-runs"
    selection = ready(subject, materials=False)
    body = {"topic": "Photometry", "model_selection": selection}
    assert post(c, h, path, body).status_code == 404
    seed_version(engine, root.split("/")[-1])
    assert post(c, {}, path, body).status_code == 403
    assert post(c, h, path, dict(body, topic="A\x00B")).status_code == 422
    assert (
        post(
            c, h, path, dict(body, model_selection=dict(selection, model_id="untested"))
        ).status_code
        == 409
    )

    def reject(conn, clause, *args):
        if getattr(clause, "table", None) is commands and getattr(clause, "is_insert", False):
            raise RuntimeError("Controlled receipt failure")

    sa.event.listen(engine, "before_execute", reject)
    try:
        assert post(c, h, path, body).status_code == 500
    finally:
        sa.event.remove(engine, "before_execute", reject)
    with engine.connect() as conn:
        for table in (runs, tasks, commands):
            assert conn.scalar(sa.select(sa.func.count()).select_from(table)) == 0
    accepted = post(c, h, path, body)
    assert accepted.status_code == 202, accepted.text
    result = accepted.json()["data"]
    expire_receipts(engine)
    assert post(c, h, path, body).json()["data"] == result
    assert post(c, h, path, dict(body, topic="Different")).status_code == 409
    assert c.get(result["task"]["status_url"]).json()["data"]["execution_status"] == "queued"
    other = create(c, h, key="review-second-project").json()["data"]["id"]
    seed_version(engine, other)
    assert c.get(f"/api/v1/projects/{other}/review-runs/{result['run']['id']}").status_code == 404
    assert c.get(path, headers={"X-Expected-Actor": str(uuid4())}).status_code == 401


def test_chapter_pending_generation_edit_and_scoped_regeneration(subject):
    c, h, root, app, engine, _ = subject
    version = seed_version(engine, root.split("/")[-1])
    model = ready(subject, materials=False)
    result = post(
        c, h, root + "/review-runs", {"topic": "Observations", "model_selection": model}
    ).json()["data"]
    run = result["run"]
    store = app.state.review_store
    url = root + "/review-runs/" + run["id"]
    classify(c, h, root + "/material-sources/" + run["brief_source_id"] + "/classification")
    job = store.claim()
    store.finish(
        job,
        {
            "title": "Observations",
            "abstract_prompt": "Review the data",
            "chapters": [
                {
                    "title": "Data",
                    "type": "Methods",
                    "key_points": ["Source"],
                    "support_summary": "Sparse",
                    "risk_codes": ["low"],
                    "required": True,
                }
            ],
            "review_issues": [
                {"description": "Limited support", "suggestion": "Add an observation"}
            ],
            "input_dependencies": job["input_dependencies"],
        },
    )
    outline = c.get(url + "/outline").json()["data"]
    issue = outline["review_issues"][0]
    assert (
        issue["source_revision"] == outline["revision"] and issue["knowledge_version_id"] == version
    )
    assert issue["id"] and issue["revision"] and issue["resolution"] == "open"
    assert issue["actor_id"] is None and issue["resolved_at"] is None
    chapter_url = url + "/chapters/" + outline["chapters"][0]["id"]
    pending = c.get(chapter_url).json()["data"]
    generate = {
        "expected_revision": pending["revision"],
        "model_selection": model,
        "acknowledged_risk_ids": [],
    }
    assert post(c, h, chapter_url + "/generate", generate).status_code == 409
    auth = outline["confirmations"][0]
    confirm = {
        "expected_revision": outline["revision"],
        "confirmation_token": auth["confirmation_token"],
        "acknowledged_risk_ids": [],
    }
    assert post(c, h, url + "/outline/confirm", confirm).status_code == 422
    confirm["acknowledged_risk_ids"] = ["low"]
    assert post(c, h, url + "/outline/confirm", confirm).status_code == 200
    assert pending["content"] is None and pending["trace"] is None
    generated = post(c, h, chapter_url + "/generate", generate)
    assert generated.status_code == 202, generated.text
    expire_receipts(engine)
    assert (
        post(c, h, chapter_url + "/generate", generate).json()["data"] == generated.json()["data"]
    )
    changed = dict(generate, acknowledged_risk_ids=["different"])
    conflict = post(c, h, chapter_url + "/generate", changed)
    assert conflict.json()["error"]["code"] == "STATE_IDEMPOTENCY_CONFLICT"

    assert (
        post(c, h, chapter_url + "/generate", generate, "duplicate-but-other-key").status_code
        == 409
    )
    assert c.get(chapter_url).json()["data"] == pending
    job = store.claim()

    def commit_markdown(text):
        store.finish(
            job,
            {
                "markdown": text,
                "evidence": [],
                "review_issues": [{"description": "Missing context", "suggestion": "Clarify"}],
                "input_dependencies": job["input_dependencies"],
            },
        )

    commit_markdown("No project evidence.")
    draft = c.get(chapter_url).json()["data"]
    assert draft["knowledge_version_id"] == version and draft["id"] == pending["id"]

    def edit(base, text):
        return c.patch(
            chapter_url, headers=h, json={"expected_revision": base["revision"], "markdown": text}
        )

    assert edit(pending, "stale").status_code == 412
    assert edit(draft, "A\x00B").status_code == 422
    human = "星" * 30000 + " Human Markdown [999]\n"
    updated = edit(draft, human).json()["data"]
    assert (
        updated["content"]["content"] == human
        and updated["content"]["content_state"] == "manual_edit"
    )
    assert updated["citation_issues"][0]["source_revision"] == updated["revision"]
    assert updated["evidence"] == []
    assert updated["review_history"] == draft["review_history"]
    old_issue = updated["review_history"][0]["issues"][0]
    assert old_issue["source_revision"] == draft["revision"] != updated["revision"]
    assert old_issue["knowledge_version_id"] == version and old_issue["resolution"] == "open"
    generate["expected_revision"] = updated["revision"]
    assert (
        post(c, h, chapter_url + "/generate", generate, "unconfirmed-overwrite").status_code == 409
    )
    assert c.get(chapter_url).json()["data"] == updated

    def preview(current):
        return c.post(
            chapter_url + "/action-preview",
            headers=h,
            json={
                "action": "generate",
                "expected_revision": current["revision"],
                "proposed_changes": {"model_selection": model},
            },
        ).json()["data"]

    proof = preview(updated)
    latest = edit(updated, "Second manual revision").json()["data"]
    generate.update(
        expected_revision=latest["revision"], confirmation_token=proof["confirmation_token"]
    )
    assert (
        post(c, h, chapter_url + "/generate", generate, "stale-overwrite-token").status_code == 409
    )
    assert c.get(chapter_url).json()["data"] == latest
    generate["confirmation_token"] = preview(latest)["confirmation_token"]
    replacement = post(c, h, chapter_url + "/generate", generate, "allowed-replacement")
    assert replacement.status_code == 202, replacement.text
    assert (
        post(c, h, chapter_url + "/generate", generate, "allowed-replacement").json()["data"]
        == replacement.json()["data"]
    )
    assert c.get(chapter_url).json()["data"] == latest
    job = store.claim()
    commit_markdown("Replacement draft")
    new = c.get(chapter_url).json()["data"]
    assert (
        new["content"]["content_state"] == "agent_draft"
        and new["content"]["content"] == "Replacement draft"
    )
    assert new["revision"] != latest["revision"]


def test_version_pin_survives_default_head_removal(subject):
    """End-of-transaction restraint allows whole Project cleanup, not loss of a pinned version."""
    from uuid import UUID

    import pytest
    from sqlalchemy.exc import IntegrityError, ProgrammingError

    from rpb.adapters.knowledge_tables import heads, versions

    c, h, root, _, engine, _ = subject
    version = UUID(seed_version(engine, root.split("/")[-1]))
    model = ready(subject, materials=False)
    result = post(c, h, root + "/review-runs", {"topic": "Pinned", "model_selection": model})
    assert result.status_code == 202
    # The publication trigger rejects deleting a sealed version before FK checks run.
    with pytest.raises(ProgrammingError, match="published knowledge versions are immutable"):
        with engine.begin() as conn:
            conn.execute(heads.delete().where(heads.c.version_id == version))
            conn.execute(versions.delete().where(versions.c.id == version))
    # Independently exercise the deferred Review pin: statement succeeds, commit refuses it.
    task_id = UUID(result.json()["data"]["task"]["task_id"])
    with engine.connect() as conn:
        transaction = conn.begin()
        conn.execute(
            tasks.update().where(tasks.c.id == task_id).values(knowledge_version_id=uuid4())
        )
        with pytest.raises(
            IntegrityError, match="review_generation_tasks_project_id_knowledge_version_id_fkey"
        ):
            transaction.commit()
    assert c.get(result.json()["data"]["task"]["status_url"]).json()["data"][
        "knowledge_version_id"
    ] == str(version)


def test_project_archive_binds_review_impact_and_revokes_pending_task(subject):
    from test_project_maintenance import archive, confirmed, preview

    c, h, root, app, engine, _ = subject
    seed_version(engine, root.split("/")[-1])
    model = ready(subject, materials=False)
    project = c.get(root).json()["data"]
    before = confirmed(preview(c, h, root, project).json()["data"])
    task = post(c, h, root + "/review-runs", {"topic": "Archive", "model_selection": model}).json()[
        "data"
    ]["task"]
    assert archive(c, h, root, before).status_code == 409
    live = preview(c, h, root, project).json()["data"]
    affected = [item for item in live["affected_items"] if item["object"]["id"] == task["task_id"]]
    assert len(affected) == 1 and affected[0]["attempt_id"] == task["attempt_id"]
    assert archive(c, h, root, confirmed(live)).status_code == 200
    assert c.get(task["status_url"]).json()["data"]["execution_status"] == "cancelled"
    assert app.state.review_store.claim() is None
