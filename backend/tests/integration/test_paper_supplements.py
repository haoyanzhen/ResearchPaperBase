# ruff: noqa: F811
"""FR-023–025. Use committed isolated storage, real PDFs, and controlled providers."""

import io
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from uuid import uuid4

import pytest
from playwright.sync_api import expect
from pypdf import PdfReader, PdfWriter
from test_browser_business import browser_app  # noqa: F401
from test_browser_runs import configured_browser
from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_paper_analysis import Generated, generate, manual
from test_paper_deduplication import candidates
from test_paper_processing import confirm, pdf
from test_paper_screening import classify, edit
from test_project_commands import signed_in
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters import first_publication_worker
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.llm_provider import HTTPProvider, ProviderFailure
from rpb.adapters.paper_analysis_worker import AnalysisWorker
from rpb.adapters.paper_processing import ProcessingWorker
from rpb.adapters.pdf_processing import PDFProvider
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import prepare_one

TITLE = "Measured evidence about cooling"
ABSTRACT = "Cooling measurements show stable results in the tested range."


def document(title=None, full=False):
    writer = PdfWriter()
    if full:
        writer.append(PdfReader(io.BytesIO(pdf())))
    else:
        writer.add_blank_page(110, 110)
    if title:
        writer.add_metadata({"/Title": title, "/Author": "Test Author"})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def read(c, path):
    response = c.get(path)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def submit(c, h, path, source, value, key=None):
    return post(
        c,
        h,
        path,
        {
            "kind": "paper",
            "source": {"type": source, "value": value},
        },
        key or str(uuid4()),
    )


def upload(c, h, path, raw, filename="document.pdf"):
    return c.post(
        path + "/upload",
        headers=h | {"Idempotency-Key": str(uuid4())},
        data={"kind": "paper"},
        files={"file": (filename, raw, "application/pdf")},
    )


def confirm_metadata(c, h, path, item):
    return post(
        c,
        h,
        path + "/" + item["id"] + "/confirm",
        {
            "expected_revision": item["revision"],
            "confirmation_token": item["confirmations"][0]["confirmation_token"],
            "acknowledged_risk_ids": [],
        },
        str(uuid4()),
    )


def prepared_upload(c, h, path, engine, raw):
    response = upload(c, h, path, raw)
    assert response.status_code == 202, response.text
    item = response.json()["data"]["supplement"]
    assert prepare_one(engine)
    return read(c, path + "/" + item["id"])


class Providers:
    def __init__(self, abstract=ABSTRACT):
        self.abstract = abstract
        self.calls = []

    def request(
        self,
        base,
        path,
        secret,
        protocol,
        api_version,
        payload,
        timeout,
        authorize,
        response_format="json",
    ):
        with authorize():
            assert not secret and payload is None
            self.calls.append((base, path, response_format))
        if base == "https://api.crossref.org":
            return {
                "message": {
                    "DOI": "10.1234/cooling",
                    "title": [TITLE],
                    "author": [{"given": "Test", "family": "Author"}],
                    "published": {"date-parts": [[2024]]},
                    "abstract": self.abstract,
                    "link": [
                        {
                            "URL": "https://publisher.example/paper.pdf",
                            "content-type": "application/pdf",
                        }
                    ],
                }
            }
        if base == "https://export.arxiv.org/api":
            return b"""<feed xmlns="http://www.w3.org/2005/Atom"
                xmlns:o="http://a9.com/-/spec/opensearch/1.1/">
                <o:totalResults>1</o:totalResults><entry><id>https://arxiv.org/abs/2410.01234v2</id>
                <title>Measured evidence about cooling</title>
                <published>2024-10-01T00:00:00Z</published>
                <author><name>Test Author</name></author><summary>arXiv abstract</summary>
                </entry></feed>"""
        if base == "https://publisher.example" and response_format == "pdf":
            return document(TITLE, full=True)
        if base == "https://publisher.example" and response_format == "citation_html":
            return b"""<meta name="citation_title" content="Measured evidence about cooling">
                <meta name="citation_author" content="Test Author">
                <meta name="citation_pdf_url" content="/paper.pdf">"""
        raise AssertionError((base, path, protocol))


@pytest.mark.parametrize(
    ("kind", "value", "profile"),
    [
        ("doi", "https://doi.org/10.1234/COOLING", "json"),
        ("arxiv_id", "arXiv:2410.01234", "xml"),
        ("url", "https://publisher.example/article", "citation_html"),
        ("url", "https://publisher.example/paper.pdf", "pdf"),
    ],
)
def test_paper_supplement_identifier_entry(subject, monkeypatch, kind, value, profile):
    c, h, root, _, engine, _ = subject
    service = Providers()
    monkeypatch.setattr(HTTPProvider, "request", service.request)
    path = root + "/construction-workspace/supplements"
    key = str(uuid4())
    response = submit(c, h, path, kind, value, key)
    assert response.status_code == 202, response.text
    result = response.json()["data"]
    assert submit(c, h, path, kind, value, key).json()["data"] == result
    assert response.headers["location"] == result["task"]["status_url"]
    assert result["supplement"]["confirmation_status"] == "unconfirmed"
    assert not service.calls
    assert prepare_one(engine)
    assert service.calls[0][2] == profile
    assert read(c, response.headers["location"])["execution_status"] == "succeeded"
    item = read(c, path + "/" + result["supplement"]["id"])
    assert item["metadata"]["title"] == TITLE and item["metadata"]["authors"] == ["Test Author"]
    assert item["metadata_candidates"][0]["extraction_source"] == "provider"
    assert item["metadata_candidates"][0]["requires_confirmation"]
    assert item["inclusion_status"] == "pending"
    assert confirm_metadata(c, h, path, item).status_code == 200
    assert read(c, root)["default_knowledge_version_id"] is None
    assert read(c, path + "?kind=material")["items"] == []
    other, _ = signed_in(engine, "Other")
    assert other.get(path + "/" + item["id"]).status_code == 404


def test_paper_supplement_preparation_deduplicates_workers_and_rechecks_authority(
    subject, monkeypatch
):
    c, h, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"
    started, resume = Event(), Event()
    service = Providers()

    def delayed(_http, base, endpoint, secret, protocol, version, body, timeout, permit):
        response = service.request(base, endpoint, secret, protocol, version, body, timeout, permit)
        started.set()
        assert resume.wait(10)
        return response

    monkeypatch.setattr(HTTPProvider, "request", delayed)
    reply = submit(c, h, path, "doi", "10.1234/cooling")
    assert reply.status_code == 202, reply.text
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(prepare_one, engine)
        try:
            assert started.wait(10)
            assert not prepare_one(engine)
            project = read(c, root)
            proof = post(
                c,
                h,
                root + "/action-preview",
                {
                    "expected_revision": project["revision"],
                    "action": "archive",
                },
                str(uuid4()),
            ).json()["data"]
            archived = post(
                c,
                h,
                root + "/archive",
                {
                    "expected_revision": project["revision"],
                    "confirmation_token": proof["confirmation_token"],
                    "acknowledged_risk_ids": [r["id"] for r in proof["risks"]],
                },
                str(uuid4()),
            )
            assert archived.status_code == 200, archived.text
        finally:
            resume.set()
        assert future.result(timeout=10)
    assert len(service.calls) == 1
    task = read(c, reply.headers["location"])
    assert task["execution_status"] == "cancelled" and not task["result_refs"]
    item = read(c, path + "/" + reply.json()["data"]["supplement"]["id"])
    assert item["resolution_status"] == "failed" and item["confirmation_status"] == "unconfirmed"
    assert (
        item["metadata"] is None and item["preparation_notices"][0]["reason"] == "execution_revoked"
    )
    assert not read(c, root)["default_knowledge_version_id"]


def test_paper_supplement_url_metadata_conflict_requires_source_choice(subject, monkeypatch):
    c, h, root, _, engine, _ = subject
    service = Providers()

    def mismatched(
        _http, base, path, secret, protocol, version, body, timeout, permit, response_format="json"
    ):
        if response_format == "citation_html":
            with permit():
                return b'<meta name="citation_title" content="Different paper">\n' + (
                    b'<meta name="citation_doi" content="10.1234/cooling">'
                )
        return service.request(base, path, secret, protocol, version, body, timeout, permit)

    monkeypatch.setattr(HTTPProvider, "request", mismatched)
    path = root + "/construction-workspace/supplements"
    reply = submit(c, h, path, "url", "https://publisher.example/article")
    item = reply.json()["data"]["supplement"]
    assert prepare_one(engine)
    path += "/" + item["id"]
    draft = read(c, path)
    assert draft["resolution_status"] == "ambiguous"
    assert not draft["confirmations"]
    page, doi = draft["metadata_candidates"]
    assert page["metadata"]["title"] == "Different paper"
    assert page["metadata"]["abstract"] is None and page["metadata"]["doi"] is None
    assert doi["metadata"]["title"] == TITLE and doi["metadata"]["abstract"] == ABSTRACT
    assert "doi.org" in doi["assessment"]["evidence"][0]["source"]["url"]
    correction = {"expected_revision": draft["revision"], "title": "Different paper"}
    assert c.patch(path, json=correction, headers=h).status_code == 409
    selection = {"expected_revision": draft["revision"], "selected_candidate_id": doi["id"]}
    selected = c.patch(path, json=selection, headers=h)
    assert selected.status_code == 200, selected.text
    item = selected.json()["data"]
    assert item["metadata"] == doi["metadata"] and item["confirmations"]
    assert item["source"]["url"] == "https://doi.org/10.1234/cooling"
    assert item["submitted_source"]["value"] == "https://publisher.example/article"


def test_paper_supplement_file_validation_and_local_draft(subject, monkeypatch):
    c, h, root, _, engine, _ = subject
    path = root + "/construction-workspace/supplements"
    service = Providers()
    monkeypatch.setattr(HTTPProvider, "request", service.request)
    assert upload(c, h, path, b"plain", "notes.txt").status_code == 415
    assert upload(c, h, path, b"%PDF-corrupt").status_code == 422
    assert upload(c, h, path, b"%PDF-corrupt\n%%EOF" + b"x" * (50 * 1024 * 1024)).status_code == 413
    assert read(c, path + "?kind=paper")["items"] == []
    broken = prepared_upload(c, h, path, engine, b"%PDF-1.4\nmore corrupt bytes\n%%EOF")
    assert broken["error"]["code"] == "VALIDATION_FILE_UNREADABLE"
    assert not broken["confirmations"]
    missing = prepared_upload(c, h, path, engine, document())
    assert missing["metadata"]["title"] is None and not missing["confirmations"]
    assert "title" in missing["metadata_candidates"][0]["assessment"]["missing_fields"]
    missing_url = path + "/" + missing["id"]
    patched = c.patch(
        missing_url,
        headers=h,
        json={
            "expected_revision": missing["revision"],
            "metadata": {"title": TITLE},
        },
    )
    assert patched.status_code == 200, patched.text
    corrected = patched.json()["data"]
    assert confirm_metadata(c, h, path, corrected).status_code == 200
    valid = prepared_upload(c, h, path, engine, document(TITLE, full=True))
    assert valid["metadata"]["title"] == TITLE and valid["metadata"]["authors"] == ["Test Author"]
    assert (
        valid["metadata_candidates"][0]["assessment"]["evidence"][0]["document_asset_id"]
        == valid["document_refs"][0]
    )
    assert not service.calls
    assert submit(c, h, path, "doi", "unusable").status_code == 422
    assert submit(c, h, path, "url", "file:///paper.pdf").status_code == 422
    assert (
        submit(c, h, path, "url", "https://user:secret@publisher.example/paper").status_code == 422
    )


def start(c, h, root, app, supplement, selection):
    response = post(
        c,
        h,
        root + "/construction-runs",
        {
            "mode": "revision_only",
            "supplement_ids": [supplement["id"]],
            "model_selection": selection,
        },
        str(uuid4()),
    )
    assert response.status_code == 202, response.text
    assert RunWorker(app.state.run_store, None).run_once()
    path = root + "/construction-runs/" + response.json()["data"]["run"]["id"]
    assert read(c, path)["input_snapshot"]["mode"] == "revision_only"
    assert read(c, path)["phase"] == "screening"
    return path


class MissingPDF(PDFProvider):
    def download(self, link, authorize):
        with authorize():
            raise ProviderFailure("CONFIG_CONNECTION_FAILED")


def ingest(c, h, path):
    preview = read(c, path + "/ingestion-preview")
    wait = preview["waiting_item"]
    proof = wait["confirmation"]
    assert proof and not proof["blocked_reasons"]
    response = post(
        c,
        h,
        path + "/waiting-items/" + wait["id"] + "/confirm",
        {
            "expected_revision": wait["revision"],
            "subject_revision": proof["subject_revision"],
            "candidate_revision": proof["candidate_revision"],
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": [risk["id"] for risk in preview["risks"]],
        },
        str(uuid4()),
    )
    assert response.status_code == 200, response.text
    return preview


def test_paper_supplement_retry_replace_publish_and_preserve_previous_version(
    subject, monkeypatch, tmp_path
):
    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    service = Providers()
    monkeypatch.setattr(HTTPProvider, "request", service.request)
    path = root + "/construction-workspace/supplements"
    topic = read(c, root + "/construction-workspace")["topic_source"]["source_id"]
    classify(c, h, root, topic)
    store = app.state.run_store
    store.first_publication_enabled = True
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())

    def fail_publication(*args):
        raise AssertionError(f"Publication could not finish: {args[-1]!r}") from args[-1]

    monkeypatch.setattr(first_publication_worker, "record_failure", fail_publication)

    source = submit(c, h, path, "doi", "10.1234/cooling").json()["data"]["supplement"]
    assert prepare_one(engine)
    source = read(c, path + "/" + source["id"])
    assert confirm_metadata(c, h, path, source).status_code == 200
    run = start(c, h, root, app, source, config["model_selection"])
    original = candidates(c, run)[0]
    assert original["deduplication"]["state"] == "distinct"
    assert edit(c, h, run, original, valid=True).status_code == 200
    assert confirm(c, h, run)[0].status_code == 200
    worker = ProcessingWorker(store, MissingPDF())
    assert worker.run_once()
    old = candidates(c, run)[0]
    assert old["processing"]["text_source_kind"] == "abstract_fallback"
    assert old["processing"]["text_preview"] == ABSTRACT
    assert old["processing"]["source_attempts"][0]["state"] == "selected_abstract"

    retry_url = run + "/candidates/" + old["id"] + "/retry-processing"
    retry_key = str(uuid4())
    command = {"expected_revision": old["revision"]}
    result = post(c, h, retry_url, command, retry_key)
    assert result.status_code == 200, result.text
    assert post(c, h, retry_url, command, retry_key).json()["data"] == result.json()["data"]
    assert worker.run_once()
    processed = candidates(c, run)[0]
    assert (
        processed["processing"]["basis"]["processing_revision"]
        != old["processing"]["basis"]["processing_revision"]
    )
    assert confirm(c, h, run)[0].status_code == 200
    classify(c, h, root, old["id"])
    gen = generate(c, h, run)
    assert gen.status_code == 202, gen.text
    generated = Generated()
    assert AnalysisWorker(store, generated).run_once()
    assert generated.calls[0]["text_source_kind"] == "abstract_fallback"
    assert confirm(c, h, run)[0].status_code == 200
    assert ingest(c, h, run)["degraded"]
    assert publisher.run_once()
    first = read(c, root)["default_knowledge_version_id"]
    assert first, read(c, run)
    (first_paper,) = read(c, root + "/papers?knowledge_version_id=" + first)["items"]
    assert first_paper["processing"]["text_source_kind"] == "abstract_fallback"
    assert read(c, path + "/" + source["id"])["inclusion_status"] == "published"

    # Start a second run with a new title and no text on its first PDF.
    second_title = "Supplementary cooling under variable pressure"
    bad = prepared_upload(c, h, path, engine, document(second_title))
    assert confirm_metadata(c, h, path, bad).status_code == 200
    second_run = start(c, h, root, app, bad, config["model_selection"])
    second = candidates(c, second_run)[0]
    assert edit(c, h, second_run, second, valid=True).status_code == 200
    assert confirm(c, h, second_run)[0].status_code == 200
    assert worker.run_once()
    failed = candidates(c, second_run)[0]
    assert failed["processing"]["status"] == "failed"
    assert failed["processing"]["basis"]["text_revision_id"] is None
    assert read(c, second_run)["waiting_items"][0]["confirmation"] is None
    (failed_file,) = failed["document_refs"]
    access = second_run + "/candidates/" + failed["id"] + "/files/" + failed_file + "/download"
    assert c.get(access).content == document(second_title)

    wrong = prepared_upload(c, h, path, engine, document("Unrelated manuscript", full=True))
    wrong = confirm_metadata(c, h, path, wrong).json()["data"]
    correct = prepared_upload(c, h, path, engine, document(second_title, full=True))
    url = second_run + "/candidates/" + failed["id"] + "/replace-source"
    body = {
        "expected_revision": failed["revision"],
        "supplement_id": correct["id"],
        "supplement_confirmed_revision": str(uuid4()),
    }
    assert post(c, h, url, body, str(uuid4())).status_code == 409
    assert (
        post(
            c,
            h,
            url,
            body
            | {
                "supplement_id": wrong["id"],
                "supplement_confirmed_revision": wrong["confirmed_revision"],
            },
            str(uuid4()),
        ).status_code
        == 409
    )
    correct = confirm_metadata(c, h, path, correct).json()["data"]
    assert post(c, h, url, body, str(uuid4())).status_code == 412
    response = post(
        c,
        h,
        url,
        body | {"supplement_confirmed_revision": correct["confirmed_revision"]},
        str(uuid4()),
    )
    assert response.status_code == 200, response.text
    assert candidates(c, second_run)[0]["processing_stale"]
    assert read(c, path + "/" + correct["id"])["inclusion_status"] == "processing"
    assert confirm(c, h, second_run)[0].status_code == 200
    assert worker.run_once()
    repaired = candidates(c, second_run)[0]
    assert repaired["processing"]["text_source_kind"] == "full_text"
    assert repaired["processing"]["selected_source_id"] == correct["id"]
    assert repaired["processing"]["basis"]["confirmed_revision"] is None
    assert repaired["processing_history"][0]["status"] == "failed"
    assert c.get(access).content == document(second_title)
    assert read(c, root)["default_knowledge_version_id"] == first
    assert confirm(c, h, second_run)[0].status_code == 200
    classify(c, h, root, correct["id"])
    classify(c, h, root, repaired["id"])
    classify(c, h, root, repaired["processing"]["basis"]["document_asset_id"])
    assert generate(c, h, second_run).status_code == 202
    assert AnalysisWorker(store, generated).run_once()
    assert generated.calls[-1]["text_source_kind"] == "full_text"
    assert manual(c, h, second_run).status_code == 200
    assert confirm(c, h, second_run)[0].status_code == 200
    assert not ingest(c, h, second_run)["degraded"]
    assert publisher.run_once()
    version = read(c, root)["default_knowledge_version_id"]
    assert version != first, read(c, second_run)
    results = read(c, root + "/papers?knowledge_version_id=" + version)["items"]
    assert {p["title"]: p["processing"]["text_source_kind"] for p in results} == {
        TITLE: "abstract_fallback",
        second_title: "full_text",
    }
    assert read(c, root + "/papers?knowledge_version_id=" + first)["items"] == [first_paper]
    assert read(c, path + "/" + correct["id"])["inclusion_status"] == "published"
    assert post(c, h, url, body, str(uuid4())).status_code == 409

    duplicate = prepared_upload(c, h, path, engine, document(second_title, full=True))
    assert confirm_metadata(c, h, path, duplicate).status_code == 200
    duplicate_run = start(c, h, root, app, duplicate, config["model_selection"])
    assert candidates(c, duplicate_run)[0]["deduplication"]["state"] == "match_existing"
    assert read(c, duplicate_run)["waiting_items"][0]["confirmation"] is None
    assert read(c, root)["default_knowledge_version_id"] == version


def test_paper_supplement_replacing_summary_keeps_human_analysis(subject, monkeypatch):
    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    monkeypatch.setattr(HTTPProvider, "request", Providers().request)
    path = root + "/construction-workspace/supplements"
    source = submit(c, h, path, "doi", "10.1234/cooling").json()["data"]["supplement"]
    assert prepare_one(engine)
    assert confirm_metadata(c, h, path, read(c, path + "/" + source["id"])).status_code == 200
    run = start(c, h, root, app, source, config["model_selection"])
    assert edit(c, h, run, candidates(c, run)[0], valid=True).status_code == 200
    assert confirm(c, h, run)[0].status_code == 200
    worker = ProcessingWorker(app.state.run_store, MissingPDF())
    assert worker.run_once()
    assert confirm(c, h, run)[0].status_code == 200
    assert manual(c, h, run).status_code == 200
    (old,) = candidates(c, run)
    before = old["analysis"]
    replacement = prepared_upload(c, h, path, engine, document(TITLE, full=True))
    replacement = confirm_metadata(c, h, path, replacement).json()["data"]
    replace_path = run + "/candidates/" + old["id"] + "/replace-source"
    payload = {
        "expected_revision": old["revision"],
        "supplement_id": replacement["id"],
        "supplement_confirmed_revision": replacement["confirmed_revision"],
    }
    reply = post(c, h, replace_path, payload, str(uuid4()))
    assert reply.status_code == 200, reply.text
    for item in (reply.json()["data"], candidates(c, run)[0]):
        assert not item["analysis_current"] and item["analysis"] is None
        assert item["retained_analysis"] == before
        assert item["analysis_basis"] is None
    assert confirm(c, h, run)[0].status_code == 200
    assert worker.run_once()
    assert confirm(c, h, run)[0].status_code == 200
    (item,) = candidates(c, run)
    assert item["retained_analysis"] == before and not item["analysis_current"]
    audit = read(c, root + "/construction-workspace")["topic_source"]
    for identity in (
        audit["source_id"],
        replacement["id"],
        item["processing"]["basis"]["document_asset_id"],
    ):
        classify(c, h, root, identity)
    assert generate(c, h, run).status_code == 409


@pytest.mark.parametrize("with_abstract", [False, True])
def test_paper_supplement_recovery_in_browser(monkeypatch, request, with_abstract):
    page, region, app, _, _, _ = configured_browser(monkeypatch, request)
    page.wait_for_load_state("networkidle")
    engine = app.state.run_store.account.engine
    supplements = page.get_by_role("region", name="单篇论文补充", exact=True)
    supplements.get_by_label("补充方式").select_option("pdf")

    def add(raw, name, *, abstract=None):
        supplements.get_by_label("PDF 文件").set_input_files(
            {
                "name": name,
                "mimeType": "application/pdf",
                "buffer": raw,
            }
        )
        supplements.get_by_role("button", name="提交论文补充").click()
        expect(
            supplements.get_by_role("heading", name="未命名论文 · 正在准备元数据")
        ).to_be_visible()
        assert prepare_one(engine)
        supplements.get_by_role("button", name="刷新论文补充").click()
        expect(supplements.get_by_label("论文标题", exact=True)).to_have_value(TITLE)
        if abstract:
            supplements.get_by_label("论文摘要", exact=True).fill(abstract)
            supplements.get_by_role("button", name="保存论文元数据").click()
            expect(supplements.get_by_role("button", name="确认论文元数据")).to_be_enabled()
        supplements.get_by_role("button", name="确认论文元数据").click()
        expect(supplements.get_by_role("heading", name=TITLE + " · 待纳入构建")).to_be_visible()

    add(document(TITLE), "blank.pdf", abstract=ABSTRACT if with_abstract else None)
    region.get_by_role("button", name="加载可选论文").click()
    region.get_by_label("待纳入论文").select_option(label=TITLE)
    region.get_by_role("button", name="启动补充论文构建").click()
    expect(region.get_by_role("heading", name="排队中", exact=True)).to_be_visible()
    assert RunWorker(app.state.run_store, None).run_once()
    region.get_by_role("button", name="刷新本次结果", exact=True).click()
    region.get_by_label("有效性", exact=True).select_option("true")
    region.get_by_label("判断理由").fill("合成论文用于验证")
    region.get_by_role("button", name="保存人工评分").click()
    region.get_by_role("button", name="确认筛选并下载解析").click()
    expect(region.get_by_role("heading", name="正在下载解析")).to_be_visible()
    worker = ProcessingWorker(app.state.run_store, MissingPDF())
    assert worker.run_once()
    region.get_by_role("button", name="刷新本次结果", exact=True).click()
    sidebar = region.get_by_role("complementary", name="处理与分析侧栏")
    if with_abstract:
        expect(sidebar.get_by_text("摘要降级 1", exact=False)).to_be_visible()
        region.get_by_role("button", name="确认处理结果").click()
        expect(region.get_by_text("本轮分析依据为论文摘要。", exact=False)).to_be_visible()
    else:
        expect(sidebar.get_by_text("失败 1", exact=False)).to_be_visible()
        expect(region.get_by_role("button", name="确认处理结果")).to_have_count(0)
    add(document(TITLE, full=True), "replacement.pdf")
    region.get_by_role("button", name="加载已确认的 PDF").click()
    region.get_by_label("替换 PDF", exact=True).select_option(index=1)
    region.get_by_role("button", name=f"为「{TITLE}」替换 PDF").click()
    region.get_by_role("button", name="确认替换并重新处理").click()
    expect(region.get_by_role("heading", name="正在下载解析")).to_be_visible()
    assert worker.run_once()
    region.get_by_role("button", name="刷新本次结果", exact=True).click()
    expect(sidebar.get_by_text("全文 1", exact=False)).to_be_visible()
    region.get_by_role("button", name="确认处理结果").click()
    expect(sidebar.get_by_role("heading", name="论文分析")).to_be_visible()
    expect(region.get_by_text("Real pipeline paper text", exact=False)).to_have_count(1)
    page.close()
