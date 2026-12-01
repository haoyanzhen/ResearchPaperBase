"""An edited brief must be reconfirmed even when only an optional chapter remains."""

from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from test_review_commands import classify
from test_review_final_editor_browser import seed_final
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters.project import projects
from rpb.adapters.review_tables import runs


@pytest.mark.parametrize("repeat_edit", [False, True])
def test_reconfirm_same_content_after_brief_change(subject, repeat_edit):  # noqa: F811
    c, headers, root, _, engine, _ = subject
    pid = UUID(root.split("/")[-1])
    model = ready(subject, materials=False)
    run_id, final = seed_final(engine, pid)
    url = f"{root}/review-runs/{run_id}"
    with engine.begin() as conn:
        data = conn.scalar(sa.select(runs.c.data).where(runs.c.id == run_id))
        (chapter_id,) = data["chapters"]
        chapter = data["chapters"][chapter_id]
        outline = data["outline"]
        chapter["required"] = outline["chapters"][0]["required"] = False
        chapter["confirmed_revision"] = outline["confirmed_revision"] = None
        brief = data["brief_source_id"]
        data.update(
            secret="fixture",
            brief_version=final["knowledge_version_id"],
            brief_author=str(
                conn.scalar(sa.select(projects.c.owner_id).where(projects.c.id == pid))
            ),
            outline_dependencies={"source_ids": [brief], "source_revisions": {brief: brief}},
        )
        data["chapter_dependencies"] = {chapter_id: data["outline_dependencies"]}
        conn.execute(runs.update().where(runs.c.id == run_id).values(data=data))
    classify(c, headers, root + "/material-sources/" + brief + "/classification")

    def get(path):
        response = c.get(url + path)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def command(path, body):
        return post(c, headers, url + path, body, str(uuid4()))

    def confirm_body(path):
        draft = get(path)
        proof = draft["confirmations"][0]
        return {
            "expected_revision": draft["revision"],
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in proof["risks"]],
        }

    def complete():
        return command(
            "/complete",
            {
                "final_id": final["id"],
                "final_revision": final["revision"],
                "expected_revision": get("")["revision"],
            },
        )

    chapter_path = f"/chapters/{chapter_id}"
    old_outline = confirm_body("/outline")
    assert command("/outline/confirm", old_outline).status_code == 200
    old_chapter = confirm_body(chapter_path)
    assert command(chapter_path + "/confirm", old_chapter).status_code == 200
    before = get("/finalization-preview")
    assert before["blocked_reasons"] == []
    changes = {"requirements": "限定到观测周期"}
    response = c.post(
        url + "/brief/action-preview",
        headers=headers,
        json={
            "expected_revision": brief,
            "action": "edit",
            "proposed_changes": changes,
        },
    )
    assert response.status_code == 200, response.text
    proof = response.json()["data"]
    response = c.patch(
        url + "/brief",
        headers=headers,
        json={
            **changes,
            "expected_revision": brief,
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in proof["risks"]],
        },
    )
    assert response.status_code == 200, response.text
    for path, token in [("/outline", old_outline), (chapter_path, old_chapter)]:
        preview = get("/finalization-preview")
        assert "BRIEF_RECONFIRMATION_REQUIRED" in preview["blocked_reasons"]
        source_set = before if path == "/outline" else preview
        assert command(
            "/finalize",
            {
                "model_selection": model,
                "expected_revision": preview["revision"],
                "source_revisions": source_set["source_revisions"],
                "acknowledged_risk_ids": [],
            },
        ).status_code == (412 if path == "/outline" else 409)
        assert complete().status_code == 409
        assert command(path + "/confirm", token).status_code == 409
        fresh = confirm_body(path)
        assert fresh["expected_revision"] == token["expected_revision"]
        assert command(path + "/confirm", fresh).status_code == 200
    after = get("/finalization-preview")
    assert (
        after["blocked_reasons"] == [] and before["source_revisions"] == after["source_revisions"]
    )
    assert before["revision"] != after["revision"]
    assert get(chapter_path)["content"]["content"] == chapter["content"]["content"]
    with engine.connect() as conn:
        data = conn.scalar(sa.select(runs.c.data).where(runs.c.id == run_id))
        assert data["outline_confirmation_history"][-1]["brief_revision"] == brief
        assert [r["brief_revision"] for r in data["chapter_confirmations"]] == [
            brief,
            data["brief_source_id"],
        ]
    if not repeat_edit:
        assert complete().status_code == 200
        return

    for requirement in ["Include newer results", "Include a methods comparison"]:
        revision = get("/brief")["revision"]
        changes = {"requirements": requirement}
        response = c.post(
            url + "/brief/action-preview",
            headers=headers,
            json={
                "action": "edit",
                "expected_revision": revision,
                "proposed_changes": changes,
            },
        )
        assert response.status_code == 200, response.text
        proof = response.json()["data"]
        response = c.patch(
            url + "/brief",
            headers=headers,
            json={
                **changes,
                "expected_revision": revision,
                "confirmation_token": proof["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
        )
        assert response.status_code == 200, response.text
        assert command("/outline/confirm", confirm_body("/outline")).status_code == 200
        assert get(chapter_path)["brief_reconfirmation_required"]
        assert "BRIEF_RECONFIRMATION_REQUIRED" in get("/finalization-preview")["blocked_reasons"]
    updated = c.patch(
        url + chapter_path,
        headers=headers,
        json={
            "expected_revision": chapter["revision"],
            "markdown": "Human-updated methods comparison.",
        },
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["data"]["brief_reconfirmation_required"]
    assert complete().status_code == 409
    assert command(chapter_path + "/confirm", confirm_body(chapter_path)).status_code == 200
    assert get(chapter_path)["content"]["content"] == "Human-updated methods comparison."
    assert "BRIEF_RECONFIRMATION_REQUIRED" not in get("/finalization-preview")["blocked_reasons"]
