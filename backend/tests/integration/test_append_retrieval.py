# ruff: noqa: F811
"""Append resolved search terms against an existing Run and durable source allowance."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_runs import browser_app, configured_browser  # noqa: F401
from test_construction_runs import Papers, setup
from test_mixed_material_retrieval import (
    candidate_list,
    catalog,  # noqa: F401
    request_confirmation,
    source,
    start,
    stored,
)
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.run_worker import RunWorker
from rpb.adapters.source_tables import dispatch_limits


def new_term(c, h, root, query, refs=None, *, confirmed=True):
    response = post(
        c,
        h,
        root + "/construction-workspace/search-terms",
        {"query": query, "source_policy": {"mode": "selected", "source_refs": refs}}
        if refs
        else {"query": query},
        str(uuid4()),
    )
    assert response.status_code == 201, response.text
    term = response.json()["data"]
    if confirmed:
        proof = term["confirmations"][0]
        response = post(
            c,
            h,
            root + "/construction-workspace/search-terms/" + term["id"] + "/confirm",
            {
                "expected_revision": term["revision"],
                "confirmation_token": proof["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        )
        assert response.status_code == 200, response.text
    return {"term_id": term["id"], "confirmed_revision": term["revision"]}


def allow_next_dispatch(engine):
    # The Run allowance is independent of the short-lived request pacing window.
    with engine.begin() as conn:
        conn.execute(
            dispatch_limits.update().values(next_at=sa.func.now() - sa.text("interval '1 minute'"))
        )


def read(c, url):
    return c.get(url).json()["data"]


def adopt(c, h, url):
    path, proof = request_confirmation(read(c, url), url)
    response = post(c, h, path, proof, str(uuid4()))
    assert response.status_code == 200, response.text


def append_body(c, url, term):
    return {
        "expected_revision": read(c, url)["revision"],
        "selected_terms": [term],
        "reason": "补足检索范围",
    }


class Overlap(Papers):
    def search(self, config, secret, query, window, limit, authorize):
        outcome = super().search(config, secret, query, window, limit, authorize)
        sample = outcome["items"][0]
        outcome["items"] = (
            [sample, {**sample, "title": "unaffected"}]
            if query == "graph"
            else [{**sample, "title": "graph", "url": "https://papers.example/addition"}]
        )
        return outcome


def test_append_keeps_immutable_snapshot_and_only_uses_remaining_and_updates_affected_group(
    subject,
):
    c, h, root, app, engine, _ = subject
    body, initial = setup(subject)
    second = new_term(c, h, root, "follow-up")
    third = new_term(c, h, root, "exhausted follow-up")
    body["result_limit_per_source"] = 3
    body["retrieval_range"] = {"published_from": "2025-01-01T00:00:00Z", "published_until": None}
    url = start(c, h, root, body)
    paper = Overlap()
    worker = RunWorker(app.state.run_store, paper)
    assert worker.run_once()
    adopt(c, h, url)
    for candidate in candidate_list(c, url):
        response = c.patch(
            url + "/candidates/" + candidate["id"],
            headers={**h, "Idempotency-Key": str(uuid4())},
            json={
                "expected_revision": candidate["revision"],
                "screening": {"valid": True, "reason": candidate["metadata"]["title"]},
            },
        )
        assert response.status_code == 200, response.text
    before = read(c, url)
    original = {c["metadata"]["title"]: c for c in candidate_list(c, url)}
    path = url + "/append-search-terms"
    payload = append_body(c, url, second)
    key = str(uuid4())
    accepted = post(c, h, path, payload, key)
    assert accepted.status_code == 202, accepted.text
    assert post(c, h, path, payload, key).json()["data"] == accepted.json()["data"]
    appended = read(c, url)
    assert appended["id"] == before["id"] and appended["input_snapshot"] == before["input_snapshot"]
    assert appended["config_snapshot"] == before["config_snapshot"]
    assert appended["task"]["attempt_id"] != before["task"]["attempt_id"]
    assert [t["term_id"] for t in appended["effective_selected_terms"]] == [
        initial["id"],
        second["term_id"],
    ]
    assert appended["waiting_items"] == []
    revisions = read(c, url + "/input-revisions")["items"]
    assert len(revisions) == 2
    assert revisions[0]["input_snapshot"] == before["input_snapshot"]
    assert revisions[1]["source_revision"] == revisions[0]["revision"]
    assert revisions[1]["revision"] == appended["effective_input_revision"]
    assert revisions[1]["reason"] == payload["reason"]
    assert revisions[1]["invalidated_waiting_item_id"] == before["waiting_items"][0]["id"]
    allow_next_dispatch(engine)
    assert worker.run_once() and not worker.run_once()
    assert paper.calls == [("graph", 3), ("follow-up", 1)]
    assert read(c, url)["phase"] == "retrieval"
    new_candidate = next(
        row
        for row in candidate_list(c, url)
        if row["source"]["search_term_id"] == second["term_id"]
    )
    assert new_candidate.get("deduplication") is None
    adopt(c, h, url)
    rows = {cand["id"]: cand for cand in candidate_list(c, url)}
    journal = read(c, url + "/input-revisions")["items"][-1]
    assert journal["affected_stages"] == ["retrieval", "screening"]
    assert journal["new_candidate_ids"] == [new_candidate["id"]]
    assert journal["affected_existing_candidate_ids"] == [original["graph"]["id"]]
    assert (
        rows[new_candidate["id"]]["deduplication"]["matched_candidate_id"]
        == original["graph"]["id"]
    )
    assert rows[original["graph"]["id"]]["screening_stale"] is True
    assert rows[original["graph"]["id"]]["screening"]["reason"] == "graph"
    assert rows[original["unaffected"]["id"]] == original["unaffected"]
    refusal = post(c, h, path, append_body(c, url, third), str(uuid4()))
    assert refusal.status_code == 409
    assert len(read(c, url + "/input-revisions")["items"]) == 2


def test_append_refuses_phase_revision_unconfirmed_duplicate_and_new_source(subject):
    c, h, root, app, _, _ = subject
    body, first = setup(subject)
    body["result_limit_per_source"] = 3
    valid = new_term(c, h, root, "verified")
    draft = new_term(c, h, root, "draft", confirmed=False)
    url = start(c, h, root, body)
    path = url + "/append-search-terms"
    assert post(c, h, path, append_body(c, url, valid), str(uuid4())).status_code == 409
    assert RunWorker(app.state.run_store, Papers()).run_once()
    assert post(c, h, path, append_body(c, url, valid), str(uuid4())).status_code == 409
    adopt(c, h, url)
    outside = source(c, h, "https://api.openalex.org", "openalex")
    new_source = new_term(
        c, h, root, "other source", [{"source": "user", "config_id": outside["id"]}]
    )
    before = read(c, url)
    for term in (draft, body["selected_terms"][0], new_source):
        assert post(c, h, path, append_body(c, url, term), str(uuid4())).status_code == 409
    assert (
        post(
            c,
            h,
            path,
            append_body(c, url, valid) | {"expected_revision": str(uuid4())},
            str(uuid4()),
        ).status_code
        == 412
    )
    assert read(c, url)["revision"] == before["revision"]
    assert len(read(c, url + "/input-revisions")["items"]) == 1


def test_append_failure_preserves_previous_confirmed_candidates(subject):
    c, h, root, app, engine, _ = subject
    body, _ = setup(subject)
    term = new_term(c, h, root, "failing")
    url = start(c, h, root, body)
    assert RunWorker(app.state.run_store, Papers()).run_once()
    adopt(c, h, url)
    before = candidate_list(c, url)
    assert (
        post(
            c, h, url + "/append-search-terms", append_body(c, url, term), str(uuid4())
        ).status_code
        == 202
    )
    allow_next_dispatch(engine)
    assert RunWorker(app.state.run_store, Papers(failure=True)).run_once()
    run = read(c, url)
    assert run["steps"][0]["result_summary"]["sources"][-1]["error"] == "PROVIDER_TIMEOUT"
    adopt(c, h, url)
    assert candidate_list(c, url) == before


def test_append_cancel_discards_late_results(subject):
    c, h, root, app, engine, _ = subject
    body, _ = setup(subject)
    term = new_term(c, h, root, "late")
    url = start(c, h, root, body)
    assert RunWorker(app.state.run_store, Papers()).run_once()
    adopt(c, h, url)
    before = stored(engine, url)["candidates"]
    assert (
        post(
            c, h, url + "/append-search-terms", append_body(c, url, term), str(uuid4())
        ).status_code
        == 202
    )
    allow_next_dispatch(engine)
    sent, release = Event(), Event()

    class Late(Papers):
        def search(self, *args, **kwargs):
            outcome = super().search(*args, **kwargs)
            sent.set()
            assert release.wait(15)
            return outcome

    with ThreadPoolExecutor(max_workers=1) as pool:
        processing = pool.submit(RunWorker(app.state.run_store, Late()).run_once)
        try:
            assert sent.wait(15)
            run = read(c, url)
            cancellation = post(
                c,
                h,
                url + "/cancel",
                {
                    "expected_revision": run["revision"],
                    "attempt_id": run["task"]["attempt_id"],
                },
                str(uuid4()),
            )
            assert cancellation.status_code == 200, cancellation.text
        finally:
            release.set()
        assert processing.result(timeout=20)
    result = stored(engine, url)
    assert result["status"] == "cancelled"
    assert result["candidates"] == before
    assert len(result["source_results"]) == 1


def test_append_in_browser_keeps_same_run(monkeypatch, request):
    page, region, app, c, h, root = configured_browser(monkeypatch, request)
    new_term(c, h, root, "追加资料")
    page.reload()
    region.get_by_label("graph", exact=True).check()
    region.get_by_role("button", name="启动检索", exact=True).click()
    expect(region.get_by_role("heading", name="排队中", exact=True)).to_be_visible()
    worker = RunWorker(app.state.run_store, Papers())
    assert worker.run_once()
    region.get_by_role("button", name="刷新本次结果", exact=True).click()
    region.get_by_role("button", name="确认检索并去重", exact=True).click()
    fieldset = region.get_by_role("group", name="追加本轮检索词", exact=True)
    fieldset.get_by_label("追加资料", exact=True).check()
    fieldset.get_by_label("追加理由").fill("补充来源")
    fieldset.get_by_role("button", name="追加并检索").click()
    expect(fieldset).to_have_count(0)
    allow_next_dispatch(app.state.run_store.account.engine)
    assert worker.run_once()
    region.get_by_role("button", name="刷新本次结果", exact=True).click()
    expect(
        region.get_by_role("complementary", name="检索结果摘要").get_by_text(
            "检索词 追加资料", exact=False
        )
    ).to_be_visible()
    assert len(read(c, root + "/construction-runs")["items"]) == 1
    page.close()


def test_material_split_preserves_source_and_updates_counts(subject, catalog):
    from test_mixed_material_retrieval import worker as mixed_worker

    c, h, root, app, _, _ = subject
    body, _ = setup(subject)
    source(c, h, catalog[0])
    url = start(c, h, root, body)
    assert mixed_worker(app, catalog).run_once()
    adopt(c, h, url)
    before = {
        item["external_id"]: item for item in candidate_list(c, url) if item["kind"] == "material"
    }
    mirror = before["mirror"]
    command = url + "/candidates/" + mirror["id"] + "/deduplication-decision"
    payload = {
        "decision": "distinct",
        "expected_revision": mirror["revision"],
        "reason": "镜像实际为独立文件",
    }
    assert (
        post(c, h, command, payload | {"expected_revision": str(uuid4())}, str(uuid4())).status_code
        == 412
    )
    assert read(c, url)["steps"][0]["result_summary"]["material_deduplication"] == {
        "unique_count": 1,
        "duplicate_count": 1,
        "unresolved_count": 1,
    }
    result = post(c, h, command, payload, str(uuid4()))
    assert result.status_code == 200, result.text
    after = {
        item["external_id"]: item for item in candidate_list(c, url) if item["kind"] == "material"
    }
    assert after["guide"] == before["guide"]
    assert after["mirror"]["source"] == mirror["source"]
    assert after["mirror"]["deduplication"]["state"] == "distinct"
    assert (
        after["mirror"]["deduplication"]["history"][-1]["matched_candidate_id"]
        == before["guide"]["id"]
    )
    assert read(c, url)["steps"][0]["result_summary"]["material_deduplication"] == {
        "unique_count": 2,
        "duplicate_count": 0,
        "unresolved_count": 1,
    }
    assert read(c, root)["default_knowledge_version_id"] is None


def test_append_uses_remaining_material_budget_without_reopening_paper_budget(subject, catalog):
    from test_mixed_material_retrieval import worker as mixed_worker

    c, h, root, app, engine, _ = subject
    body, _ = setup(subject)
    body["result_limit_per_source"] = 2
    source(c, h, catalog[0])
    catalog[2]["resources"] = [{"name": "First material", "url": "https://source.example/one.txt"}]
    paper = Overlap()
    worker = mixed_worker(app, catalog, paper)
    url = start(c, h, root, body)
    assert worker.run_once()
    adopt(c, h, url)
    later = new_term(c, h, root, "material only remaining")
    assert (
        post(
            c, h, url + "/append-search-terms", append_body(c, url, later), str(uuid4())
        ).status_code
        == 202
    )
    catalog[2]["resources"] = [
        {"name": "Second material", "url": "https://source.example/two.txt"},
        {"name": "Over budget", "url": "https://source.example/three.txt"},
    ]
    allow_next_dispatch(engine)
    assert worker.run_once()
    assert paper.calls == [("graph", 2)]
    assert len(catalog[2]["requests"]) == 2
    results = read(c, url)["steps"][0]["result_summary"]["sources"]
    assert {
        (row["kind"], row["status"], row["count"])
        for row in results
        if row["term_id"] == later["term_id"]
    } == {("paper", "skipped", 0), ("material", "succeeded", 1)}
    adopt(c, h, url)
    materials = [item for item in candidate_list(c, url) if item["kind"] == "material"]
    assert [item["title"] for item in materials] == ["First material", "Second material"]
    assert all(item["deduplication"]["state"] == "distinct" for item in materials)


def test_material_split_in_browser(monkeypatch, request, catalog):
    from test_mixed_material_retrieval import worker as mixed_worker

    page, region, app, c, h, _ = configured_browser(monkeypatch, request)
    source(c, h, catalog[0])
    region.get_by_label("graph", exact=True).check()
    region.get_by_role("button", name="启动检索", exact=True).click()
    expect(region.get_by_role("heading", name="排队中", exact=True)).to_be_visible()
    assert mixed_worker(app, catalog).run_once()
    region.get_by_role("button", name="刷新本次结果", exact=True).click()
    region.get_by_role("button", name="确认检索并去重", exact=True).click()
    materials = region.get_by_role("region", name="资料检索结果", exact=True)
    materials.get_by_label("撤销理由", exact=True).fill("附件并非同一份")
    materials.get_by_role("button", name="撤销资料合并", exact=True).click()
    expect(materials.get_by_text("人工独立保留 · 附件并非同一份", exact=True)).to_be_visible()
    expect(
        region.get_by_role("complementary", name="检索结果摘要").get_by_text(
            "独立资料 2", exact=False
        )
    ).to_be_visible()
    page.close()


def test_material_split_refreshes_processing_proof_but_preserves_paper_work(subject, catalog):
    from test_mixed_material_retrieval import worker as mixed_worker
    from test_paper_processing import Prepared

    from rpb.adapters.paper_processing import ProcessingWorker

    c, h, root, app, _, _ = subject
    body, _ = setup(subject)
    source(c, h, catalog[0])
    url = start(c, h, root, body)
    assert mixed_worker(app, catalog).run_once()
    adopt(c, h, url)
    candidates = candidate_list(c, url)
    paper = next(row for row in candidates if row["kind"] == "paper")
    mirror = next(row for row in candidates if row.get("external_id") == "mirror")
    verdict = c.patch(
        url + "/candidates/" + paper["id"],
        headers=h | {"Idempotency-Key": str(uuid4())},
        json={
            "expected_revision": paper["revision"],
            "screening": {"valid": True, "reason": "selected"},
        },
    )
    assert verdict.status_code == 200, verdict.text
    adopt(c, h, url)
    assert ProcessingWorker(app.state.run_store, Prepared()).run_once()
    before = read(c, url)
    assert before["phase"] == "processing"
    old_url, proof = request_confirmation(before, url)
    processed = next(row for row in candidate_list(c, url) if row["kind"] == "paper")
    response = post(
        c,
        h,
        url + "/candidates/" + mirror["id"] + "/deduplication-decision",
        {
            "decision": "distinct",
            "expected_revision": mirror["revision"],
            "reason": "distinct material",
        },
        str(uuid4()),
    )
    assert response.status_code == 200, response.text
    assert read(c, url)["phase"] == "processing"
    assert next(row for row in candidate_list(c, url) if row["kind"] == "paper") == processed
    assert post(c, h, old_url, proof, str(uuid4())).status_code == 409
    adopt(c, h, url)
    assert read(c, url)["phase"] == "analysis"
