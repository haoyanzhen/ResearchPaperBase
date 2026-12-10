# ruff: noqa: F811
"""Mixed Run retrieval through HTTP, PostgreSQL, the Worker and Chromium."""

import json
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Event, Thread
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from jsonschema import Draft202012Validator
from playwright.sync_api import expect
from test_account_auth import SPEC
from test_admin_accounts import admin  # noqa: F401
from test_browser_runs import browser_app, configured_browser  # noqa: F401
from test_construction_runs import Papers, archive, setup
from test_search_terms import add, create, post, subject  # noqa: F401
from test_system_sources import create as create_system_source

from rpb.adapters.knowledge_tables import heads
from rpb.adapters.llm_provider import HTTPProvider, ProviderFailure
from rpb.adapters.material_retrieval import MaterialRetrieval
from rpb.adapters.run_tables import runs
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.source_provider import SourceProvider
from rpb.adapters.source_worker import SourceWorker
from rpb.adapters.sources import SourceStore

RESOURCES = [
    {
        "id": "guide",
        "name": "Field guide.pdf",
        "format": "PDF",
        "url": "https://docs.example/guide.pdf",
    },
    {"id": "mirror", "name": "Field GUIDE", "url": "https://mirror.example/guide.pdf"},
    {"id": "missing-title", "format": "MD", "url": "https://docs.example/notes.md"},
    {"id": "landing", "name": "Website", "format": "HTML", "url": "https://docs.example/catalog"},
    {"id": "table", "name": "Observations", "url": "https://docs.example/table.csv"},
]


@pytest.fixture
def catalog():
    served = {"status": 200, "requests": [], "resources": RESOURCES, "before_response": None}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            target = urlsplit(self.path)
            served["requests"].append(
                (target.path, parse_qs(target.query), self.headers.get("Authorization"))
            )
            if served["before_response"]:
                served["before_response"]()
            value = {
                "success": True,
                "result": {"count": 1, "results": [{"resources": served["resources"]}]},
            }
            self.send_response(served["status"])
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(value).encode())

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host, port = server.server_address
        yield f"http://{host}:{port}", (host, port), served
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def source(c, h, url, provider="ckan", **overrides):
    r = post(
        c,
        h,
        "/api/v1/me/data-source-configs",
        {
            "name": "Public catalog" if provider == "ckan" else provider,
            "provider": provider,
            "base_url": url,
            "access_mode": "anonymous",
            "enabled": True,
            **overrides,
        },
        str(uuid4()),
    )
    assert r.status_code == 201, r.text
    return r.json()["data"]


class PaperSource(Papers):
    def search(self, config, secret, query, window, limit, authorize):
        if config["provider"] == "openalex":
            with authorize(secret()):
                raise ProviderFailure("PROVIDER_TIMEOUT")
        return super().search(config, secret, query, window, limit, authorize)


def worker(app, catalog, papers=None):
    return RunWorker(
        app.state.run_store,
        papers or PaperSource(),
        MaterialRetrieval(HTTPProvider(frozenset({catalog[1]}))),
    )


def start(c, h, root, payload):
    route = root + "/construction-runs"
    r = post(c, h, route, payload, str(uuid4()))
    assert r.status_code == 202, r.text
    return route + "/" + r.json()["data"]["run"]["id"]


def request_confirmation(run, url):
    (wait,) = run["waiting_items"]
    proof = wait["confirmation"]
    return url + "/waiting-items/" + wait["id"] + "/confirm", {
        "expected_revision": wait["revision"],
        "subject_revision": proof["subject_revision"],
        "candidate_revision": proof["candidate_revision"],
        "confirmation_token": proof["confirmation_token"],
        "acknowledged_risk_ids": [],
    }


def candidate_list(c, url):
    response = c.get(url + "/candidates?page_size=100")
    assert response.status_code == 200
    schema = SPEC["paths"]["/projects/{project_id}/construction-runs/{run_id}/candidates"]["get"][
        "responses"
    ]["200"]["content"]["application/json"]["schema"]
    Draft202012Validator({**schema, "components": SPEC["components"]}).validate(response.json())
    return response.json()["data"]["items"]


def stored(engine, url):
    with engine.connect() as conn:
        return conn.scalar(sa.select(runs.c.payload).where(runs.c.id == UUID(url.split("/")[-1])))


def test_mr01_configured_catalog_connection_uses_saved_api_and_returns_sample(subject, catalog):
    c, h, _, app, _, key = subject
    settings = source(c, h, catalog[0], secret={"operation": "set", "value": "unused-credential"})
    command = post(c, h, f"/api/v1/me/data-source-configs/{settings['id']}/test", {}, str(uuid4()))
    assert command.status_code == 202
    task = command.json()["data"]
    account = app.state.run_store.terms.account
    store = SourceStore(account, key)
    assert SourceWorker(store, SourceProvider(frozenset({catalog[1]}))).run_once()
    job = c.get(task["status_url"]).json()["data"]
    assert job["execution_status"] == "succeeded", job
    result = c.get(job["result_refs"][0]["url"]).json()["data"]["payload"]
    assert result["material_lead_counts"] == {
        "download_hint": 3,
        "web_link": 1,
        "unsupported_format": 1,
    }
    Draft202012Validator(
        {
            "$ref": "#/components/schemas/ConnectionTest",
            "components": SPEC["components"],
        }
    ).validate(result)
    assert catalog[2]["requests"] == [
        ("/api/3/action/package_search", {"q": ["*:*"], "rows": ["1"]}, None)
    ]


def test_mr02_mr03_mr04_mixed_retrieval_and_manual_gate(subject, catalog):
    c, h, root, app, engine, _ = subject
    body, term = setup(subject)
    ckan = source(c, h, catalog[0])
    failing = source(c, h, "https://api.openalex.org", "openalex")
    url = start(c, h, root, body)
    assert worker(app, catalog).run_once()
    run = c.get(url).json()["data"]
    Draft202012Validator(
        {
            "$ref": "#/components/schemas/RetrievalRunView",
            "components": SPEC["components"],
        }
    ).validate(run)
    assert run["phase"] == "retrieval" and run["status"] == "waiting_user"
    results = run["steps"][0]["result_summary"]
    assert (results["candidate_count"], results["material_candidate_count"]) == (1, 3)
    indexed = {entry["config_id"]: entry for entry in results["sources"]}
    assert (indexed[ckan["id"]]["kind"], indexed[ckan["id"]]["count"]) == (
        "material",
        3,
    )
    assert indexed[ckan["id"]]["diagnostics"] == {"web_link": 1, "unsupported_format": 1}
    assert (indexed[failing["id"]]["status"], indexed[failing["id"]]["error"]) == (
        "failed",
        "PROVIDER_TIMEOUT",
    )
    before = candidate_list(c, url)
    assert not any(item.get("deduplication") for item in before)
    assert [item["kind"] for item in before] == ["paper"] + ["material"] * len(RESOURCES)
    assert all(item["source"]["search_term_id"] == term["id"] for item in before)
    assert before[1]["source"]["provider_config_ref"] == {"source": "user", "config_id": ckan["id"]}
    assert before[1]["source"]["url"] == RESOURCES[0]["url"]
    assert catalog[2]["requests"] == [
        ("/api/3/action/package_search", {"q": ["graph"], "rows": ["20"], "start": ["0"]}, None)
    ]

    path, proof = request_confirmation(run, url)
    stale = post(c, h, path, proof | {"candidate_revision": str(uuid4())}, str(uuid4()))
    assert stale.status_code == 412
    assert candidate_list(c, url) == before

    key = str(uuid4())
    confirmed = post(c, h, path, proof, key)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["data"]["run"]["phase"] == "screening"
    assert post(c, h, path, proof, key).json()["data"] == confirmed.json()["data"]
    assert post(c, h, path, proof, str(uuid4())).status_code == 409
    rows = candidate_list(c, url)
    assert {item["id"] for item in rows} == {item["id"] for item in before}
    assert rows[0]["deduplication"]["state"] == "distinct"
    materials = {item["external_id"]: item for item in rows[1:]}
    assert materials["guide"]["deduplication"]["state"] == "distinct"
    assert materials["mirror"]["deduplication"]["matched_candidate_id"] == materials["guide"]["id"]
    assert materials["missing-title"]["title_status"] == "needs_title"
    assert materials["landing"]["availability"] == "web_link"
    assert materials["table"]["availability"] == "unsupported_format"
    assert all(materials[k]["deduplication"] is None for k in ("missing-title", "landing", "table"))
    assert (
        stored(engine, url)["retrieval_confirmation"]["candidate_revision"]
        == proof["candidate_revision"]
    )
    with engine.connect() as conn:
        assert (
            conn.scalar(
                sa.select(heads.c.version_id).where(heads.c.project_id == UUID(root.split("/")[-1]))
            )
            is None
        )


def test_mr03_all_sources_failed_cannot_confirm(subject, catalog):
    c, h, root, app, engine, _ = subject
    body, term = setup(subject)
    source(c, h, catalog[0])
    catalog[2]["status"] = 429
    url = start(c, h, root, body)
    assert worker(app, catalog, Papers(failure=True)).run_once()
    run = c.get(url).json()["data"]
    assert run["phase"] == "retrieval" and run["status"] == "failed"
    assert run["waiting_items"] == [] and candidate_list(c, url) == []
    results = run["steps"][0]["result_summary"]["sources"]
    assert {(r["error"], r["term_id"], r["count"]) for r in results} == {
        ("PROVIDER_RATE_LIMITED", term["id"], 0),
        ("PROVIDER_TIMEOUT", term["id"], 0),
    }
    attempt = post(
        c,
        h,
        url + f"/waiting-items/{uuid4()}/confirm",
        {
            "expected_revision": str(uuid4()),
            "subject_revision": run["effective_input_revision"],
            "candidate_revision": str(uuid4()),
            "confirmation_token": "forged",
            "acknowledged_risk_ids": [],
        },
        str(uuid4()),
    )
    assert attempt.status_code == 409
    assert "retrieval_confirmation" not in stored(engine, url)


def test_mr01_mr04_source_disabled_before_freeze_and_archived_confirmation(subject, catalog):
    c, h, root, app, engine, _ = subject
    body, term = setup(subject)
    ckan = source(c, h, catalog[0])
    url = start(c, h, root, body)
    mutation = c.patch(
        "/api/v1/me/data-source-configs/" + ckan["id"],
        headers=h,
        json={
            "expected_revision": ckan["revision"],
            "enabled": False,
        },
    )
    assert mutation.status_code == 200, mutation.text
    assert worker(app, catalog).run_once()
    run = c.get(url).json()["data"]
    summary = run["steps"][0]["result_summary"]
    assert summary["material_candidate_count"] == 0 and not catalog[2]["requests"]
    rejected = summary["resolution"]["executable"][0]
    assert rejected["term_id"] == term["id"]
    assert rejected["rejected"][0]["reason_code"] == "CONFIG_SOURCE_DISABLED"
    proof_url, proof = request_confirmation(run, url)
    assert archive(c, h, root).status_code == 200
    assert post(c, h, proof_url, proof, str(uuid4())).status_code == 409
    payload = stored(engine, url)
    assert payload["status"] == "cancelled" and "retrieval_confirmation" not in payload


@pytest.mark.parametrize("delete_config", [False, True])
def test_mr01_only_source_unavailable_while_queued_retains_failed_resolution(
    subject, catalog, delete_config
):
    c, h, root, app, _, _ = subject
    body, _ = setup(subject)
    settings = source(c, h, catalog[0])
    term = post(
        c,
        h,
        root + "/construction-workspace/search-terms",
        {
            "query": "catalog only",
            "source_policy": {
                "mode": "selected",
                "source_refs": [
                    {"source": "user", "config_id": settings["id"]},
                ],
            },
        },
        str(uuid4()),
    ).json()["data"]
    term_url = root + "/construction-workspace/search-terms/" + term["id"] + "/confirm"
    assert (
        post(
            c,
            h,
            term_url,
            {
                "expected_revision": term["revision"],
                "confirmation_token": term["confirmations"][0]["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        ).status_code
        == 200
    )
    body["selected_terms"] = [{"term_id": term["id"], "confirmed_revision": term["revision"]}]
    url = start(c, h, root, body)
    config_url = "/api/v1/me/data-source-configs/" + settings["id"]
    if delete_config:
        response = c.delete(
            config_url,
            headers={**h, "Content-Type": "application/json"},
            params={"expected_revision": settings["revision"]},
        )
        assert response.status_code == 204, response.text
    else:
        response = c.patch(
            config_url,
            headers=h,
            json={
                "expected_revision": settings["revision"],
                "enabled": False,
            },
        )
        assert response.status_code == 200, response.text
    worker(app, catalog).run_once()
    run = c.get(url).json()["data"]
    assert run["status"] == "failed" and run["input_snapshot"] is None
    summary = run["steps"][0]["result_summary"]
    (failure,) = summary["resolution"]["failed"]
    (rejected,) = failure["resolution"]["rejected"]
    assert (failure["query"], failure["term_id"]) == ("catalog only", term["id"])
    if delete_config:
        assert rejected == {"reason_code": "CONFIG_CONNECTION_FAILED"}
        assert failure["source_refs"] == [{"source": "user", "config_id": settings["id"]}]
    else:
        assert rejected["config_id"] == settings["id"]
        assert rejected["reason_code"] == "CONFIG_SOURCE_DISABLED"
    assert run["waiting_items"] == [] and catalog[2]["requests"] == []


def test_mr01_system_catalog_preserves_source_reference_without_config_details(admin, db, catalog):
    a, ah, c, h, _, _ = admin
    root = "/api/v1/projects/" + create(c, h).json()["data"]["id"]
    app = c.app
    body, _ = setup((c, h, root, app, db[0], app.state.test_key))
    settings = create_system_source(
        a,
        ah,
        name="Internal admin label",
        provider="ckan",
        base_url=catalog[0],
    ).json()["data"]
    url = start(c, h, root, body)
    assert worker(app, catalog).run_once()
    response = c.get(url)
    summary = response.json()["data"]["steps"][0]["result_summary"]
    (catalog_result,) = (item for item in summary["sources"] if item["kind"] == "material")
    assert catalog_result["config_id"] == settings["id"] and catalog_result["source"] == "system"
    assert catalog_result["provider"] == "ckan"
    assert "Internal admin label" not in response.text
    assert "source_name" not in catalog_result
    assert "Internal admin label" not in c.get(url + "/candidates").text


def test_mr02_shared_run_budget_across_frozen_terms(subject, catalog):
    c, h, root, app, _, _ = subject
    body, first = setup(subject)
    source(c, h, catalog[0])
    second = add(c, h, root, query="second term", key=str(uuid4()))
    assert (
        post(
            c,
            h,
            root + "/construction-workspace/search-terms/" + second["id"] + "/confirm",
            {
                "expected_revision": second["revision"],
                "confirmation_token": second["confirmations"][0]["confirmation_token"],
                "acknowledged_risk_ids": [],
            },
            str(uuid4()),
        ).status_code
        == 200
    )
    body["selected_terms"].append(
        {"term_id": second["id"], "confirmed_revision": second["revision"]}
    )
    body["result_limit_per_source"] = 1
    url = start(c, h, root, body)
    assert worker(app, catalog).run_once()
    run = c.get(url).json()["data"]
    results = run["steps"][0]["result_summary"]["sources"]
    assert {(r["term_id"], r["count"], r["error"]) for r in results if r["kind"] == "material"} == {
        (first["id"], 1, None),
        (second["id"], 0, "budget_exhausted"),
    }
    assert len(catalog[2]["requests"]) == 1


def test_mr03_source_disabled_during_http_response_cannot_commit_its_leads(subject, catalog):
    c, h, root, app, engine, _ = subject
    body, term = setup(subject)
    settings = source(c, h, catalog[0])
    url = start(c, h, root, body)
    dispatch, release = Event(), Event()

    def pause_response():
        dispatch.set()
        assert release.wait(15)

    catalog[2]["before_response"] = pause_response
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(worker(app, catalog).run_once)
        try:
            assert dispatch.wait(15)
            response = c.patch(
                "/api/v1/me/data-source-configs/" + settings["id"],
                headers=h,
                json={"expected_revision": settings["revision"], "enabled": False},
            )
            assert response.status_code == 200, response.text
        finally:
            release.set()
        assert pending.result(timeout=20)
    run = c.get(url).json()["data"]
    result = next(
        row for row in run["steps"][0]["result_summary"]["sources"] if row["kind"] == "material"
    )
    assert (result["status"], result["error"], result["count"], result["term_id"]) == (
        "failed",
        "CONFIG_CONNECTION_FAILED",
        0,
        term["id"],
    )
    assert [item["kind"] for item in candidate_list(c, url)] == ["paper"]
    assert stored(engine, url)["retrieved_materials"] == []
    assert run["waiting_items"][0]["allowed_actions"] == ["confirm_retrieval"]


def test_mr04_existing_material_match_keeps_published_revision_and_provenance(
    subject, catalog, tmp_path
):
    from test_incremental_vector_view import EmptyGraph
    from test_ingestion_preview import FakePort
    from test_material_analysis import MANUAL, candidate, setup_txt
    from test_paper_analysis import manual
    from test_paper_processing import confirm

    from rpb.adapters.first_publication_worker import FirstPublicationWorker

    c, h, root, app, engine, _ = subject
    body, _ = setup(subject)
    store = app.state.run_store
    store.first_publication_enabled = True
    upload_run, _, _ = setup_txt(c, h, root, store, engine, body["model_selection"])
    assert confirm(c, h, upload_run)[0].status_code == 200
    assert manual(c, h, upload_run, MANUAL, candidate(c, upload_run)).status_code == 200
    for _ in range(2):
        result, *_ = confirm(c, h, upload_run)
        assert result.status_code == 200, result.text
    assert FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph()).run_once()
    published_run = c.get(upload_run).json()["data"]
    version = published_run["published_knowledge_version_id"]
    assert version and published_run["status"] == "succeeded"
    material_url = root + "/materials?knowledge_version_id=" + version
    original = c.get(material_url).json()["data"]["items"]
    (published,) = original

    source(c, h, catalog[0])
    catalog[2]["resources"] = [
        {"id": "published", "name": published["title"] + ".md", "url": "https://docs.example/m.md"},
        {"id": "different-format", "name": published["title"], "url": "https://docs.example/m.pdf"},
    ]
    url = start(c, h, root, body)
    assert worker(app, catalog).run_once()
    run = c.get(url).json()["data"]
    assert run["input_snapshot"]["base_knowledge_version_id"] == version
    path, payload = request_confirmation(run, url)
    assert post(c, h, path, payload, str(uuid4())).status_code == 200
    decisions = {
        item["external_id"]: item["deduplication"]
        for item in candidate_list(c, url)
        if item["kind"] == "material"
    }
    assert decisions["published"]["matched_project_asset_id"] == published["id"]
    assert decisions["published"]["state"] == "match_existing"
    assert decisions["different-format"]["state"] == "distinct"
    assert c.get(material_url).json()["data"]["items"] == original
    assert c.get(root).json()["data"]["default_knowledge_version_id"] == version


def test_mr05_browser_mixed_results_jump_show_failure_then_confirm(monkeypatch, request, catalog):
    page, region, app, c, headers, root = configured_browser(monkeypatch, request)
    source(c, headers, catalog[0])
    source(c, headers, "https://api.openalex.org", "openalex")
    region.get_by_label("graph", exact=True).check()
    region.get_by_role("button", name="启动检索", exact=True).click()
    expect(region.get_by_role("heading", name="排队中", exact=True)).to_be_visible()
    assert worker(app, catalog).run_once()
    region.get_by_role("button", name="刷新本次结果", exact=True).click()
    sidebar = region.get_by_role("complementary", name="检索结果摘要")
    expect(sidebar.get_by_text("候选论文：1")).to_be_visible()
    expect(sidebar.get_by_text("候选资料：3")).to_be_visible()
    expect(sidebar.get_by_text("部分来源未完成，可继续核对成功结果。")).to_be_visible()
    expect(
        sidebar.get_by_text("检索词 graph：0 条论文 · 失败 · PROVIDER_TIMEOUT", exact=False)
    ).to_be_visible()
    for name, label in (("候选资料", "资料检索结果"), ("候选论文", "论文检索结果")):
        link = sidebar.get_by_role("link", name=name, exact=True)
        link.click()
        assert page.evaluate("location.hash") == link.get_attribute("href")
        expect(region.get_by_role("region", name=label, exact=True)).to_be_visible()
    materials = region.get_by_role("region", name="资料检索结果", exact=True)
    expect(materials.get_by_text("标题待补充", exact=True)).to_be_visible()
    expect(materials.get_by_text("独立资料", exact=False)).to_have_count(0)
    assert sidebar.bounding_box()["x"] > materials.bounding_box()["x"]
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    region.get_by_role("button", name="确认检索并去重", exact=True).click()
    expect(region.get_by_role("heading", name="去重结果待核对", exact=True)).to_be_visible()
    expect(materials.get_by_text("重复资料来源", exact=False)).to_be_visible()
    expect(materials.get_by_text("标题待补充", exact=True)).to_be_visible()
    selected = materials.get_by_role("listitem").filter(has_text="Field guide.pdf")
    selected.get_by_role("button", name="接收检索资料", exact=True).click()
    expect(selected.get_by_text("正在获取和准备资料", exact=True)).to_be_visible()
    page.close()
