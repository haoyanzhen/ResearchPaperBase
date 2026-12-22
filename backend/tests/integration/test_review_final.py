"""Finalization keeps accepted chapter bytes and cross-version reference identity."""

# ruff: noqa: F811

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import UUID, uuid4

import pytest
from test_account_auth import csrf, login, register
from test_project_maintenance import archive, confirmed, delete
from test_project_maintenance import preview as lifecycle_preview
from test_research_sessions import seed_version
from test_review_commands import classify
from test_search_terms import post, ready, subject  # noqa: F401

from rpb.adapters import review_generation as g
from rpb.adapters import review_worker as worker_module
from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.knowledge_evidence_tables import evidence
from rpb.adapters.review_final import assemble_body, components


@pytest.mark.parametrize(
    "stale_source",
    [
        False,
        True,
        "components",
        "protected_aggregate",
        "download_revocation",
        "download_rejection",
        "source_revocation",
    ],
)
def test_finalize_and_review_mixed_versions(subject, monkeypatch, tmp_path, stale_source):
    c, headers, root, app, engine, _ = subject
    pid = UUID(root.split("/")[-1])
    v1 = seed_version(engine, pid)
    model = ready(subject, materials=False)
    model_body = {"model_selection": model, "acknowledged_risk_ids": []}
    created = post(
        c, headers, root + "/review-runs", {"topic": "Observations", "model_selection": model}
    )
    assert created.status_code == 202
    run = created.json()["data"]["run"]
    url = root + "/review-runs/" + run["id"]
    store = app.state.review_store

    def get(path):
        response = c.get(url + path)
        assert response.status_code == 200, response.text
        return response.json()["data"]

    def confirm(path):
        draft = get(path)
        proof = draft["confirmations"][0]
        response = post(
            c,
            headers,
            url + path + "/confirm",
            {
                "expected_revision": draft["revision"],
                "confirmation_token": proof["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        )
        assert response.status_code == 200, response.text
        return response.json()["data"]

    classify(c, headers, root + "/material-sources/" + run["brief_source_id"] + "/classification")
    job = store.claim()
    store.finish(
        job,
        {
            "expanded_brief": {
                "topic": "Observations",
                "scope": "Measurements",
                "background": "Prior surveys",
            },
            "title": "Observations",
            "abstract_prompt": "Distinguish the reported measurements.",
            "chapters": [
                {
                    "title": title,
                    "type": "Methods",
                    "required": i < 2,
                    "key_points": ["Source"],
                    "support_summary": "Known observations",
                    "risk_codes": [],
                }
                for i, title in enumerate(("First", "Second", "Optional"))
            ],
            "input_dependencies": job["input_dependencies"],
        },
    )
    outline = confirm("/outline")
    first, second, optional = ["/chapters/" + x["id"] for x in outline["chapters"]]
    preview_path = "/finalization-preview"
    assert get(preview_path)["blocked_reasons"] == ["REQUIRED_CHAPTER_NOT_CONFIRMED"]
    refs = []
    asset = str(uuid4())

    def write_chapter(path, version, text):
        pending = get(path)
        admitted = post(
            c,
            headers,
            url + path + "/generate",
            dict(model_body, expected_revision=pending["revision"]),
            str(uuid4()),
        )
        assert admitted.status_code == 202, admitted.text
        job = store.claim()
        assert job["knowledge_version_id"] == version
        ref = {
            "id": str(uuid4()),
            "project_id": str(pid),
            "knowledge_version_id": version,
            "asset_id": asset,
            "asset_kind": "paper",
            "origin_evidence_id": str(uuid4()),
        }
        with engine.begin() as conn:
            conn.execute(
                evidence.insert().values(
                    project_id=pid,
                    id=UUID(ref["id"]),
                    knowledge_version_id=UUID(version),
                    body=ref,
                    body_digest=content_digest(ref),
                    excerpt_digest="fixture",
                )
            )
        refs.append(ref)
        store.finish(
            job,
            {"markdown": text, "evidence": [ref], "input_dependencies": job["input_dependencies"]},
        )

    write_chapter(first, v1, "Observation recorded [1].")
    pending = get(first)
    manual = c.patch(
        url + first,
        headers=headers,
        json={
            "expected_revision": pending["revision"],
            "markdown": "Human-approved wording [1] [999].",
        },
    ).json()["data"]
    first_confirmed = confirm(first)
    v2 = seed_version(engine, pid)
    write_chapter(second, v2, "Second source wording [1].")
    second_confirmed = confirm(second)
    assert get(optional)["content"] is None
    blocked = get(preview_path)
    assert blocked["blocked_reasons"] == ["CHAPTER_SOURCE_RESTRICTED"]
    blocked_request = dict(
        model_body,
        expected_revision=blocked["revision"],
        source_revisions=blocked["source_revisions"],
    )
    assert post(c, headers, url + "/finalize", blocked_request, str(uuid4())).status_code == 409
    classify(
        c, headers, root + "/material-sources/" + manual["review_source_id"] + "/classification"
    )

    preview = get(preview_path)
    assert not preview["blocked_reasons"] and preview["confirmations"] == []
    assert preview["optional_chapters"] == [
        {"chapter_id": outline["chapters"][2]["id"], "confirmed_revision": None}
    ]
    assert preview["source_revisions"]["chapters"] == [
        {"chapter_id": s["id"], "revision": s["revision"]}
        for s in (first_confirmed, second_confirmed)
    ]
    args = dict(
        model_body,
        expected_revision=preview["revision"],
        source_revisions=preview["source_revisions"],
    )
    stale_sources = dict(
        preview["source_revisions"], chapters=preview["source_revisions"]["chapters"][:1]
    )
    assert (
        post(
            c, headers, url + "/finalize", dict(args, source_revisions=stale_sources), str(uuid4())
        ).status_code
        == 412
    )
    v3 = seed_version(engine, pid)
    response = post(c, headers, url + "/finalize", args, "accept-final-mixed")
    assert response.status_code == 202, response.text
    handle = response.json()["data"]
    assert handle["knowledge_version_id"] == v3 and handle["target"]["id"] == run["id"]
    assert post(c, headers, url + "/finalize", args, "accept-final-mixed").json()["data"] == handle
    assert get("")["current_final_id"] is None
    assert post(c, headers, url + "/finalize", args, str(uuid4())).status_code == 409
    v4 = seed_version(engine, pid)

    recorded = []

    def resolve(conn, files, project, version, identity):
        ref = next(r for r in refs if r["id"] == str(identity))
        assert (str(project), str(version)) == (ref["project_id"], ref["knowledge_version_id"])
        return {"excerpt": "Text from " + str(version), "text_source_kind": "full_text"}

    def paper(conn, project, version, identity):
        assert project == pid and str(identity) == asset and str(version) in {v1, v2}
        return {
            "metadata": {
                "title": "Original publication",
                "doi": "10.1/original",
                "authors": ["A. Author"],
                "year": 2018,
            }
        }

    class Provider:
        abstract = "A concise summary."

        def review_proposal(self, config, model, secret, query, evidence, authorize, system):
            with authorize():
                recorded.append((system, json.loads(query)))
            if system == g.FINAL_METADATA:
                if stale_source == "source_revocation":
                    source = (
                        root + "/material-sources/" + manual["review_source_id"] + "/classification"
                    )
                    classification = c.get(source).json()["data"]
                    change = post(
                        c,
                        headers,
                        source + "/correct",
                        {
                            "expected_revision": classification["revision"],
                            "content_revision": manual["revision"],
                            "classification": "private",
                            "basis": "Withdrawn before independent final review",
                            "explicit_confirmation": True,
                        },
                        str(uuid4()),
                    )
                    assert change.status_code == 200, change.text
                return {"abstract": self.abstract, "keywords": ["observations"]}
            return {
                "issues": [
                    {
                        "description": "Check cross-section terminology",
                        "suggestion": "Use the defined term",
                    }
                ]
            }

    monkeypatch.setattr(worker_module, "resolve", resolve)
    monkeypatch.setattr(worker_module, "paper", paper)
    provider = Provider()
    worker = worker_module.ReviewWorker(store, tmp_path, None, provider)
    assert worker.run_once()
    result = c.get(handle["status_url"]).json()["data"]
    if stale_source == "source_revocation":
        assert result["execution_status"] == "failed", result
        registration = c.get(
            root + "/material-sources/" + manual["review_source_id"] + "/classification"
        )
        assert registration.json()["data"]["classification"] == "private"
        assert [system for system, _ in recorded] == [g.FINAL_METADATA]
        assert get("")["current_final_id"] is None
        assert get(first)["content"] == first_confirmed["content"]
        assert get(second)["content"] == second_confirmed["content"]
        return
    assert result["execution_status"] == "succeeded", result
    final_id = result["result_refs"][0]["id"]
    final_path = "/finals/" + final_id
    final = get(final_path)
    assert get("")["current_final_id"] == final_id
    assert get("")["lifecycle_status"] == "waiting_user"
    assert final["acceptance"] == "accepted" and final["acceptance_source"] == "default"
    assert final["source_outline_revision"] == outline["revision"]
    assert final["source_outline_confirmation"]["revision"] == outline["revision"]
    assert (
        final["source_outline_confirmation"]["actor_id"]
        and final["source_outline_confirmation"]["at"]
    )
    assert final["source_chapter_titles"][first_confirmed["id"]] == first_confirmed["title"]
    assert final["source_chapter_revisions"] == args["source_revisions"]["chapters"]
    assert final["knowledge_version_id"] == v3 and final["references"] == refs
    assert "Human-approved wording [1 p1] [999]." in final["content"]["content"]
    assert "Second source wording [1 p2]." in final["content"]["content"]
    assert final["content"]["content"].count("DOI 10.1/original") == 1
    assert final["citation_issues"][0]["kind"] == "citation_link"
    assert get(first) == first_confirmed and get(second) == second_confirmed
    assert [s for s, _ in recorded] == [g.FINAL_METADATA, g.FINAL_REVIEW]
    # Summarization sees the body only; the independent audit gets the bound excerpts.
    assert set(recorded[0][1]) == {"manuscript"}
    assert [(x["marker"], x["excerpt"]) for x in recorded[1][1]["original_citations"]] == [
        ("[1 p1]", "Text from " + v1),
        ("[1 p2]", "Text from " + v2),
    ]
    assert recorded[1][1]["manuscript"] == final["content"]["content"]
    assert [x["knowledge_version_id"] for x in recorded[1][1]["original_citations"]] == [v1, v2]

    if stale_source in ("components", "protected_aggregate"):
        edit = c.patch(
            url + final_path,
            headers=headers,
            json={
                "expected_revision": final["revision"],
                "markdown": final["content"]["content"] + "\n## 附记\n保留",
            },
        )
        assert edit.status_code == 200
        saved = get(final_path)
        classify(
            c, headers, root + "/material-sources/" + saved["review_source_id"] + "/classification"
        )
        if stale_source == "protected_aggregate":
            assert not get(preview_path)["confirmations"]
            selected = c.get(url + preview_path, params={"model_selection": json.dumps(model)})
            assert selected.status_code == 200, selected.text
            preview = selected.json()["data"]
            proof = preview["confirmations"][0]
            assert proof["affected_items"][0]["content_scope"] == ["body", "abstract", "references"]
            regenerate = dict(
                model_body,
                expected_revision=preview["revision"],
                source_revisions=preview["source_revisions"],
            )
            assert post(c, headers, url + "/finalize", regenerate).status_code == 409
            regenerate["confirmation_token"] = proof["confirmation_token"]
            switched = dict(regenerate, model_selection=dict(model, model_id="other"))
            assert post(c, headers, url + "/finalize", switched).status_code == 409
            task = post(c, headers, url + "/finalize", regenerate, str(uuid4()))
            assert task.status_code == 202, task.text
            original_finish = store.finish
            later_markdown = saved["content"]["content"] + "\n另一窗口的迟到前编辑"

            def save_before_finish(job, proposal, **kwargs):
                result = c.patch(
                    url + final_path,
                    headers=headers,
                    json={"expected_revision": saved["revision"], "markdown": later_markdown},
                )
                assert result.status_code == 200
                return original_finish(job, proposal, **kwargs)

            with monkeypatch.context() as delayed:
                delayed.setattr(store, "finish", save_before_finish)
                assert worker.run_once()
            assert (
                c.get(task.json()["data"]["status_url"]).json()["data"]["execution_status"]
                == "failed"
            )
            saved = get(final_path)
            assert saved["content"]["content"] == later_markdown
            assert saved["acceptance"] == "accepted" and get("")["current_final_id"] == saved["id"]
            assert get(first) == first_confirmed and get(second) == second_confirmed
            selected = c.get(url + preview_path, params={"model_selection": json.dumps(model)})
            fresh = selected.json()["data"]
            regenerate.update(
                expected_revision=fresh["revision"],
                confirmation_token=fresh["confirmations"][0]["confirmation_token"],
            )
            task = post(c, headers, url + "/finalize", regenerate, str(uuid4()))
            assert task.status_code == 202, task.text
            assert worker.run_once()
            assert (
                c.get(task.json()["data"]["status_url"]).json()["data"]["execution_status"]
                == "succeeded"
            )
            assert get("")["current_final_id"] != saved["id"]
            assert get(final_path)["content"] == saved["content"]
            current = get("")["current_final_id"]
            current_path = "/finals/" + current
            accepted_final = get(current_path)
            preview = c.post(
                url + final_path + "/action-preview",
                headers=headers,
                json={"action": "reject", "expected_revision": saved["revision"]},
            ).json()["data"]
            reject = post(
                c,
                headers,
                url + final_path + "/reject",
                dict(
                    expected_revision=saved["revision"],
                    confirmation_token=preview["confirmation_token"],
                    acknowledged_risk_ids=[],
                ),
            )
            assert reject.status_code == 200
            assert get("")["current_final_id"] == current and get(current_path) == accepted_final
            assert (
                c.get(
                    url + current_path + "/download",
                    params={"expected_revision": accepted_final["revision"]},
                ).content
                == accepted_final["content"]["content"].encode()
            )
            return
        command = dict(model_body, expected_revision=saved["revision"], components=["abstract"])
        endpoint = url + final_path
        assert post(c, headers, endpoint + "/generate-components", command).status_code == 409
        preview = c.post(
            endpoint + "/action-preview",
            headers=headers,
            json={
                "expected_revision": saved["revision"],
                "action": "generate_components",
                "proposed_changes": {"model_selection": model, "components": ["abstract"]},
            },
        )
        assert preview.status_code == 200, preview.text
        proof = preview.json()["data"]
        assert proof["affected_items"][0]["content_scope"] == ["abstract"]
        command["confirmation_token"] = proof["confirmation_token"]
        assert (
            post(
                c,
                headers,
                endpoint + "/generate-components",
                dict(command, components=["references"]),
            ).status_code
            == 409
        )
        admitted = post(c, headers, endpoint + "/generate-components", command)
        assert admitted.status_code == 202, admitted.text
        provider.abstract = "New abstract."
        assert worker.run_once()
        assert (
            c.get(admitted.json()["data"]["status_url"]).json()["data"]["execution_status"]
            == "succeeded"
        )
        assert recorded[-1] == (g.FINAL_METADATA, {"manuscript": saved["content"]["content"]})
        updated = get(final_path)
        assert updated["content"]["content"] == saved["content"]["content"].replace(
            "A concise summary.", "New abstract."
        )
        assert updated["revision"] != saved["revision"]
        assert updated["abstract"] == "New abstract."
        assert updated["review_history"] == saved["review_history"]
        assert get(first) == first_confirmed
        issue = updated["review_history"][0]["issues"][0]
        resolve_url = endpoint + "/issues/" + issue["id"] + "/resolve"
        disposition = dict(
            expected_revision=updated["revision"], issue_revision=issue["revision"], action="ignore"
        )
        assert post(c, headers, resolve_url, disposition, "before-rejection-key").status_code == 200
        reject_preview = c.post(
            endpoint + "/action-preview",
            headers=headers,
            json={"expected_revision": updated["revision"], "action": "reject"},
        )
        assert reject_preview.status_code == 200, reject_preview.text
        reject_proof = reject_preview.json()["data"]
        assert reject_proof["affected_items"][0]["operation"] == "reject"
        assert reject_proof["target"]["id"] == updated["id"]
        reject_body = dict(
            expected_revision=updated["revision"],
            acknowledged_risk_ids=[],
            confirmation_token=reject_proof["confirmation_token"],
        )
        rejected = post(c, headers, endpoint + "/reject", reject_body)
        assert rejected.status_code == 200, rejected.text
        assert post(c, headers, resolve_url, disposition, "before-rejection-key").status_code == 404
        assert c.get(endpoint).status_code == 404
        assert (
            c.get(
                endpoint + "/download", params={"expected_revision": updated["revision"]}
            ).status_code
            == 404
        )
        assert (
            c.patch(
                endpoint,
                headers=headers,
                json={"expected_revision": updated["revision"], "markdown": "revive"},
            ).status_code
            == 404
        )
        trace = get("")["rejected_finals"]
        assert (
            len(trace) == 1
            and trace[0]["id"] == final_id
            and trace[0]["actor_id"]
            and trace[0]["at"]
        )
        assert trace[0]["source_action"] == "Review.RejectFinal" and "content" not in trace[0]
        assert get("")["current_final_id"] is None
        return

    review = post(
        c,
        headers,
        url + final_path + "/review",
        dict(model_body, expected_revision=final["revision"]),
        "independent-final-review",
    )
    assert review.status_code == 202 and review.json()["data"]["knowledge_version_id"] == v4
    assert worker.run_once()
    reviewed = get(final_path)
    assert reviewed["content"] == final["content"] and reviewed["revision"] == final["revision"]
    assert reviewed["review_history"][0] == final["review_history"][0]
    assert [x["knowledge_version_id"] for x in reviewed["review_history"]] == [v3, v4]

    preview = get(preview_path)
    rerun_args = dict(
        model_body,
        expected_revision=preview["revision"],
        source_revisions=preview["source_revisions"],
    )
    bad_metadata = post(c, headers, url + "/finalize", rerun_args, "finalize-extra-heading")
    assert bad_metadata.status_code == 202
    provider.abstract = "# Unapproved body heading"
    assert worker.run_once()
    malformed = c.get(bad_metadata.json()["data"]["status_url"]).json()["data"]
    assert malformed["execution_status"] == "failed"
    assert recorded[-1][0] == g.FINAL_METADATA
    assert get(final_path) == reviewed and get("")["current_final_id"] == final_id
    provider.abstract = "A concise summary."

    retry = post(c, headers, url + "/finalize", rerun_args, "finalize-after-accepted").json()[
        "data"
    ]
    active = c.get(retry["status_url"]).json()["data"]
    complete_path = url + "/complete"
    completion = dict(
        expected_revision=get("")["revision"],
        final_id=final_id,
        final_revision=reviewed["revision"],
    )
    assert post(c, headers, complete_path, completion).status_code == 409
    assert c.get(retry["status_url"]).json()["data"] == active
    cancelled = post(
        c,
        headers,
        active["cancel_url"],
        {
            "expected_revision": active["revision"],
            "attempt_id": active["attempt_id"],
        },
    )
    assert cancelled.status_code == 200
    assert get(final_path) == reviewed and get("")["current_final_id"] == final_id

    if stale_source:
        rerun = post(c, headers, url + "/finalize", rerun_args, "finalize-stale-sources").json()[
            "data"
        ]
        edited = c.patch(
            url + second,
            headers=headers,
            json={
                "expected_revision": second_confirmed["revision"],
                "markdown": "Changed tracked source [1].",
            },
        )
        assert edited.status_code == 200
        assert store.claim() is None
        assert c.get(rerun["status_url"]).json()["data"]["execution_status"] == "failed"
        assert get(final_path) == reviewed and get("")["current_final_id"] == final_id
    assert c.get(url + "/finals/" + str(uuid4())).status_code == 404

    finding = reviewed["review_history"][0]["issues"][0]
    issue_path = url + final_path + "/issues/" + finding["id"] + "/resolve"
    disposition = dict(
        expected_revision=reviewed["revision"],
        issue_revision=finding["revision"],
        action="ignore",
        note="误报：多个定位来自同一篇论文。",
    )
    stale = post(c, headers, issue_path, dict(disposition, issue_revision=str(uuid4())))
    assert stale.status_code == 412 and get(final_path) == reviewed
    resolved = post(c, headers, issue_path, disposition, "record-false-positive")
    assert resolved.status_code == 200
    assert (
        post(c, headers, issue_path, disposition, "record-false-positive").json()["data"]
        == (resolved.json()["data"])
    )
    marked = get(final_path)
    assert marked["revision"] == reviewed["revision"] and marked["content"] == reviewed["content"]
    assert marked["review_history"][0]["issues"][0]["resolution"] == "ignored"
    assert marked["review_history"][0]["issues"][0]["note"] == disposition["note"]
    markdown = marked["content"]["content"].replace("A concise summary.", "中文摘要。")
    markdown = markdown.replace("## 关键词\n\nobservations", "## 关键词\n\n观测、原始证据")
    download = url + final_path + "/download"
    old_attachment = c.get(download, params={"expected_revision": marked["revision"]})
    assert old_attachment.status_code == 200
    assert old_attachment.headers["content-type"] == "text/markdown; charset=utf-8"
    assert (
        old_attachment.headers["content-disposition"]
        == f'attachment; filename="review-{final_id}.md"'
    )
    assert old_attachment.headers["cache-control"] == "no-store"
    assert old_attachment.headers["x-content-type-options"] == "nosniff"
    assert old_attachment.content == marked["content"]["content"].encode()
    assert c.get(download).status_code == 428

    def during_download(change):
        selected, release_file = Event(), Event()
        invoke = store.invoke

        def pause_after_read(operation, *args, **kwargs):
            value = invoke(operation, *args, **kwargs)
            if operation == "download_final":
                selected.set()
                assert release_file.wait(10)
            return value

        with monkeypatch.context() as hooks, ThreadPoolExecutor(max_workers=1) as pool:
            hooks.setattr(store, "invoke", pause_after_read)
            pending = pool.submit(c.get, download, params={"expected_revision": marked["revision"]})
            try:
                assert selected.wait(5)
                changed = change()
            finally:
                release_file.set()
            streamed = pending.result(timeout=5)
            assert streamed.status_code == 200
            assert streamed.content == marked["content"]["content"].encode()
            return changed

    if stale_source == "download_rejection":
        endpoint = url + final_path
        token = c.post(
            endpoint + "/action-preview",
            headers=headers,
            json=dict(action="reject", expected_revision=marked["revision"]),
        )
        assert token.status_code == 200, token.text
        rejected = during_download(
            lambda: post(
                c,
                headers,
                endpoint + "/reject",
                dict(
                    expected_revision=marked["revision"],
                    acknowledged_risk_ids=[],
                    confirmation_token=token.json()["data"]["confirmation_token"],
                ),
                str(uuid4()),
            )
        )
        assert rejected.status_code == 200, rejected.text
        assert c.get(download, params={"expected_revision": marked["revision"]}).status_code == 404
        assert c.get(endpoint).status_code == 404
        return
    if stale_source == "download_revocation":
        permit = lifecycle_preview(c, headers, root, c.get(root).json()["data"], "delete")
        assert permit.status_code == 200, permit.text
        revoked = during_download(
            lambda: delete(c, headers, root, confirmed(permit.json()["data"]))
        )
        assert revoked.status_code in (200, 204), revoked.text
        assert c.get(download, params={"expected_revision": marked["revision"]}).status_code == 404
        return
    patch = dict(expected_revision=str(uuid4()), markdown=markdown)
    assert c.patch(url + final_path, headers=headers, json=patch).status_code == 412
    patch["expected_revision"] = marked["revision"]
    changed = during_download(lambda: c.patch(url + final_path, headers=headers, json=patch))
    assert changed.status_code == 200, changed.json()
    new = get(final_path)
    assert new["revision"] != marked["revision"] and new["content"]["content"] == markdown
    assert new["content"]["content_state"] == "manual_edit" and new["abstract"] == "中文摘要。"
    assert new["keywords"] == ["观测", "原始证据"]
    assert new["review_history"] == marked["review_history"]
    assert (
        new["references"] == refs
        and new["source_chapter_revisions"] == marked["source_chapter_revisions"]
    )
    assert new["citation_issues"][0]["source_revision"] == new["revision"]
    assert get("")["current_final_id"] == final_id
    assert "FINAL_CONTENT_PROTECTED" in get(preview_path)["blocked_reasons"]
    restricted = post(
        c,
        headers,
        url + final_path + "/review",
        dict(
            model_body,
            expected_revision=new["revision"],
        ),
        "unconfirmed-final-source",
    )
    assert restricted.status_code == 409
    assert get(final_path) == new

    before_completion = get("")
    assert c.get(download, params={"expected_revision": marked["revision"]}).status_code == 412
    exact = {"expected_revision": new["revision"]}
    assert c.get(download, params=exact).content == markdown.encode()
    assert (
        c.get(download, params=exact, headers={"X-Expected-Actor": str(uuid4())}).status_code == 401
    )
    assert old_attachment.content == marked["content"]["content"].encode()
    completion = dict(
        expected_revision=before_completion["revision"],
        final_id=final_id,
        final_revision=new["revision"],
    )
    assert (
        post(
            c, headers, complete_path, dict(completion, final_revision=marked["revision"])
        ).status_code
        == 412
    )
    assert (
        post(
            c, headers, complete_path, dict(completion, expected_revision=str(uuid4()))
        ).status_code
        == 412
    )
    assert (
        post(c, headers, complete_path, dict(completion, final_id=str(uuid4()))).status_code == 409
    )
    assert get("") == before_completion
    if stale_source:
        failure = post(c, headers, complete_path, completion, "complete-reviewed-run")
        assert failure.status_code == 409 and get("") == before_completion
        return

    # Pause completion under the Project lock while a concurrent edit reaches admission.
    entered, release, edit_attempted, task_attempted = Event(), Event(), Event(), Event()
    complete = store.complete_run
    invoke = store.invoke

    def hold_completion(*args):
        entered.set()
        assert release.wait(5)
        return complete(*args)

    def observe_edit(operation, *args):
        if operation == "edit_final":
            edit_attempted.set()
        if operation == "review_final":
            task_attempted.set()
        return invoke(operation, *args)

    with monkeypatch.context() as hooks, ThreadPoolExecutor(max_workers=3) as executor:
        hooks.setattr(store, "complete_run", hold_completion)
        hooks.setattr(store, "invoke", observe_edit)
        completed_request = executor.submit(
            post, c, headers, complete_path, completion, "complete-reviewed-run"
        )
        try:
            assert entered.wait(5)
            competing = executor.submit(
                c.patch,
                url + final_path,
                headers=headers,
                json={"expected_revision": new["revision"], "markdown": "Concurrent edit"},
            )
            competing_task = executor.submit(
                post,
                c,
                headers,
                url + final_path + "/review",
                dict(model_body, expected_revision=new["revision"]),
                "concurrent-final-review",
            )
            assert edit_attempted.wait(5) and task_attempted.wait(5)
        finally:
            release.set()
        finished = completed_request.result(timeout=5)
        assert competing.result(timeout=5).status_code == 409
        assert competing_task.result(timeout=5).status_code == 409
    assert finished.status_code == 200, finished.json()
    done = finished.json()["data"]
    assert (
        done["lifecycle_status"] == "succeeded"
        and done["revision"] != before_completion["revision"]
    )
    assert done["current_final_id"] == final_id and done["tasks"] == before_completion["tasks"]
    proofread = get(final_path)
    assert proofread["revision"] != new["revision"] and get("") == done
    assert proofread["review_history"] == new["review_history"]
    assert proofread["references"] == refs
    assert [x["evidence_ids"] for x in proofread["citation_occurrences"]] == [
        [ref["id"]] for ref in refs
    ]
    assert c.get(download, params=exact).status_code == 412
    markdown = markdown.replace("[1 p1]", "[1]").replace("[1 p2]", "[1]")
    assert proofread["content"]["content"] == markdown
    exact = {"expected_revision": proofread["revision"]}
    replay = post(c, headers, complete_path, completion, "complete-reviewed-run")
    assert replay.status_code == 200 and replay.json()["data"] == done
    assert (
        post(
            c,
            headers,
            complete_path,
            dict(completion, final_revision=marked["revision"]),
            "complete-reviewed-run",
        ).status_code
        == 409
    )
    assert (
        c.patch(
            url + final_path,
            headers=headers,
            json={
                "expected_revision": new["revision"],
                "markdown": "Would rewrite",
            },
        ).status_code
        == 409
    )
    assert (
        c.patch(
            url + first,
            headers=headers,
            json={
                "expected_revision": first_confirmed["revision"],
                "markdown": "Would rewrite source",
            },
        ).status_code
        == 409
    )
    assert (
        post(
            c,
            headers,
            url + final_path + "/review",
            dict(
                model_body,
                expected_revision=new["revision"],
            ),
            "post-completion-review",
        ).status_code
        == 409
    )
    assert c.get(download, params=exact).content == markdown.encode()
    assert get(final_path) == proofread and get("") == done

    outsider = type(c)(app, base_url=str(c.base_url))
    outside_headers = csrf(outsider)
    assert outsider.get(download, params=exact).status_code == 401
    assert register(outsider, outside_headers, "Bob", "bob@example.invalid").status_code == 201
    login(outsider, outside_headers, "Bob")
    assert outsider.get(download, params=exact).status_code == 404
    assert post(outsider, csrf(outsider), issue_path, disposition, str(uuid4())).status_code == 404
    assert outsider.get(url + final_path).status_code == 404
    # All commands below use fresh receipts and the exact currently saved revisions.
    final_body = dict(model_body, expected_revision=new["revision"])
    for path, changes in (
        ("/brief", dict(topic="Changed topic")),
        ("/outline", dict(title="Changed outline")),
    ):
        response = c.patch(
            url + path,
            headers=headers | {"Idempotency-Key": str(uuid4())},
            json=dict(expected_revision=get(path)["revision"], acknowledged_risk_ids=[], **changes),
        )
        assert response.status_code == 409, (path, response.text)
        assert response.json()["error"]["code"] == "STATE_OPERATION_NOT_ALLOWED", path
    confirm_body = dict(acknowledged_risk_ids=[], confirmation_token="unused")
    for path, payload in (
        (complete_path, dict(completion, expected_revision=done["revision"])),
        (url + "/outline/confirm", dict(confirm_body, expected_revision=outline["revision"])),
        (
            url + first + "/confirm",
            dict(confirm_body, expected_revision=first_confirmed["revision"]),
        ),
        (url + first + "/source", dict(expected_revision=first_confirmed["revision"])),
        (
            url + first + "/issues/" + str(uuid4()) + "/resolve",
            dict(
                expected_revision=first_confirmed["revision"],
                issue_revision=str(uuid4()),
                action="ignore",
            ),
        ),
        (
            active["cancel_url"],
            dict(expected_revision=active["revision"], attempt_id=active["attempt_id"]),
        ),
        (issue_path, dict(disposition, expected_revision=new["revision"])),
        (
            url + final_path + "/reject",
            dict(
                expected_revision=new["revision"],
                acknowledged_risk_ids=[],
                confirmation_token="unused",
            ),
        ),
        (url + final_path + "/generate-components", dict(final_body, components=["abstract"])),
        (url + "/finalize", rerun_args),
        (
            url + first + "/generate",
            dict(model_body, expected_revision=first_confirmed["revision"]),
        ),
        (url + first + "/review", dict(model_body, expected_revision=first_confirmed["revision"])),
        (url + "/outline/generate", dict(model_body, expected_revision=outline["revision"])),
        (url + "/outline/review", dict(model_body, expected_revision=outline["revision"])),
    ):
        response = post(c, headers, path, payload, str(uuid4()))
        assert response.status_code == 409, (path, response.text)
        assert response.json()["error"]["code"] == "STATE_OPERATION_NOT_ALLOWED", path
    assert get(final_path) == proofread and get("") == done
    project = c.get(root).json()["data"]
    archive_token = lifecycle_preview(c, headers, root, project).json()["data"]
    assert archive(c, headers, root, confirmed(archive_token)).status_code == 200
    assert c.get(download, params=exact).content == markdown.encode()


def test_final_assembly_preserves_literal_markers():
    backtick = chr(96)
    fence = backtick * 3
    literal = rf"Inline {backtick}[1]{backtick}, escaped \[1], and [1](https://example.org)."
    literal += f"\n\n{fence}text\n[1]\n{fence}\n"
    literal += f"\n> {fence}\n> [1]\n> {fence}\n"
    first, second = {"id": "first", "asset_id": "a"}, {"id": "second", "asset_id": "b"}
    body, refs, issues = assemble_body(
        [
            {"title": "First", "evidence": [first], "content": {"content": "[1]"}},
            {
                "title": "Second",
                "evidence": [second],
                "content": {
                    "content": literal + f"\nUnclosed {backtick} cite [1], missing [2] [999]."
                },
            },
        ]
    )
    assert literal in body
    assert rf"Unclosed {backtick} cite [2 p1], missing \[2] [999]." in body
    assert refs == [first, second]
    assert len(issues) == 2


def test_final_assembly_keeps_following_chapter_outside_unclosed_code():
    first = {"title": "First", "evidence": [], "content": {"content": "~~~text\n[1]"}}
    second = {"title": "Second", "evidence": [], "content": {"content": "Visible text"}}
    body, refs, issues = assemble_body([first, second])
    assert "~~~text\n[1]\n~~~\n\n## Second\n\nVisible text" in body
    assert not refs and not issues


def test_final_metadata_stops_at_chapter_headings_and_ignores_fenced_headings():
    markdown = (
        "# 综述\n\n## 摘要\n\n首段\n~~~example\n## 关键词\n~~~\n\n"
        "## 关键词\n\n测光、光谱\n\n## 第一章\n\n## 摘要\n\n后文\n"
    )
    assert components(markdown) == ("首段\n~~~example\n## 关键词\n~~~", ["测光", "光谱"])


def test_complete_unchanged_legacy_manuscript_keeps_revision_and_review_history(subject):
    from test_review_final_editor_browser import seed_final

    client, headers, root, _, engine, _ = subject
    ready(subject, materials=False)
    run_id, old = seed_final(engine, UUID(root.split("/")[-1]))
    url = f"{root}/review-runs/{run_id}"
    final_url = url + "/finals/" + old["id"]
    revision = client.get(url).json()["data"]["revision"]
    before = client.get(final_url).json()["data"]
    completed = post(
        client,
        headers,
        url + "/complete",
        {"expected_revision": revision, "final_id": old["id"], "final_revision": old["revision"]},
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["data"]["lifecycle_status"] == "succeeded"
    current = client.get(final_url).json()["data"]
    assert (
        current["content"] == before["content"]
        and current["review_history"] == before["review_history"]
    )
    assert current["revision"] == old["revision"]
    assert current["citation_occurrences"] == []
    download = client.get(final_url + "/download", params={"expected_revision": old["revision"]})
    assert download.status_code == 200 and download.text == old["content"]["content"]
