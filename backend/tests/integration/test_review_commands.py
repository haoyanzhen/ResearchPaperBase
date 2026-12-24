# ruff: noqa: F811
"""Browser-facing Review authorization, identity, receipts and content protection."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_project_commands import create
from test_research_sessions import seed_version
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters.project import projects
from rpb.adapters.review_tables import commands, runs, tasks
from rpb.adapters.search_terms import load, save
from rpb.modules.account_config.application.ports import AccountError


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
    assert (
        c.get(f"/api/v1/projects/{other}/review-runs/{result['run']['id']}/brief").status_code
        == 404
    )
    assert c.get(path, headers={"X-Expected-Actor": str(uuid4())}).status_code == 401
    brief_url = path + "/" + result["run"]["id"] + "/brief"
    assert c.get(brief_url, headers={"X-Expected-Actor": str(uuid4())}).status_code == 401
    with engine.begin() as conn:
        conn.execute(
            projects.update()
            .where(projects.c.id == UUID(root.split("/")[-1]))
            .values(status="deleted")
        )
    assert c.get(brief_url).status_code == 404
    c.cookies.clear()
    assert c.get(brief_url).status_code == 401


def test_chapter_pending_generation_edit_and_scoped_regeneration(subject, db):
    c, h, root, app, engine, _ = subject
    version = seed_version(engine, root.split("/")[-1])
    model = ready(subject, materials=False)
    result = post(
        c, h, root + "/review-runs", {"topic": "Observations", "model_selection": model}
    ).json()["data"]
    run = result["run"]
    store = app.state.review_store
    url = root + "/review-runs/" + run["id"]
    brief = c.get(url + "/brief").json()["data"]
    assert brief["topic"] == "Observations" and brief["expanded_brief"] is None
    assert brief["knowledge_version_id"] == version
    assert brief["revision"] == brief["trace"]["content_revision"] == run["brief_source_id"]
    assert brief["trace"]["actor_id"] and brief["trace"]["at"] == run["created_at"]
    # Reopen a pre-expansion Run using the creating task's frozen attribution.
    with engine.begin() as conn:
        state = conn.scalar(sa.select(runs.c.data).where(runs.c.id == UUID(run["id"])))
        del state["brief_version"], state["brief_author"]
        conn.execute(runs.update().where(runs.c.id == UUID(run["id"])).values(data=state))
    assert c.get(url + "/brief").json()["data"] == brief
    expanded = {"topic": "Variable stars", "scope": "Light curves", "background": "Photometry"}
    classify(c, h, root + "/material-sources/" + run["brief_source_id"] + "/classification")
    job = store.claim()
    store.finish(
        job,
        {
            "expanded_brief": expanded,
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
    assert c.get(url + "/brief").json()["data"] == dict(brief, expanded_brief=expanded)
    # Agent policy restricts model dispatch, not a human reopening their project.
    with engine.begin() as conn:
        project = conn.execute(sa.select(projects)).mappings().one()
        materials = load(conn, project)
        source_info = materials["sources"][run["brief_source_id"]]["classification"]
        source_info["confirmation_status"] = "unconfirmed"
        save(conn, project, materials)
    assert c.get(url + "/brief").json()["data"] == dict(brief, expanded_brief=expanded)
    with engine.begin() as conn:
        project = conn.execute(sa.select(projects)).mappings().one()
        materials = load(conn, project)
        materials["sources"][run["brief_source_id"]]["classification"]["confirmation_status"] = (
            "confirmed"
        )
        save(conn, project, materials)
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
                "review_issues": [
                    {"description": "Missing context", "suggestion": "Clarify"},
                    {"description": "Check terminology", "suggestion": "Use the source term"},
                ],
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

    def unchanged_content(expected, confirmable=True):
        actual = c.get(chapter_url).json()["data"]
        proofs = actual.pop("confirmations")
        assert actual == {k: v for k, v in expected.items() if k != "confirmations"}
        if confirmable:
            assert len(proofs) == 1 and proofs[0]["subject_revision"] == expected["revision"]
            assert proofs[0]["action"] == "confirm" and proofs[0]["target"]["id"] == expected["id"]
        else:
            assert proofs == []

    generate["expected_revision"] = updated["revision"]
    assert (
        post(c, h, chapter_url + "/generate", generate, "unconfirmed-overwrite").status_code == 409
    )
    unchanged_content(updated)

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
    unchanged_content(latest)
    generate["confirmation_token"] = preview(latest)["confirmation_token"]
    brief_preview = c.post(
        url + "/brief/action-preview",
        headers=h,
        json={
            "action": "edit",
            "expected_revision": brief["revision"],
            "proposed_changes": {"scope": "New scope"},
        },
    )
    assert brief_preview.status_code == 200, brief_preview.text
    replacement = post(c, h, chapter_url + "/generate", generate, "allowed-replacement")
    assert replacement.status_code == 202, replacement.text
    assert (
        post(c, h, chapter_url + "/generate", generate, "allowed-replacement").json()["data"]
        == replacement.json()["data"]
    )
    unchanged_content(latest, confirmable=False)
    for action, extra in (("ignore", {}), ("apply", {"replacement_markdown": "Blocked"})):
        denied = post(
            c,
            h,
            chapter_url + f"/issues/{old_issue['id']}/resolve",
            dict(
                expected_revision=latest["revision"],
                issue_revision=old_issue["revision"],
                action=action,
                **extra,
            ),
            f"queued-issue-{action}",
        )
        assert denied.status_code == 409 and denied.json()["error"]["code"] == "LOCK_CONTENT_BUSY"
    unchanged_content(latest, confirmable=False)
    scope_change = c.patch(
        url + "/brief",
        headers=h,
        json={
            "scope": "New scope",
            "expected_revision": brief["revision"],
            "confirmation_token": brief_preview.json()["data"]["confirmation_token"],
            "acknowledged_risk_ids": [],
        },
    )
    assert (
        scope_change.status_code == 409
        and scope_change.json()["error"]["code"] == "LOCK_CONTENT_BUSY"
    )
    concurrent_review = post(
        c,
        h,
        chapter_url + "/review",
        {
            "model_selection": model,
            "expected_revision": latest["revision"],
            "acknowledged_risk_ids": [],
        },
        "review-during-generation",
    )
    assert (
        concurrent_review.status_code == 409
        and concurrent_review.json()["error"]["code"] == "LOCK_CONTENT_BUSY"
    )
    denied = edit(latest, "Concurrent edit")
    assert denied.status_code == 409 and denied.json()["error"]["code"] == "LOCK_CONTENT_BUSY"
    job = store.claim()
    with engine.begin() as conn:
        conn.execute(
            projects.update()
            .where(projects.c.id == UUID(root.split("/")[-1]))
            .values(authority_epoch=projects.c.authority_epoch + 1)
        )
    with pytest.raises(AccountError, match="STATE_OPERATION_NOT_ALLOWED"):
        with store.permit(job):
            pytest.fail("Revoked replacement reached the model")
    with pytest.raises(AccountError, match="STATE_OPERATION_NOT_ALLOWED"):
        commit_markdown("Result after authorization changed")
    store.fail(job, "STATE_OPERATION_NOT_ALLOWED")
    unchanged_content(latest)
    generate["confirmation_token"] = preview(latest)["confirmation_token"]
    retry = post(c, h, chapter_url + "/generate", generate, "retry-after-failure")
    assert retry.status_code == 202, retry.text
    with pytest.raises(AccountError):
        commit_markdown("Late response from the failed attempt")
    unchanged_content(latest, confirmable=False)
    job = store.claim()
    store.finish(
        job,
        {
            "unverified": True,
            "unverified_paragraphs": [1],
            "markdown": "Incomplete preview",
            "evidence": [],
            "input_dependencies": job["input_dependencies"],
        },
    )
    retained = c.get(chapter_url).json()["data"]
    assert retained.pop("unverified_draft")["markdown"] == "Incomplete preview"
    assert retained.pop("confirmations")[0]["subject_revision"] == latest["revision"]
    assert retained == {k: v for k, v in latest.items() if k != "confirmations"}
    assert "Incomplete preview" not in c.get(url).text
    with engine.begin() as conn:
        conn.execute(
            projects.update()
            .where(projects.c.id == UUID(root.split("/")[-1]))
            .values(authority_epoch=projects.c.authority_epoch + 1)
        )
    unchanged_content(latest)
    generate["confirmation_token"] = preview(latest)["confirmation_token"]
    assert post(c, h, chapter_url + "/generate", generate, "retry-after-preview").status_code == 202
    job = store.claim()
    commit_markdown("Replacement draft")
    new = c.get(chapter_url).json()["data"]
    assert (
        new["content"]["content_state"] == "agent_draft"
        and new["content"]["content"] == "Replacement draft"
    )
    assert new["revision"] != latest["revision"] and "unverified_draft" not in new

    def confirm_body(target, proof):
        return dict(
            expected_revision=target["revision"],
            acknowledged_risk_ids=[],
            confirmation_token=proof["confirmation_token"],
        )

    def confirm_chapter(target, proof, key):
        return post(c, h, chapter_url + "/confirm", confirm_body(target, proof), key)

    draft_confirm = confirm_chapter(new, new["confirmations"][0], "accept-agent-draft")
    assert draft_confirm.status_code == 200
    confirmed = draft_confirm.json()["data"]
    assert confirmed["confirmed_revision"] == new["revision"] == confirmed["revision"]
    assert confirmed["content"]["content_state"] == "manual_confirm"
    assert (
        confirmed["trace"] == new["trace"] and confirmed["review_history"] == new["review_history"]
    )
    current_issue, other_issue = confirmed["review_history"][-1]["issues"]
    old_issue = confirmed["review_history"][0]["issues"][0]

    def resolve(issue, action, key, *, base=confirmed, **extra):
        return post(
            c,
            h,
            chapter_url + f"/issues/{issue['id']}/resolve",
            dict(
                expected_revision=base["revision"],
                issue_revision=issue["revision"],
                action=action,
                **extra,
            ),
            key,
        )

    assert resolve(old_issue, "ignore", "stale-body-ignore").status_code == 412
    assert (
        resolve(old_issue, "apply", "stale-body-apply", replacement_markdown="Old").status_code
        == 412
    )
    assert resolve(current_issue, "apply", "missing-replacement").status_code == 422
    assert (
        resolve(
            current_issue, "ignore", "unexpected-replacement", replacement_markdown="Text"
        ).status_code
        == 422
    )
    assert resolve(current_issue, "ignore", "stale-chapter-revision", base=draft).status_code == 412
    assert (
        resolve(dict(current_issue, id=str(uuid4())), "ignore", "unknown-issue-id").status_code
        == 404
    )
    assert c.get(chapter_url).json()["data"] == confirmed

    ignored_response = resolve(other_issue, "ignore", "ignore-current-issue")
    assert ignored_response.status_code == 200, ignored_response.text
    ignored_chapter = ignored_response.json()["data"]
    ignored = ignored_chapter["review_history"][-1]["issues"][1]
    assert ignored["resolution"] == "ignored" and ignored["actor_id"] and ignored["resolved_at"]
    assert ignored["revision"] != other_issue["revision"]
    assert {k: v for k, v in ignored_chapter.items() if k != "review_history"} == {
        k: v for k, v in confirmed.items() if k != "review_history"
    }
    assert resolve(other_issue, "ignore", "stale-ignored-issue").status_code == 412
    assert resolve(ignored, "ignore", "already-ignored-issue").status_code == 409
    assert resolve(other_issue, "ignore", "ignore-current-issue").json()["data"] == ignored_chapter

    replacement_text = "已核对的替换正文 [999]"
    applied_response = resolve(
        current_issue, "apply", "apply-current-issue", replacement_markdown=replacement_text
    )
    assert applied_response.status_code == 200, applied_response.text
    applied_chapter = applied_response.json()["data"]
    assert applied_chapter["revision"] != confirmed["revision"]
    assert applied_chapter["confirmed_revision"] is None
    assert applied_chapter["content"]["content"] == replacement_text
    assert applied_chapter["content"]["content_state"] == "manual_edit"
    assert applied_chapter["trace"]["source_action"] == "Review.ResolveChapterIssue"
    assert (
        applied_chapter["evidence"] == confirmed["evidence"] and applied_chapter["citation_issues"]
    )
    applied = applied_chapter["review_history"][-1]["issues"][0]
    assert (
        applied["resolution"] == "applied" and applied["source_revision"] == confirmed["revision"]
    )
    assert applied["revision"] != current_issue["revision"] and applied["resolved_at"]
    assert applied["actor_id"] == applied_chapter["trace"]["actor_id"]
    assert applied_chapter["review_history"][-1]["issues"][1] == ignored
    assert (
        resolve(
            current_issue, "apply", "apply-current-issue", replacement_markdown=replacement_text
        ).json()["data"]
        == applied_chapter
    )
    historic = c.get(chapter_url, params={"content_revision": confirmed["revision"]})
    assert historic.status_code == 200
    snapshot = historic.json()["data"]
    assert snapshot["content"] == confirmed["content"]
    assert snapshot["knowledge_version_id"] == confirmed["knowledge_version_id"]
    assert snapshot["evidence"] == confirmed["evidence"]
    assert snapshot["confirmations"] == []
    assert all(r["content_revision"] == confirmed["revision"] for r in snapshot["review_history"])
    assert snapshot["review_history"][-1]["issues"] == [applied, ignored]
    query = {"content_revision": confirmed["revision"]}
    for other_url in (
        url + "/chapters/" + str(uuid4()),
        chapter_url.replace(run["id"], str(uuid4())),
        chapter_url.replace(root, "/api/v1/projects/" + str(uuid4())),
    ):
        assert c.get(other_url, params=query).status_code == 404
    assert c.get(chapter_url, params={"content_revision": str(uuid4())}).status_code == 404
    assert c.get(chapter_url, params={"content_revision": latest["revision"]}).status_code == 404
    assert c.get(chapter_url, params={"content_revision": "unknown/Legacy+1"}).status_code == 404
    assert c.get(chapter_url, params={"content_revision": ""}).status_code == 422
    assert (
        c.get(chapter_url, params=query, headers={"X-Expected-Actor": str(uuid4())}).status_code
        == 401
    )
    assert c.get(chapter_url).json()["data"]["revision"] == applied_chapter["revision"]
    unchanged_content(applied_chapter)

    updated = edit(applied_chapter, "易混术语改为白光耀发 [999]").json()["data"]
    assert updated["confirmed_revision"] is None and updated["revision"] != new["revision"]
    stale = confirm_chapter(updated, new["confirmations"][0], "stale-chapter-token")
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "STATE_CONFIRMATION_STALE"
    assert (
        confirm_chapter(new, new["confirmations"][0], "stale-chapter-revision").status_code == 412
    )
    assert (
        c.post(chapter_url + "/action-preview", headers=h, json={"action": "confirm"}).status_code
        == 428
    )
    newer_version = seed_version(engine, root.split("/")[-1])
    assert c.get(url + "/brief").json()["data"] == dict(brief, expanded_brief=expanded)
    assert c.get(chapter_url, params=query).json()["data"] == snapshot
    from rpb.adapters.knowledge_tables import heads

    with engine.begin() as conn:
        saved_head = dict(conn.execute(sa.select(heads)).mappings().one())
        conn.execute(heads.delete())
    assert c.get(chapter_url, params=query).json()["data"] == snapshot
    with engine.begin() as conn:
        conn.execute(heads.insert().values(**saved_head))
    regenerate_proof = preview(updated)
    proof = c.post(
        chapter_url + "/action-preview",
        headers=h,
        json={"action": "confirm", "expected_revision": updated["revision"]},
    ).json()["data"]
    assert proof["affected_items"] == [] and proof["knowledge_version_id"] == version
    assert proof["target"] == {"type": "review_chapter", "id": updated["id"]}
    unchanged_content(updated)
    assert confirm_chapter(updated, regenerate_proof, "wrong-action-proof").status_code == 409
    approval = confirm_chapter(updated, proof, "confirm-human-chapter")
    assert approval.status_code == 200
    accepted = approval.json()["data"]
    assert accepted == dict(updated, confirmed_revision=updated["revision"], confirmations=[])
    assert accepted["content"]["content_state"] == "manual_edit" and accepted["citation_issues"]
    assert accepted["review_history"][-1]["content_revision"] == new["revision"]
    assert confirm_chapter(updated, proof, "confirm-human-chapter").json()["data"] == accepted
    assert confirm_chapter(updated, proof, "confirm-human-again").status_code == 409
    assert c.get(chapter_url).json()["data"] == accepted
    stale_generate = post(
        c,
        h,
        chapter_url + "/generate",
        dict(model_selection=model, **confirm_body(accepted, regenerate_proof)),
        "before-chapter-confirmation",
    )
    assert stale_generate.status_code == 409
    assert stale_generate.json()["error"]["code"] == "STATE_CONFIRMATION_STALE"
    overwrite = preview(accepted)
    effects = overwrite["affected_items"]
    assert [e["kind"] for e in effects] == ["content_change", "confirmation_invalidation"]
    assert effects[1]["confirmation_revision"] == accepted["revision"]
    with engine.connect() as conn:
        state = conn.scalar(sa.select(runs.c.data))
        decisions = state["chapter_confirmations"]
        assert [d["revision"] for d in decisions] == [new["revision"], updated["revision"]]
        assert decisions[-1]["actor_id"] == accepted["trace"]["actor_id"]
        assert decisions[-1]["at"] >= accepted["trace"]["at"]
        assert [t["execution_status"] for t in c.get(url).json()["data"]["tasks"]] == [
            "succeeded",
            "succeeded",
            "failed",  # authority changed before commit
            "failed",  # unverified preview only
            "succeeded",
        ]

    replacement = post(
        c,
        h,
        chapter_url + "/generate",
        dict(model_selection=model, **confirm_body(accepted, overwrite)),
        "cancel-protected-manuscript",
    )
    assert replacement.status_code == 202, replacement.text
    job = store.claim()
    task = c.get(replacement.json()["data"]["status_url"]).json()["data"]
    assert job["id"] == task["task_id"] and task["execution_status"] == "running"
    cancelled = post(
        c,
        h,
        task["cancel_url"],
        {
            "expected_revision": task["revision"],
            "attempt_id": task["attempt_id"],
        },
        "cancel-protected-attempt",
    )
    assert cancelled.status_code == 200, cancelled.text
    with pytest.raises(AccountError, match="STATE_OPERATION_NOT_ALLOWED"):
        commit_markdown("Late replacement after cancellation")
    assert (
        c.get(replacement.json()["data"]["status_url"]).json()["data"]["execution_status"]
        == "cancelled"
    )
    assert c.get(chapter_url).json()["data"] == accepted
    assert confirm_chapter(updated, proof, "confirm-human-chapter").json()["data"] == accepted
    with engine.connect() as conn:
        assert conn.scalar(sa.select(runs.c.data))["chapter_confirmations"] == decisions

    # Simulate a human revision saved before chapter sources existed.
    with engine.begin() as conn:
        state = conn.scalar(sa.select(runs.c.data))
        state["chapters"][accepted["id"]].pop("review_source_id")
        lineage = state["chapter_dependencies"][accepted["id"]]
        missing = str(uuid4())
        state["chapter_dependencies"][accepted["id"]] = {
            "source_ids": [missing],
            "source_revisions": {missing: missing},
        }
        conn.execute(runs.update().values(data=state))
        project = conn.execute(sa.select(projects)).mappings().one()
        materials = load(conn, project)
        materials["sources"].pop(accepted["revision"])
        save(conn, project, materials)
    request = dict(
        expected_revision=accepted["revision"], model_selection=model, acknowledged_risk_ids=[]
    )
    registration = {"expected_revision": accepted["revision"]}
    assert (
        post(c, h, chapter_url + "/source", registration, "missing-lineage-source").status_code
        == 409
    )
    with engine.begin() as conn:
        state = conn.scalar(sa.select(runs.c.data))
        state["chapter_dependencies"][accepted["id"]] = lineage
        conn.execute(runs.update().values(data=state))
    assert post(c, h, chapter_url + "/review", request, "legacy-review-refused").status_code == 409
    assert (
        post(
            c,
            h,
            chapter_url + "/source",
            {"expected_revision": new["revision"]},
            "old-source-registration",
        ).status_code
        == 412
    )
    registered = post(c, h, chapter_url + "/source", registration, "register-chapter-source")
    assert registered.status_code == 200, registered.text
    assert registered.json()["data"] == accepted
    source_url = root + "/material-sources/" + accepted["revision"] + "/classification"
    source = c.get(source_url).json()["data"]
    assert source["source"]["content_revision"] == accepted["revision"]
    assert source["confirmation_status"] == "unconfirmed"
    assert (
        post(c, h, chapter_url + "/review", request, "unclassified-chapter-review").status_code
        == 409
    )
    classify(c, h, source_url)

    def correct(kind):
        old_classification = c.get(source_url).json()["data"]
        corrected = post(
            c,
            h,
            source_url + "/correct",
            {
                "expected_revision": old_classification["revision"],
                "content_revision": accepted["revision"],
                "classification": kind,
                "basis": "Reclassified from review of the source",
                "explicit_confirmation": True,
            },
            str(uuid4()),
        )
        assert corrected.status_code == 200, corrected.text

    task = post(c, h, chapter_url + "/review", request, "first-independent-review")
    assert task.status_code == 202, task.text
    handle = task.json()["data"]
    assert handle["operation_id"] == "Review.ReviewChapter"
    assert handle["target"] == {"type": "review_chapter", "id": accepted["id"]}
    assert handle["knowledge_version_id"] == newer_version != version
    assert (
        post(c, h, chapter_url + "/review", request, "first-independent-review").json()["data"]
        == handle
    )
    concurrent_generation = post(c, h, chapter_url + "/generate", request, "generate-during-review")
    assert (
        concurrent_generation.status_code == 409
        and concurrent_generation.json()["error"]["code"] == "LOCK_CONTENT_BUSY"
    )
    assert edit(accepted, "Locked").json()["error"]["code"] == "LOCK_CONTENT_BUSY"
    job = store.claim()
    assert job["review_subject"] == {k: v for k, v in accepted.items() if k != "confirmations"}
    assert job["input_dependencies"]["source_ids"] == sorted(
        [run["brief_source_id"], accepted["revision"]]
    )
    correct("public")  # A new classification revision with no restriction does not break the task.
    store.finish(
        job,
        {
            "review_issues": [
                {"description": "Check a qualifier", "suggestion": "Qualify the result"}
            ],
            "input_dependencies": job["input_dependencies"],
        },
    )
    reviewed = c.get(chapter_url).json()["data"]
    assert reviewed["review_history"][:-1] == accepted["review_history"]
    assessment = reviewed["review_history"][-1]
    assert assessment["knowledge_version_id"] == newer_version
    assert assessment["content_revision"] == accepted["revision"]
    assert assessment["issues"][0]["description"] == "Check a qualifier"
    assert {k: v for k, v in reviewed.items() if k != "review_history"} == {
        k: v for k, v in accepted.items() if k != "review_history"
    }

    task = post(c, h, chapter_url + "/review", request, "reclassify-after-admission")
    assert task.status_code == 202, task.text
    job = store.claim()
    assert job["id"] == task.json()["data"]["task_id"]
    correct("private")
    with pytest.raises(AccountError, match="STATE_OPERATION_NOT_ALLOWED"):
        with store.permit(job):
            pytest.fail("Restricted chapter reached the model dispatch boundary")
    correct("public")
    proposal = {"review_issues": [], "input_dependencies": job["input_dependencies"]}
    with pytest.raises(AccountError, match="STATE_OPERATION_NOT_ALLOWED"):
        store.finish(job, proposal)
    store.fail(job, "STATE_OPERATION_NOT_ALLOWED")
    assert c.get(task.json()["data"]["status_url"]).json()["data"]["execution_status"] == "failed"
    assert c.get(chapter_url).json()["data"] == reviewed

    task = post(c, h, chapter_url + "/review", request, "cancel-independent-review").json()["data"]
    job = store.claim()
    active = c.get(task["status_url"]).json()["data"]
    cancelled = post(
        c,
        h,
        active["cancel_url"],
        {
            "expected_revision": active["revision"],
            "attempt_id": active["attempt_id"],
        },
    )
    assert cancelled.status_code == 200
    with pytest.raises(AccountError, match="STATE_OPERATION_NOT_ALLOWED"):
        store.finish(job, {"review_issues": [], "input_dependencies": job["input_dependencies"]})
    assert c.get(chapter_url).json()["data"] == reviewed

    from test_account_storage import migrate

    with pytest.raises(RuntimeError, match="chapter assessment records exist"):
        migrate(engine, db[1], "downgrade", "0028_review_pin_deferral")
    assert c.get(chapter_url).json()["data"] == reviewed

    # Invalid registered association cannot be blessed, including after preview.
    edited = edit(accepted, "another revision").json()["data"]
    with engine.begin() as conn:
        state = conn.scalar(sa.select(runs.c.data))
        state["chapters"][edited["id"]]["evidence"] = [{"id": str(uuid4())}]
        conn.execute(runs.update().values(data=state))
    assert c.get(chapter_url, params=query).json()["data"] == snapshot
    with engine.begin() as conn:
        state = conn.scalar(sa.select(runs.c.data))
        archived = next(ch for ch in state["archive"] if ch["revision"] == confirmed["revision"])
        archived["evidence"] = [{"id": str(uuid4())}]
        conn.execute(runs.update().values(data=state))
    assert c.get(chapter_url, params=query).status_code == 404
    assert c.get(chapter_url).status_code == 404
    denied = confirm_chapter(edited, edited["confirmations"][0], "forbidden-association")
    assert denied.status_code == 404
    assert (
        c.post(
            chapter_url + "/action-preview",
            headers=h,
            json={"action": "confirm", "expected_revision": edited["revision"]},
        ).status_code
        == 404
    )
    with engine.connect() as conn:
        state = conn.scalar(sa.select(runs.c.data))
        assert state["chapters"][edited["id"]]["confirmed_revision"] is None
        assert state["chapter_confirmations"] == decisions

    with engine.begin() as conn:
        conn.execute(
            projects.update()
            .where(projects.c.id == UUID(root.split("/")[-1]))
            .values(status="deleted")
        )
    assert c.get(chapter_url, params=query).status_code == 404
    c.cookies.clear()
    assert c.get(chapter_url, params=query).status_code == 401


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
    with engine.begin() as conn:
        conn.execute(heads.delete().where(heads.c.version_id == version))
    brief_url = root + "/review-runs/" + result.json()["data"]["run"]["id"] + "/brief"
    assert c.get(brief_url).json()["data"]["knowledge_version_id"] == str(version)
    task_id = UUID(result.json()["data"]["task"]["task_id"])
    with pytest.raises(ProgrammingError, match="fixed knowledge dependency cannot be rebound"):
        with engine.begin() as conn:
            conn.execute(
                tasks.update().where(tasks.c.id == task_id).values(knowledge_version_id=uuid4())
            )
    # Independently exercise the deferred Review pin on a new task.
    with engine.connect() as conn:
        transaction = conn.begin()
        copied = dict(conn.execute(sa.select(tasks).where(tasks.c.id == task_id)).mappings().one())
        copied.update(id=uuid4(), attempt_id=uuid4(), knowledge_version_id=uuid4(), status="failed")
        conn.execute(tasks.insert().values(**copied))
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


def test_chapter_omissions_use_saved_markers_asset_identity_and_review_version(subject):
    from rpb.adapters.knowledge_evidence import register
    from rpb.adapters.review_execution import record_chapter_omissions

    _, _, root, _, engine, _ = subject
    project = UUID(root.split("/")[-1])
    version = seed_version(engine, str(project))
    ref = {
        "id": str(uuid4()),
        "project_id": str(project),
        "asset_kind": "paper",
        "asset_id": str(uuid4()),
        "knowledge_version_id": version,
    }
    old = dict(ref, id=str(uuid4()), knowledge_version_id=str(uuid4()))
    ref["origin_evidence_id"] = str(uuid4())
    package = {"evidence_ids": [ref["origin_evidence_id"]]}
    advice = {"review_issues": [{"omitted_evidence": [ref]}], "evidence_context": package}
    with engine.begin() as conn:
        register(conn, project, UUID(version), [{"evidence": ref, "excerpt": "Result."}])
        for format_fields, text, listed in [
            ({}, "Saved [2]", False),
            ({}, "Saved [1] and [2]", False),
            ({}, "Removed. Code: `[1]`. Unknown [3].", True),
            ({}, "Removed all.", True),
            ({"citation_format": "paper_passage"}, "Saved [1 p1]", False),
            ({"citation_format": "paper_passage"}, "Wrong paper [2 p1] or missing [1 p9]", True),
            ({"citation_format": "paper_passage"}, "Unbound [1]. Code: `[1 p1]`.", True),
        ]:
            issue = {}
            chapter = {
                **format_fields,
                "content": {"content": text},
                "evidence": [old, old],
                "review_history": [{"issues": [issue]}],
            }
            record_chapter_omissions(conn, project, chapter, advice, version)
            assert issue.get("omitted_evidence", []) == ([ref] if listed else [])
            assert chapter["evidence"] == [old, old]
        for pid, vid, candidate in [
            (uuid4(), version, ref),
            (project, str(uuid4()), ref),
            (project, version, dict(ref, asset_id=str(uuid4()))),
        ]:
            with pytest.raises(ValueError, match="Unregistered omission evidence"):
                record_chapter_omissions(
                    conn,
                    pid,
                    chapter,
                    {
                        "review_issues": [{"omitted_evidence": [candidate]}],
                        "evidence_context": package,
                    },
                    vid,
                )

        with pytest.raises(ValueError, match="outside review evidence package"):
            record_chapter_omissions(
                conn, project, chapter, dict(advice, evidence_context={}), version
            )
        from rpb.adapters.review import verify_chapter_references

        history = [{"knowledge_version_id": version, "issues": [{"omitted_evidence": [ref]}]}]
        verify_chapter_references(conn, project, {"evidence": [], "review_history": history})
        history[0]["knowledge_version_id"] = str(uuid4())
        with pytest.raises(AccountError, match="PERMISSION_RESOURCE_UNAVAILABLE"):
            verify_chapter_references(conn, project, {"evidence": [], "review_history": history})
