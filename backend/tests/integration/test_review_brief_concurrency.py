"""Two independent saves against a single brief revision must never both commit."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import UUID

import sqlalchemy as sa
from test_research_sessions import seed_version
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters.review_tables import runs


def test_racing_brief_saves_and_failed_write(subject, monkeypatch):  # noqa: F811
    client, headers, root, app, engine, _ = subject
    seed_version(engine, root.split("/")[-1])
    selection = ready(subject, materials=False)
    created = post(
        client, headers, root + "/review-runs", {"topic": "Original", "model_selection": selection}
    )
    assert created.status_code == 202, created.text
    store = app.state.review_store
    store.fail(store.claim(), "PROVIDER_RESPONSE_INVALID")
    run_id = created.json()["data"]["run"]["id"]
    url = f"{root}/review-runs/{run_id}/brief"
    original = client.get(url).json()["data"]

    def prepare(topic):
        response = client.post(
            url + "/action-preview",
            headers=headers,
            json={
                "action": "edit",
                "expected_revision": original["revision"],
                "proposed_changes": {"topic": topic},
            },
        )
        assert response.status_code == 200, response.text
        preview = response.json()["data"]
        return {
            "topic": topic,
            "expected_revision": original["revision"],
            "confirmation_token": preview["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in preview["risks"]],
        }

    first, second = prepare("First change"), prepare("Second change")
    select_state = sa.select(runs.c.data).where(runs.c.id == UUID(run_id))
    with engine.connect() as conn:
        before = conn.scalar(select_state)

    def fail_after_update(conn, clause, *args):
        if getattr(clause, "table", None) is runs and getattr(clause, "is_update", False):
            raise RuntimeError("Injected failure after UPDATE")

    sa.event.listen(engine, "after_execute", fail_after_update)
    try:
        assert client.patch(url, headers=headers, json=first).status_code == 500
    finally:
        sa.event.remove(engine, "after_execute", fail_after_update)
    with engine.connect() as conn:
        assert conn.scalar(select_state) == before
    assert client.get(url).json()["data"] == original

    written, release, contender = Event(), Event(), Event()
    invoke = store.invoke

    def observe(operation, token, csrf, target, data, *args):
        if data.get("body", {}).get("topic") == second["topic"]:
            contender.set()
        return invoke(operation, token, csrf, target, data, *args)

    def hold_first_write(conn, clause, *args):
        if getattr(clause, "table", None) is runs and getattr(clause, "is_update", False):
            written.set()
            assert release.wait(10)

    monkeypatch.setattr(store, "invoke", observe)
    sa.event.listen(engine, "after_execute", hold_first_write)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            winner = pool.submit(client.patch, url, headers=headers, json=first)
            try:
                assert written.wait(10)
                loser = pool.submit(client.patch, url, headers=headers, json=second)
                assert contender.wait(10)
            finally:
                release.set()
            result = winner.result(timeout=10)
            assert result.status_code == 200, result.text
            assert loser.result(timeout=10).status_code == 412
    finally:
        sa.event.remove(engine, "after_execute", hold_first_write)
    saved = client.get(url).json()["data"]
    assert saved == result.json()["data"]
    assert saved["topic"] == "First change" and saved["revision"] != original["revision"]
