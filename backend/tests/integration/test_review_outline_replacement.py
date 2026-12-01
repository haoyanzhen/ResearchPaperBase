"""A whole-outline replacement admits one exact impact and retires the old chapter IDs."""

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_research_sessions import seed_version
from test_review_commands import classify
from test_review_final_editor_browser import seed_final
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters.knowledge_evidence_tables import evidence
from rpb.adapters.review_tables import runs
from rpb.modules.account_config.application.ports import AccountError


@pytest.mark.parametrize(
    "outcome", ["success", "cancel", "failure", "drift", "access_revoked", "commit_failure"]
)
def test_review_replace_existing_outline(subject, outcome):  # noqa: F811
    client, headers, root, app, engine, _ = subject
    model = ready(subject, materials=False)
    pid = UUID(root.rsplit("/", 1)[1])
    run_id, final = seed_final(engine, pid)
    version = final["knowledge_version_id"]
    path = f"{root}/review-runs/{run_id}"
    store = app.state.review_store

    def state():
        with engine.connect() as conn:
            return conn.scalar(sa.select(runs.c.data).where(runs.c.id == run_id))

    original = state()
    (chapter_id,) = original["chapters"]
    brief_id = original["brief_source_id"]
    refs = {"source_ids": [brief_id], "source_revisions": {brief_id: brief_id}}
    old = original["outline"]
    old.update(content_state="manual_confirm")
    chapter = original["chapters"][chapter_id]
    chapter["content"]["content_state"] = "manual_edit"
    receipt = {"chapter_id": chapter_id, "revision": chapter["revision"]}
    registered = {"id": str(uuid4()), "knowledge_version_id": version}
    chapter.update(review_history=[{"id": str(uuid4()), "issues": []}], evidence=[registered])
    original.update(
        secret="test-outline-replacement",
        outline_dependencies=refs,
        confirmation={"revision": old["revision"], "knowledge_version_id": version},
        chapter_confirmations=[receipt],
    )
    with engine.begin() as conn:
        conn.execute(
            evidence.insert().values(
                id=UUID(registered["id"]),
                project_id=pid,
                knowledge_version_id=UUID(version),
                body=registered,
                body_digest="fixture",
                excerpt_digest="fixture",
            )
        )
        conn.execute(runs.update().where(runs.c.id == run_id).values(data=original))

    def preview():
        response = client.post(
            path + "/outline/action-preview",
            headers=headers,
            json={
                "action": "generate",
                "expected_revision": old["revision"],
                "proposed_changes": {"model_selection": model},
            },
        )
        assert response.status_code == 200, response.text
        return response.json()["data"]

    proof = preview()
    assert [
        (i["object"]["id"], i["confirmation_revision"])
        for i in proof["affected_items"]
        if i["kind"] == "confirmation_invalidation"
    ] == [
        (str(run_id), old["revision"]),
        (chapter_id, chapter["revision"]),
    ]
    assert {i["object"]["id"] for i in proof["retained_items"] if i["kind"] == "object"} == {
        chapter_id,
        final["id"],
    }
    assert state() == original
    body = {
        "expected_revision": old["revision"],
        "model_selection": model,
        "acknowledged_risk_ids": [],
    }

    def generate(payload, key=None):
        return post(client, headers, path + "/outline/generate", payload, key or str(uuid4()))

    assert generate(body).json()["error"]["code"] == "STATE_CONFIRMATION_REQUIRED"
    body["confirmation_token"] = proof["confirmation_token"]
    assert (
        generate(dict(body, model_selection=dict(model, model_id="different"))).json()["error"][
            "code"
        ]
        == "STATE_CONFIRMATION_STALE"
    )
    next_version = seed_version(engine, pid)
    assert generate(body).json()["error"]["code"] == "STATE_CONFIRMATION_STALE"
    body["confirmation_token"] = preview()["confirmation_token"]
    assert generate(body).status_code == 409  # Original saved brief is still private.
    classify(client, headers, root + "/material-sources/" + brief_id + "/classification")
    key = str(uuid4())
    accepted = generate(body, key)
    assert accepted.status_code == 202, accepted.text
    task = accepted.json()["data"]
    assert generate(body, key).json()["data"] == task
    assert generate(body).json()["error"]["code"] == "LOCK_CONTENT_BUSY"
    assert state() == original
    seed_version(engine, pid)
    job = store.claim()
    assert job and job["knowledge_version_id"] == next_version
    chapter_path = path + "/chapters/" + chapter_id
    blocked = client.patch(
        chapter_path,
        headers=headers,
        json={
            "expected_revision": chapter["revision"],
            "markdown": "Concurrent edit",
        },
    )
    assert blocked.json()["error"]["code"] == "LOCK_CONTENT_BUSY"
    proposal = {
        "title": "New outline",
        "abstract_prompt": "New abstract",
        "chapters": [
            {
                "title": old["chapters"][0]["title"],
                "type": "methods",
                "required": True,
                "key_points": ["source"],
                "risk_codes": [],
                "support_summary": "fixture",
            }
        ],
        "review_issues": [],
        "input_dependencies": job["input_dependencies"],
    }
    if outcome == "cancel":
        running = client.get(task["status_url"]).json()["data"]
        assert (
            post(
                client,
                headers,
                running["cancel_url"],
                {
                    "expected_revision": running["revision"],
                    "attempt_id": running["attempt_id"],
                },
            ).status_code
            == 200
        )
        with pytest.raises(AccountError):
            store.finish(job, proposal)
        assert state() == original
        return
    if outcome == "failure":
        store.fail(job, "PROVIDER_RESPONSE_INVALID")
        assert state() == original
        return
    if outcome == "access_revoked":
        classification_url = root + "/material-sources/" + brief_id + "/classification"
        for kind in ("private", "public"):
            current = client.get(classification_url).json()["data"]
            corrected = post(
                client,
                headers,
                classification_url + "/correct",
                {
                    "expected_revision": current["revision"],
                    "content_revision": brief_id,
                    "classification": kind,
                    "basis": "Reexamined the source",
                    "explicit_confirmation": True,
                },
                str(uuid4()),
            )
            assert corrected.status_code == 200, corrected.text
        with pytest.raises(AccountError, match="STATE_OPERATION_NOT_ALLOWED"):
            store.finish(job, proposal)
        assert state() == original
        return
    if outcome == "commit_failure":

        def reject_update(conn, clause, *args):
            if getattr(clause, "table", None) is runs and getattr(clause, "is_update", False):
                raise RuntimeError("Fixture rejects run persistence")

        sa.event.listen(engine, "before_execute", reject_update)
        try:
            with pytest.raises(RuntimeError, match="Fixture rejects"):
                store.finish(job, proposal)
        finally:
            sa.event.remove(engine, "before_execute", reject_update)
        assert state() == original
        assert client.get(task["status_url"]).json()["data"]["execution_status"] == "running"
        return
    if outcome == "drift":
        with engine.begin() as conn:
            original["chapters"][chapter_id]["confirmed_revision"] = None
            conn.execute(runs.update().where(runs.c.id == run_id).values(data=original))
        with pytest.raises(AccountError, match="STATE_REVISION_CONFLICT"):
            store.finish(job, proposal)
        assert state() == original
        return
    store.finish(job, proposal)
    saved = state()
    current = saved["outline"]
    assert (
        current["revision"] != old["revision"] and current["knowledge_version_id"] == next_version
    )
    assert current["confirmed_revision"] is None
    (new_id,) = saved["chapters"]
    assert new_id != chapter_id and saved["chapters"][new_id]["content"] is None
    assert saved["outline_history"][-1] == {"outline": old, "dependencies": refs}
    assert saved["outline_confirmation_history"][-1] == original["confirmation"]
    assert saved["chapter_confirmations"] == [receipt]
    assert client.get(chapter_path).json()["data"] == dict(chapter, confirmations=[])
    assert (
        client.patch(
            chapter_path,
            headers=headers,
            json={
                "expected_revision": chapter["revision"],
                "markdown": "Rewrite history",
            },
        ).status_code
        == 404
    )
    assert saved["finals"] == original["finals"] and saved["current_final_id"] == final["id"]
    assert (
        "OUTLINE_NOT_CONFIRMED"
        in client.get(path + "/finalization-preview").json()["data"]["blocked_reasons"]
    )
