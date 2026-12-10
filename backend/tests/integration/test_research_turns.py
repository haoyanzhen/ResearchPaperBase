# ruff: noqa: F811
"""R1: real commits in a disposable PostgreSQL; providers are controlled fakes."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_admin_accounts import admin, update  # noqa: F401
from test_project_maintenance import archive, confirmed, delete, preview
from test_research_sessions import seed_version
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters.knowledge_tables import heads
from rpb.adapters.project import projects
from rpb.adapters.research_tables import sessions
from rpb.adapters.research_turn_tables import receipts, turns
from rpb.adapters.research_turns import history_ids


def setup_turns(subject):
    c, h, root, app, engine, _ = subject
    v1 = seed_version(engine, root.split("/")[-1])
    selection = ready(subject, materials=False)
    response = post(c, h, root + "/research-sessions", {}, "create-research-session")
    return response.headers["location"], selection, v1


def send(subject, url, selection, text="question", key="send-research-message"):
    c, h, *_ = subject
    return post(
        c,
        h,
        url + "/messages",
        {
            "expected_revision": c.get(url).json()["data"]["revision"],
            "text": text,
            "model_selection": selection,
        },
        key,
    )


def test_research_turn_accept_replay_cancel_then_next_version(subject):
    c, h, root, app, engine, _ = subject
    url, selection, v1 = setup_turns(subject)
    revision = c.get(url).json()["data"]["revision"]
    first = send(subject, url, selection)
    assert first.status_code == 202, first.text
    value = first.json()["data"]
    assert value["turn"]["knowledge_version_id"] == v1
    assert c.get(first.headers["location"]).json()["data"]["knowledge_version_id"] == v1
    replay = post(
        c,
        h,
        url + "/messages",
        {"expected_revision": revision, "text": "question", "model_selection": selection},
        "send-research-message",
    )
    assert replay.json()["data"] == value
    assert send(subject, url, selection, key="other-research-message").status_code == 409
    attempt = value["turn"]["attempts"][0]
    cancel = post(
        c,
        h,
        value["task"]["cancel_url"],
        {"expected_revision": attempt["revision"]},
        "cancel-research-message",
    )
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["data"]["task"]["execution_status"] == "cancelled"
    v2 = seed_version(engine, root.split("/")[-1])
    second = send(subject, url, selection, "follow up", "next-research-message")
    assert second.status_code == 202, second.text
    assert second.json()["data"]["turn"]["knowledge_version_id"] == v2
    listed = c.get(url + "/turns").json()["data"]["items"]
    assert [item["knowledge_version_id"] for item in listed] == [v1, v2]
    assert listed[0]["attempts"][0]["accepted_text"] is None
    view = c.get(url).json()["data"]
    assert view["last_execution_knowledge_version_id"] == v2
    assert view["current_attempt_id"] == second.json()["data"]["attempt_id"]
    with engine.connect() as conn:
        rows = conn.execute(sa.select(turns).order_by(turns.c.turn_order)).mappings().all()
        assert rows[1]["payload"]["history_message_ids"] == [str(rows[0]["user_message_id"])]
        assert history_ids(conn, UUID(view["id"])) == [str(row["user_message_id"]) for row in rows]


def test_research_turn_receipt_failure_rolls_back_all_writes(subject):
    c, _, _, _, engine, _ = subject
    url, selection, _ = setup_turns(subject)
    before = c.get(url).json()["data"]

    def reject_receipt(conn, clause, *args):
        if getattr(clause, "table", None) is receipts and getattr(clause, "is_insert", False):
            raise RuntimeError("controlled receipt commit failure")

    sa.event.listen(engine, "before_execute", reject_receipt)
    try:
        response = send(subject, url, selection)
        assert response.status_code == 500, response.text
    finally:
        sa.event.remove(engine, "before_execute", reject_receipt)
    assert c.get(url).json()["data"] == before
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(turns)) == 0
        assert conn.scalar(sa.select(sa.func.count()).select_from(receipts)) == 0


@pytest.mark.parametrize(
    "reason",
    ["missing_revision", "stale_revision", "blank", "invalid_model", "archived", "no_version"],
)
def test_research_turn_rejected_admission_leaves_no_input(subject, reason):
    c, h, root, _, engine, _ = subject
    url, selection, _ = setup_turns(subject)
    body = {
        "expected_revision": c.get(url).json()["data"]["revision"],
        "text": "question",
        "model_selection": selection,
    }
    if reason == "missing_revision":
        body.pop("expected_revision")
    elif reason == "stale_revision":
        body["expected_revision"] = str(uuid4())
    elif reason == "blank":
        body["text"] = "  "
    elif reason == "invalid_model":
        body["model_selection"] = selection | {"model_id": "not-tested"}
    elif reason == "archived":
        with engine.begin() as conn:
            conn.execute(sessions.update().values(status="archived"))
    elif reason == "no_version":
        with engine.begin() as conn:
            conn.execute(heads.delete())
    response = post(c, h, url + "/messages", body, "reject-research-message")
    assert (
        response.status_code
        == {
            "missing_revision": 428,
            "stale_revision": 412,
            "blank": 422,
            "invalid_model": 409,
            "archived": 409,
            "no_version": 404,
        }[reason]
    ), response.text
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(turns)) == 0
        assert conn.scalar(sa.select(sa.func.count()).select_from(receipts)) == 0


def test_research_turn_concurrent_duplicate_and_live_receipt_retention(subject):
    c, h, _, _, engine, _ = subject
    url, selection, _ = setup_turns(subject)
    body = {
        "expected_revision": c.get(url).json()["data"]["revision"],
        "text": "question",
        "model_selection": selection,
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda _: post(c, h, url + "/messages", body, "same-research-message"), range(2)
            )
        )
    assert [r.status_code for r in results] == [202, 202]
    assert results[0].json()["data"] == results[1].json()["data"]
    with engine.begin() as conn:
        conn.execute(receipts.update().values(expires_at=datetime.now(UTC) - timedelta(days=10)))
    replay = post(c, h, url + "/messages", body, "same-research-message")
    assert replay.json()["data"] == results[0].json()["data"]
    assert (
        post(
            c, h, url + "/messages", body | {"text": "changed"}, "same-research-message"
        ).status_code
        == 409
    )
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(turns)) == 1


def test_research_turn_cancel_replay_current_revision_and_other_terminal_states(subject):
    c, h, _, _, engine, _ = subject
    url, selection, _ = setup_turns(subject)
    value = send(subject, url, selection).json()["data"]
    cancel_url = value["task"]["cancel_url"]
    old_revision = value["turn"]["attempts"][0]["revision"]
    first = post(c, h, cancel_url, {"expected_revision": old_revision}, "first-cancel-command")
    assert first.status_code == 200
    revision = first.json()["data"]["task"]["revision"]
    assert (
        post(c, h, cancel_url, {"expected_revision": old_revision}, "first-cancel-command").json()[
            "data"
        ]
        == first.json()["data"]
    )
    assert (
        post(
            c, h, cancel_url, {"expected_revision": old_revision}, "stale-cancel-command"
        ).status_code
        == 412
    )
    again = post(c, h, cancel_url, {"expected_revision": revision}, "again-cancel-command")
    assert again.status_code == 200, again.text
    assert again.json()["data"] == first.json()["data"]
    for state in ("succeeded", "failed"):
        with engine.begin() as conn:
            conn.execute(turns.update().values(status=state))
        response = post(
            c, h, cancel_url, {"expected_revision": revision}, "terminal-cancel-" + state
        )
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "STATE_NOT_CANCELLABLE"


@pytest.mark.parametrize("action", ["archive", "delete"])
def test_research_turn_governance_revokes_and_preserves_history(subject, action):
    c, h, root, _, engine, _ = subject
    url, selection, _ = setup_turns(subject)
    value = send(subject, url, selection).json()["data"]
    p = c.get(root).json()["data"]
    pre = preview(c, h, root, p, action).json()["data"]
    affected = [
        item
        for item in pre["affected_items"]
        if item["object"]["type"] == "research_response_attempt"
    ]
    assert [item["object"]["id"] for item in affected] == [value["attempt_id"]]
    result = (archive if action == "archive" else delete)(c, h, root, confirmed(pre))
    assert result.status_code == (200 if action == "archive" else 204), result.text
    with engine.connect() as conn:
        row = conn.execute(sa.select(turns)).mappings().one()
        assert row["status"] == "cancelled" and row["text"] == "question"
        assert row["payload"]["finished_at"]
    task = c.get(value["task"]["status_url"])
    if action == "delete":
        assert task.status_code == 404
    else:
        assert task.json()["data"]["execution_status"] == "cancelled"
        assert task.json()["data"]["warnings"]


def test_research_turn_actual_commit_failure_preserves_session_revision(subject):
    c, _, _, _, engine, _ = subject
    url, selection, _ = setup_turns(subject)
    before = c.get(url).json()["data"]

    def fail_commit(conn):
        raise RuntimeError("controlled commit failure")

    sa.event.listen(engine, "commit", fail_commit)
    try:
        # Avoid the helper's preceding GET; inject at the admission transaction commit.
        response = post(
            c,
            subject[1],
            url + "/messages",
            {
                "expected_revision": before["revision"],
                "text": "question",
                "model_selection": selection,
            },
            "commit-failure-command",
        )
        assert response.status_code == 500, response.text
    finally:
        sa.event.remove(engine, "commit", fail_commit)
    assert c.get(url).json()["data"] == before
    with engine.connect() as conn:
        assert conn.scalar(sa.select(sa.func.count()).select_from(turns)) == 0
        assert conn.scalar(sa.select(sa.func.count()).select_from(receipts)) == 0


@pytest.mark.parametrize("publication_first", [True, False])
def test_research_turn_publication_admission_deterministic_order(subject, publication_first):
    from test_project_maintenance import wait_for_blocker

    c, h, root, _, engine, _ = subject
    url, selection, v1 = setup_turns(subject)
    project_id = UUID(root.split("/")[-1])
    body = {
        "expected_revision": c.get(url).json()["data"]["revision"],
        "text": "question",
        "model_selection": selection,
    }
    with ThreadPoolExecutor(max_workers=2) as pool:
        if publication_first:
            v2 = seed_version(engine, project_id)
            with engine.begin() as conn:
                conn.execute(
                    heads.update()
                    .where(heads.c.project_id == project_id)
                    .values(version_id=UUID(v1))
                )
            with engine.begin() as conn:
                conn.execute(
                    sa.select(projects.c.id).where(projects.c.id == project_id).with_for_update()
                )
                conn.execute(
                    heads.update()
                    .where(heads.c.project_id == project_id)
                    .values(version_id=UUID(v2))
                )
                pid = conn.scalar(sa.text("SELECT pg_backend_pid()"))
                admission = pool.submit(
                    post, c, h, url + "/messages", body, "race-research-message"
                )
                wait_for_blocker(engine, pid)
            result = admission.result(timeout=10)
            expected = v2
        else:
            accepted, release = Event(), Event()
            pids = []

            def hold(conn, clause, *args):
                if getattr(clause, "table", None) is turns and getattr(clause, "is_insert", False):
                    pids.append(conn.scalar(sa.text("SELECT pg_backend_pid()")))
                    accepted.set()
                    assert release.wait(10)

            sa.event.listen(engine, "before_execute", hold)
            try:
                admission = pool.submit(
                    post, c, h, url + "/messages", body, "race-research-message"
                )
                assert accepted.wait(10)
                publication = pool.submit(seed_version, engine, project_id)
                wait_for_blocker(engine, pids[0])
                release.set()
                result = admission.result(timeout=10)
                v2 = publication.result(timeout=10)
                expected = v1
            finally:
                release.set()
                sa.event.remove(engine, "before_execute", hold)
    assert result.status_code == 202, result.text
    assert result.json()["data"]["turn"]["knowledge_version_id"] == expected
    with engine.connect() as conn:
        assert str(conn.scalar(sa.select(heads.c.version_id))) == v2
        assert str(conn.scalar(sa.select(turns.c.knowledge_version_id))) == expected


def test_research_turn_nonempty_downgrade_and_fk_retain_version(subject, db):
    from alembic import command
    from sqlalchemy.exc import DBAPIError, IntegrityError

    from rpb.adapters.knowledge_tables import versions

    c, _, _, _, engine, _ = subject
    url, selection, v1 = setup_turns(subject)
    assert send(subject, url, selection).status_code == 202
    with engine.connect() as conn:
        migration_head = conn.scalar(sa.text("SELECT version_num FROM alembic_version"))
    with pytest.raises(RuntimeError, match="contains data"):
        with engine.begin() as conn:
            db[1].attributes["connection"] = conn
            command.downgrade(db[1], "0020_research_sessions")
    with pytest.raises(DBAPIError, match="immutable"):
        with engine.begin() as conn:
            conn.execute(heads.delete())
            conn.execute(versions.delete().where(versions.c.id == UUID(v1)))
    with pytest.raises(DBAPIError, match="fixed knowledge dependency cannot be rebound"):
        with engine.begin() as conn:
            conn.execute(turns.update().values(knowledge_version_id=uuid4()))
    with pytest.raises(IntegrityError, match="research_turns_project_id_knowledge_version_id_fkey"):
        with engine.begin() as conn:
            copied = dict(conn.execute(sa.select(turns)).mappings().one())
            copied.update(
                id=uuid4(),
                attempt_id=uuid4(),
                task_id=uuid4(),
                user_message_id=uuid4(),
                turn_order=2,
                knowledge_version_id=uuid4(),
                status="failed",
            )
            conn.execute(turns.insert().values(**copied))
    assert c.get(url + "/turns").json()["data"]["items"][0]["knowledge_version_id"] == v1
    with engine.connect() as conn:
        assert conn.scalar(sa.text("SELECT version_num FROM alembic_version")) == migration_head


def test_research_turn_account_disable_enable_never_revives_attempt(admin, db):
    from test_account_auth import csrf, login
    from test_project_commands import create

    a, ah, b, bh, _, user = admin
    project = create(b, bh).json()["data"]
    subject = (b, bh, "/api/v1/projects/" + project["id"], b.app, db[0], b.app.state.test_key)
    url, selection, _ = setup_turns(subject)
    value = send(subject, url, selection).json()["data"]
    assert a.get(value["task"]["status_url"]).status_code == 404
    disabled = update(a, ah, user, "disable")
    assert disabled.status_code == 200, disabled.text
    with db[0].connect() as conn:
        assert conn.scalar(sa.select(turns.c.status)) == "cancelled"
    assert b.get(value["task"]["status_url"]).status_code == 401
    enabled = update(a, ah, disabled.json()["data"], "enable")
    assert enabled.status_code == 200, enabled.text
    assert login(b, csrf(b), "Bob").status_code == 200
    assert b.get(value["task"]["status_url"]).json()["data"]["execution_status"] == "cancelled"
    assert b.get(url).json()["data"]["current_attempt_id"] is None


def test_research_turn_cross_session_and_cursor_are_scoped(subject):
    c, h, root, _, _, _ = subject
    url, selection, _ = setup_turns(subject)
    value = send(subject, url, selection).json()["data"]
    other = post(c, h, root + "/research-sessions", {}, "another-research-session").headers[
        "location"
    ]
    assert c.get(other + "/attempts/" + value["attempt_id"]).status_code == 404
    assert (
        post(
            c,
            h,
            other + "/attempts/" + value["attempt_id"] + "/cancel",
            {"expected_revision": value["task"]["revision"]},
            "wrong-session-cancel",
        ).status_code
        == 404
    )
    assert (
        post(
            c,
            h,
            value["task"]["cancel_url"],
            {"expected_revision": value["task"]["revision"]},
            "pagination-cancel-command",
        ).status_code
        == 200
    )
    assert send(subject, url, selection, "next", "pagination-next-command").status_code == 202
    first = c.get(url + "/turns?page_size=1").json()
    cursor = first["meta"]["next_cursor"]
    assert cursor
    second = c.get(url + "/turns", params={"page_size": 1, "cursor": cursor}).json()
    assert second["data"]["items"][0]["user_message"]["text"] == "next"
    assert c.get(other + "/turns", params={"cursor": cursor}).status_code == 400


def test_research_turn_new_attempt_invalidates_project_confirmation(subject):
    c, h, root, _, _, _ = subject
    url, selection, _ = setup_turns(subject)
    before = preview(c, h, root, c.get(root).json()["data"]).json()["data"]
    value = send(subject, url, selection).json()["data"]
    stale = archive(c, h, root, confirmed(before))
    assert stale.status_code == 409, stale.text
    assert stale.json()["error"]["code"] == "STATE_CONFIRMATION_STALE"
    assert c.get(value["task"]["status_url"]).json()["data"]["execution_status"] == "queued"


@pytest.mark.parametrize("action", ["disable", "delete"])
def test_research_turn_new_input_invalidates_admin_confirmation(admin, db, action):
    from test_admin_accounts import BASE, prepare, remove
    from test_project_commands import create

    a, ah, b, bh, _, user = admin
    project = create(b, bh).json()["data"]
    subject = (b, bh, "/api/v1/projects/" + project["id"], b.app, db[0], b.app.state.test_key)
    url, selection, _ = setup_turns(subject)
    body = prepare(a, ah, user, action)
    value = send(subject, url, selection).json()["data"]
    result = (
        remove(a, ah, user, body)
        if action == "delete"
        else a.patch(BASE + "/" + user["id"], headers=ah, json={"action": action, **body})
    )
    assert result.status_code == 409, result.text
    assert b.get("/api/v1/me").status_code == 200
    assert b.get(value["task"]["status_url"]).json()["data"]["execution_status"] == "queued"


def test_research_turn_b_database_history_and_governance_preserve_terminal(subject):
    c, h, root, _, engine, _ = subject
    url, selection, _ = setup_turns(subject)
    original = []
    expected = []
    for index, status in enumerate(["succeeded", "failed", "cancelled"]):
        value = send(
            subject, url, selection, text=f"question-{index}", key=f"history-test-turn-{index}"
        ).json()["data"]
        with engine.begin() as conn:
            row = (
                conn.execute(
                    sa.select(turns).where(turns.c.attempt_id == UUID(value["attempt_id"]))
                )
                .mappings()
                .one()
            )
            payload = {
                **row["payload"],
                "accepted_text": "accepted" if status == "succeeded" else None,
                "partial_text": "UNACCEPTED DIAGNOSTIC",
            }
            conn.execute(
                turns.update().where(turns.c.id == row["id"]).values(status=status, payload=payload)
            )
            original.append(
                dict(conn.execute(sa.select(turns).where(turns.c.id == row["id"])).mappings().one())
            )
            expected.append(str(row["user_message_id"]))
            if status == "succeeded":
                expected.append(str(row["attempt_id"]))
    selected = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        selected.append(statement)

    sa.event.listen(engine, "before_cursor_execute", capture)
    try:
        with engine.connect() as conn:
            assert history_ids(conn, UUID(url.split("/")[-1])) == expected
    finally:
        sa.event.remove(engine, "before_cursor_execute", capture)
    assert len(selected) == 1
    projection = selected[0].split("FROM")[0]
    assert "research_turns.text" not in projection
    assert "research_turns.payload," not in projection
    assert "IS NOT NULL" in projection
    current = send(subject, url, selection, text="current", key="history-current-turn").json()[
        "data"
    ]
    with engine.connect() as conn:
        row = (
            conn.execute(sa.select(turns).where(turns.c.attempt_id == UUID(current["attempt_id"])))
            .mappings()
            .one()
        )
        assert row["payload"]["history_message_ids"] == expected
    p = c.get(root).json()["data"]
    pre = preview(c, h, root, p, "archive").json()["data"]
    assert archive(c, h, root, confirmed(pre)).status_code == 200
    with engine.connect() as conn:
        for before in original:
            after = dict(
                conn.execute(sa.select(turns).where(turns.c.id == before["id"])).mappings().one()
            )
            assert after == before


@pytest.mark.parametrize("accepted_reply", [False, True])
def test_research_history_policy_before_text_and_complete_dependencies(subject, accepted_reply):
    from copy import deepcopy

    from test_paper_screening import classify

    from rpb.adapters.research_inputs import question_dependency, read_history
    from rpb.adapters.search_terms import load
    from rpb.modules.account_config.application.ports import AccountError

    c, h, root, _, engine, _ = subject
    url, selection, _ = setup_turns(subject)
    first = send(subject, url, selection).json()["data"]
    with engine.begin() as conn:
        old = conn.execute(sa.select(turns)).mappings().one()
        payload = {
            **old["payload"],
            "accepted_text": "accepted reply" if accepted_reply else None,
            "input_dependencies": question_dependency(old),
            "partial_text": "NEVER CONTEXT",
        }
        conn.execute(
            turns.update()
            .where(turns.c.id == old["id"])
            .values(status="succeeded" if accepted_reply else "failed", payload=payload)
        )
    current = send(subject, url, selection, text="next question", key="history-policy-next").json()[
        "data"
    ]
    sid = first["turn"]["user_message"]["id"]
    classification = c.get(root + "/material-sources/" + sid + "/classification").json()["data"]
    assert classification["confirmation_status"] == "unconfirmed"
    assert classification["provenance"]["submission_scope_id"] is None
    statements = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    with engine.begin() as conn:
        project = (
            conn.execute(sa.select(projects).where(projects.c.id == UUID(root.split("/")[-1])))
            .mappings()
            .one()
        )
        row = (
            conn.execute(sa.select(turns).where(turns.c.attempt_id == UUID(current["attempt_id"])))
            .mappings()
            .one()
        )
        state = load(conn, project)
        sa.event.listen(conn, "before_cursor_execute", capture)
        with pytest.raises(AccountError):
            read_history(conn, project, row, state)
        assert all("research_turns.text" not in query.split("FROM")[0] for query in statements)
    classify(c, h, root, sid)
    with engine.begin() as conn:
        state = load(conn, project)
        messages, dependencies = read_history(conn, project, row, state)
        assert [m.text for m in messages] == (
            ["question", "accepted reply"] if accepted_reply else ["question"]
        )
        assert dependencies == {sid: sid}
        # The current command does not need historical classification of its own
        # explicitly supplied input, and it is not duplicated into history.
        assert current["turn"]["user_message"]["id"] not in dependencies
        if accepted_reply:
            corrupt = deepcopy(payload)
            corrupt["input_dependencies"] = {}
            conn.execute(turns.update().where(turns.c.id == old["id"]).values(payload=corrupt))
            with pytest.raises(ValueError, match="dependencies"):
                read_history(conn, project, row, state)
