"""Saved brief edits bind the actual proposed input and confirmed downstream revisions."""

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import sqlalchemy as sa
from test_project_commands import create
from test_research_sessions import seed_version
from test_review_commands import classify
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters.project import projects
from rpb.adapters.review_tables import runs


def test_brief_edit_impact_bound_to_input_and_confirmations(subject):  # noqa: F811
    client, headers, root, app, engine, _ = subject
    pid = UUID(root.split("/")[-1])
    version = seed_version(engine, pid)
    model = ready(subject, materials=False)
    run = post(
        client, headers, root + "/review-runs", {"topic": "Stars", "model_selection": model}
    ).json()["data"]["run"]
    url = root + "/review-runs/" + run["id"]
    old = client.get(url + "/brief").json()["data"]
    patch = dict(expected_revision=old["revision"], scope="New scope", acknowledged_risk_ids=[])
    request = {
        "action": "edit",
        "expected_revision": old["revision"],
        "proposed_changes": {"scope": patch["scope"]},
    }
    preview_url = url + "/brief/action-preview"

    def preview():
        r = client.post(preview_url, headers=headers, json=request)
        assert r.status_code == 200, r.text
        return r.json()["data"]

    def save(**changes):
        return client.patch(url + "/brief", headers=headers, json=patch | changes)

    def read_state():
        with engine.connect() as conn:
            return conn.scalar(sa.select(runs.c.data).where(runs.c.id == UUID(run["id"])))

    assert save().status_code == 409
    assert client.post(preview_url, headers=headers, json=request).status_code == 409
    store = app.state.review_store
    classify(client, headers, root + "/material-sources/" + old["revision"] + "/classification")
    job = store.claim()
    expanded = {"topic": "Star clusters", "scope": "Near field", "background": "Census"}
    store.finish(
        job,
        {
            "expanded_brief": expanded,
            "title": "Observations",
            "abstract_prompt": "Describe",
            "chapters": [
                {
                    "title": "Stars",
                    "type": "Methods",
                    "required": True,
                    "key_points": ["Mass"],
                    "support_summary": "Available",
                    "risk_codes": [],
                }
            ],
            "input_dependencies": job["input_dependencies"],
        },
    )
    stale = preview()
    outline = client.get(url + "/outline").json()["data"]
    confirm = post(
        client,
        headers,
        url + "/outline/confirm",
        {
            "expected_revision": outline["revision"],
            "acknowledged_risk_ids": [],
            "confirmation_token": outline["confirmations"][0]["confirmation_token"],
        },
        str(uuid4()),
    )
    assert confirm.status_code == 200
    assert save(confirmation_token=stale["confirmation_token"]).status_code == 409
    before = read_state()
    proof = preview()
    assert read_state() == before
    assert [item["kind"] for item in proof["affected_items"]] == [
        "content_change",
        "confirmation_invalidation",
    ]
    assert proof["affected_items"][1]["confirmation_revision"] == outline["revision"]
    assert proof["affected_items"][1]["object"]["read_url"] == url + "/outline"
    token = proof["confirmation_token"]
    assert save().status_code == 409
    assert save(confirmation_token=token, scope="Another edit").status_code == 409
    assert save(confirmation_token=token, acknowledged_risk_ids=["unexpected"]).status_code == 422
    expired = (
        (datetime.now(UTC) - timedelta(minutes=11)).isoformat() + "." + token.rsplit(".", 1)[1]
    )
    assert save(confirmation_token=expired).status_code == 409
    assert save(expected_revision=str(uuid4()), confirmation_token=token).status_code == 412
    assert save(scope=None).status_code == 422
    assert save(expanded_brief=expanded).status_code == 422
    assert save(topic=" ").status_code == 422
    assert read_state() == before
    saved = save(confirmation_token=token)
    assert saved.status_code == 200, saved.text
    new = saved.json()["data"]
    assert new["revision"] != old["revision"] and new["knowledge_version_id"] == version
    assert (new["topic"], new["scope"], new["requirements"]) == ("Stars", "New scope", "")
    assert new["trace"]["source_action"] == "Review.EditBrief"
    assert (
        new["expanded_brief"] == expanded
        and new["expanded_brief_source_revision"] == old["revision"]
    )
    assert client.get(url + "/brief").json()["data"] == new
    state = read_state()
    assert state["brief_history"] == [dict(old, expanded_brief=expanded)]
    assert state["confirmation"] == before["confirmation"]
    assert state["outline"]["revision"] == outline["revision"]
    assert (
        state["outline"]["confirmed_revision"] is None
        and state["outline"]["brief_reconfirmation_required"]
    )
    assert state["chapters"] == before["chapters"]
    assert save(confirmation_token=token).status_code == 412
    request.update(expected_revision=new["revision"], proposed_changes={"topic": "New topic"})
    next_token = preview()["confirmation_token"]
    other = create(client, headers, key="second-brief-project").json()["data"]["id"]
    other_url = url.replace(str(pid), other) + "/brief"
    assert client.patch(other_url, headers=headers, json=patch).status_code == 404
    with engine.begin() as conn:
        conn.execute(projects.update().where(projects.c.id == pid).values(status="archived"))
    assert client.patch(
        url + "/brief",
        headers=headers,
        json={
            "expected_revision": new["revision"],
            "topic": "New topic",
            "confirmation_token": next_token,
            "acknowledged_risk_ids": [],
        },
    ).status_code in (403, 409)
    assert client.get(url + "/brief").json()["data"] == new
    with engine.begin() as conn:
        conn.execute(
            projects.update()
            .where(projects.c.id == pid)
            .values(status="active", authority_epoch=projects.c.authority_epoch + 1)
        )
    assert (
        client.patch(
            url + "/brief",
            headers=headers,
            json={
                "expected_revision": new["revision"],
                "topic": "New topic",
                "confirmation_token": next_token,
                "acknowledged_risk_ids": [],
            },
        ).status_code
        == 409
    )
    # The confirmed older outline still has its original dependency. Chapter writing also
    # sends the revised brief to the model, so the new source needs its own classification.
    outline = client.get(url + "/outline").json()["data"]
    assert (
        post(
            client,
            headers,
            url + "/outline/confirm",
            {
                "expected_revision": outline["revision"],
                "acknowledged_risk_ids": [],
                "confirmation_token": outline["confirmations"][0]["confirmation_token"],
            },
            str(uuid4()),
        ).status_code
        == 200
    )
    chapter_url = url + "/chapters/" + outline["chapters"][0]["id"]
    chapter = client.get(chapter_url).json()["data"]
    generation = {
        "model_selection": model,
        "expected_revision": chapter["revision"],
        "acknowledged_risk_ids": [],
    }
    assert (
        post(client, headers, chapter_url + "/generate", generation, str(uuid4())).status_code
        == 409
    )
    classify(client, headers, root + "/material-sources/" + new["revision"] + "/classification")
    assert (
        post(client, headers, chapter_url + "/generate", generation, str(uuid4())).status_code
        == 202
    )
    claimed = store.claim()
    assert claimed["scope"] == "New scope"
    for source in [old["revision"], new["revision"]]:
        assert claimed["input_dependencies"]["source_revisions"][source] == source
