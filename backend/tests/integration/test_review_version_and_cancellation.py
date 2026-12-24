# ruff: noqa: F811
"""Real transaction interleavings on the disposable storage fixture."""

from uuid import uuid4

import pytest
from test_research_sessions import seed_version
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.modules.account_config.application.ports import AccountError


def test_queued_outline_keeps_version_and_cancelled_first_chapter_keeps_identity(subject):
    client, headers, root, app, engine, _ = subject
    model = ready(subject, materials=False)
    project_id = root.split("/")[-1]
    first_version = seed_version(engine, project_id)

    def submit(path, body, expected=200):
        response = post(client, headers, path, body, str(uuid4()))
        assert response.status_code == expected, response.text
        return response.json()["data"]

    created = submit(root + "/review-runs", {"topic": "天体测光", "model_selection": model}, 202)
    run_url = root + "/review-runs/" + created["run"]["id"]
    source = created["run"]["brief_source_id"]
    classification_url = root + "/material-sources/" + source + "/classification"
    classification = client.get(classification_url).json()["data"]
    submit(
        classification_url + "/confirm",
        {
            "expected_revision": classification["revision"],
            "content_revision": source,
            "classification": "public",
            "basis": "公开天体测光主题",
            "explicit_confirmation": True,
        },
    )
    second_version = seed_version(engine, project_id)
    store = app.state.review_store
    job = store.claim()
    assert job["knowledge_version_id"] == first_version
    store.finish(
        job,
        {
            "expanded_brief": {"topic": "恒星测光", "scope": "观测波段", "background": "光度校准"},
            "title": "测光",
            "abstract_prompt": "写明来源",
            "review_issues": [],
            "input_dependencies": job["input_dependencies"],
            "chapters": [
                {
                    "title": title,
                    "type": "方法",
                    "required": True,
                    "key_points": ["测光"],
                    "support_summary": "无证据",
                    "risk_codes": ["low_support_0"],
                }
                for title in ("观测", "校准")
            ],
        },
    )
    outline = client.get(run_url + "/outline").json()["data"]
    assert outline["knowledge_version_id"] == first_version
    confirmation = outline["confirmations"][0]
    submit(
        run_url + "/outline/confirm",
        {
            "expected_revision": outline["revision"],
            "confirmation_token": confirmation["confirmation_token"],
            "acknowledged_risk_ids": ["low_support_0"],
        },
    )
    chapter_url = run_url + "/chapters/" + outline["chapters"][0]["id"]

    def chapter():
        return client.get(chapter_url).json()["data"]

    pending = chapter()
    assert pending["content"] is None and pending["trace"] is None
    generate = {
        "expected_revision": pending["revision"],
        "acknowledged_risk_ids": [],
        "model_selection": model,
    }
    submit(chapter_url + "/generate", generate, 202)
    running = store.claim()
    assert running["knowledge_version_id"] == second_version
    assert chapter() == pending
    task = client.get(run_url).json()["data"]["tasks"][-1]
    other_url = run_url + "/chapters/" + outline["chapters"][1]["id"]
    other = client.get(other_url).json()["data"]
    submit(other_url + "/generate", dict(generate, expected_revision=other["revision"]), 202)
    other_job = store.claim()
    assert other_job["id"] != running["id"]
    other_inputs = other_job["input_dependencies"]
    store.finish(
        other_job,
        {
            "markdown": "独立校准稿",
            "evidence": [],
            "review_issues": [],
            "review_incomplete": True,
            "input_dependencies": other_inputs,
        },
    )
    finished_other = client.get(other_url).json()["data"]
    assert finished_other["content"]["content"] == "独立校准稿"
    record = finished_other["review_history"][-1]
    assert record["incomplete"] and record["issues"] == []
    assert record["content_revision"] == finished_other["revision"]
    assert record["knowledge_version_id"] == second_version
    assert chapter() == pending
    submit(
        task["cancel_url"],
        {"expected_revision": task["revision"], "attempt_id": task["attempt_id"]},
    )
    with pytest.raises(AccountError):
        store.finish(
            running,
            {
                "markdown": "迟到旧稿",
                "evidence": [],
                "input_dependencies": running["input_dependencies"],
            },
        )
    assert chapter() == pending
    submit(chapter_url + "/generate", generate, 202)
    retry = store.claim()
    assert retry["id"] != running["id"]
    store.fail(retry, "PROVIDER_RESPONSE_INVALID")
    assert chapter() == pending
    current_run = client.get(run_url).json()["data"]
    assert current_run["outline"]["confirmed_revision"] == outline["revision"]
    assert [t["execution_status"] for t in current_run["tasks"]] == [
        "succeeded",
        "cancelled",
        "succeeded",
        "failed",
    ]
    after = client.get(other_url).json()["data"]
    for snapshot in (after, finished_other):
        (proof,) = snapshot.pop("confirmations")
        assert proof["action"] == "confirm" and proof["subject_revision"] == snapshot["revision"]
    assert after == finished_other
