"""FR-025: real TXT inputs, durable analysis, and explicit human adoption."""

import json
from copy import deepcopy
from html import escape
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from jsonschema import Draft202012Validator, FormatChecker
from playwright.sync_api import expect
from test_account_auth import SPEC
from test_browser_business import browser_app as browser_app
from test_browser_runs import configured_browser
from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_paper_analysis import generate, manual
from test_paper_processing import confirm
from test_paper_screening import classify
from test_pdf_material import material_pdf_file
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.paper_analysis_worker import AnalysisWorker
from rpb.adapters.run_tables import runs
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.txt_supplements import prepare_one, uploads

TEXT = "材料记录确认试样在低温下保持稳定。"
DRAFT = {
    "important_summary": "试样在低温下保持稳定",
    "relevance_points": ["低温实验"],
    "tags": ["观测"],
}
MANUAL = {"important_summary": "人工独立复核", "relevance_points": ["试样"], "tags": ["人工"]}


class Model:
    def __init__(self, result=None, hook=None):
        self.result = DRAFT if result is None else result
        self.hook = hook
        self.calls = []

    def generate(self, config, model, secret, inputs, authorize):
        with authorize():
            self.calls.append(deepcopy(inputs))
        if self.hook:
            self.hook()
        return deepcopy(self.result)


def confirmed_material(
    c,
    h,
    root,
    engine,
    *,
    extension="txt",
    text=TEXT,
    raw=None,
    classify_topic=True,
    title="低温资料",
):
    h["X-CSRF-Token"] = c.get("/api/v1/auth/csrf").json()["data"]["csrf_token"]
    cw = root + "/construction-workspace"
    if raw is None:
        raw = (
            material_pdf_file(None, text) if extension == "pdf" else b"\xef\xbb\xbf" + text.encode()
        )
    supplement = c.post(
        cw + "/supplements/upload",
        headers=h | {"Idempotency-Key": str(uuid4())},
        data={"kind": "material", "title": title},
        files={"file": (f"notes.{extension}", raw)},
    ).json()["data"]["supplement"]
    source = supplement["document_refs"][0]
    classify(c, h, root, source)
    if classify_topic:
        topic = c.get(cw).json()["data"]["topic_source"]["source_id"]
        classify(c, h, root, topic)
    assert prepare_one(engine)
    url = cw + "/supplements/" + supplement["id"]
    item = c.get(url).json()["data"]
    confirmed = post(
        c,
        h,
        url + "/confirm",
        {
            "expected_revision": item["revision"],
            "confirmation_token": item["confirmations"][0]["confirmation_token"],
            "acknowledged_risk_ids": [],
        },
        str(uuid4()),
    )
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()["data"], source


def setup_txt(
    c,
    h,
    root,
    store,
    engine,
    model,
    *,
    extension="txt",
    text=TEXT,
    raw=None,
    classify_topic=True,
    title="低温资料",
    graph_mode=None,
):
    item, source = confirmed_material(
        c,
        h,
        root,
        engine,
        extension=extension,
        text=text,
        raw=raw,
        classify_topic=classify_topic,
        title=title,
    )
    url = root + "/construction-runs"
    queued = post(
        c,
        h,
        url,
        {
            "mode": "revision_only",
            "supplement_ids": [item["id"]],
            "model_selection": model,
            **({"graph_mode": graph_mode} if graph_mode else {}),
        },
        str(uuid4()),
    )
    assert queued.status_code == 202, queued.text
    run = queued.json()["data"]["run"]
    assert RunWorker(store, object()).run_once()
    return url + "/" + run["id"], source, item["id"]


def view(c, url):
    return c.get(url).json()["data"]


def candidate(c, url):
    (item,) = view(c, url)["material_candidates"]
    return item


def preview(c, h, url, item):
    result = post(
        c,
        h,
        url + "/candidates/" + item["id"] + "/analysis/action-preview",
        {
            "expected_revision": item["revision"],
            "action": "generate",
        },
        str(uuid4()),
    )
    assert result.status_code == 200, result.text
    return result.json()["data"]


def make_private(c, h, root, source):
    path = root + "/material-sources/" + source + "/classification"
    current = view(c, path)
    response = post(
        c,
        h,
        path + "/correct",
        {
            "expected_revision": current["revision"],
            "content_revision": current["source"]["content_revision"],
            "classification": "private",
            "basis": "本次复核撤回公开分类",
            "explicit_confirmation": True,
        },
        str(uuid4()),
    )
    assert response.status_code == 200, response.text


@pytest.mark.parametrize(
    ("extension", "case"),
    [
        ("txt", "malformed"),
        ("txt", "cancelled"),
        ("txt", "revoked"),
        ("txt", "tampered"),
        ("txt", "late_policy"),
        ("pdf", "cancelled"),
        ("pdf", "late_policy"),
    ],
)
def test_material_analysis_preserves_human_content(subject, extension, case):  # noqa: F811
    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    url, source, supplement = setup_txt(
        c,
        h,
        root,
        app.state.run_store,
        engine,
        config["model_selection"],
        extension=extension,
        text="Calibration record." if extension == "pdf" else TEXT,
    )
    before = candidate(c, url)
    assert generate(c, h, url, before).status_code == 409
    assert confirm(c, h, url)[0].status_code == 200
    assert manual(c, h, url, MANUAL, candidate(c, url)).status_code == 200
    saved = candidate(c, url)
    assert saved["analysis_state"] == "manual_edit"
    assert generate(c, h, url, saved).status_code == 409
    proof = preview(c, h, url, saved)
    assert [risk["id"] for risk in proof["risks"]] == ["replace_analysis"]
    accepted = generate(c, h, url, saved, proof)
    assert accepted.status_code == 202, accepted.text
    assert manual(c, h, url, DRAFT, saved).status_code == 409
    wait = view(c, url)["waiting_items"][0]
    assert wait["confirmation"] is None

    def after_dispatch():
        if case == "cancelled":
            active = view(c, url)
            result = post(
                c,
                h,
                url + "/cancel",
                {
                    "expected_revision": active["revision"],
                    "attempt_id": active["task"]["attempt_id"],
                },
                str(uuid4()),
            )
            assert result.status_code == 200
        if case == "late_policy":
            make_private(c, h, root, source)

    if case == "revoked":
        make_private(c, h, root, source)
    if case == "tampered":
        with engine.begin() as conn:
            conn.execute(
                uploads.update().where(uploads.c.id == UUID(supplement)).values(content=b"other")
            )

    model = Model(
        {"important_summary": "缺少相关性要点"} if case == "malformed" else DRAFT, after_dispatch
    )
    worker = AnalysisWorker(app.state.run_store, model)
    worker.run_once()
    assert not worker.run_once()
    result = candidate(c, url)
    assert result["analysis"] == MANUAL
    assert result["analysis_basis"] == saved["analysis_basis"]
    assert view(c, root)["default_knowledge_version_id"] is None
    task = view(c, accepted.json()["data"]["status_url"])
    assert task["execution_status"] == ("cancelled" if case == "cancelled" else "failed")
    assert len(model.calls) == (0 if case in {"revoked", "tampered"} else 1)
    if case == "malformed":
        assert task["error"]["code"] == "PROVIDER_FAILED"
        assert result["analysis_error"] == "PROVIDER_RESPONSE_INVALID"
        retry = generate(c, h, url, result, preview(c, h, url, result))
        assert retry.status_code == 202
        assert AnalysisWorker(app.state.run_store, Model()).run_once()
        assert candidate(c, url)["analysis_state"] == "agent_draft"


@pytest.mark.parametrize("stage", ["analysis", "publication"])
def test_pdf_material_rejects_changed_prepared_pages(subject, tmp_path, stage):  # noqa: F811
    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    store = app.state.run_store
    url, _, supplement = setup_txt(
        c,
        h,
        root,
        store,
        engine,
        config["model_selection"],
        extension="pdf",
        text="Calibration record.",
    )
    assert confirm(c, h, url)[0].status_code == 200
    if stage == "analysis":
        accepted = generate(c, h, url, candidate(c, url))
        assert accepted.status_code == 202, accepted.text
    else:
        store.first_publication_enabled = True
        assert manual(c, h, url, MANUAL, candidate(c, url)).status_code == 200
        for _ in range(2):
            response, *_ = confirm(c, h, url)
            assert response.status_code == 200, response.text

    with engine.begin() as conn:
        match = uploads.c.id == UUID(supplement)
        prepared = conn.scalar(sa.select(uploads.c.prepared).where(match))
        prepared["pdf_locations"][0]["page"] = 1
        conn.execute(uploads.update().where(match).values(prepared=prepared))

    if stage == "analysis":
        model = Model()
        assert not AnalysisWorker(store, model).run_once()
        assert model.calls == []
        assert view(c, accepted.json()["data"]["status_url"])["execution_status"] == "failed"
        assert candidate(c, url)["analysis"] is None
    else:
        assert FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph()).run_once()
        assert view(c, url)["status"] == "failed"
        assert candidate(c, url)["analysis"] == MANUAL
    assert view(c, root)["default_knowledge_version_id"] is None


def test_pdf_material_graph_text_evidence_requires_original_file(subject, tmp_path):  # noqa: F811
    from rpb.adapters.immutable_files import ImmutableFileStore
    from rpb.adapters.knowledge_build_tables import graph_supports
    from rpb.adapters.knowledge_paper_tables import objects

    c, h, root, app, engine, _ = subject
    config, _ = setup(subject)
    store = app.state.run_store
    store.first_publication_enabled = True
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    url, _, _ = setup_txt(
        c,
        h,
        root,
        store,
        engine,
        config["model_selection"],
        extension="pdf",
        text="Calibration record.",
    )
    assert confirm(c, h, url)[0].status_code == 200
    assert manual(c, h, url, MANUAL, candidate(c, url)).status_code == 200
    for _ in range(2):
        result, *_ = confirm(c, h, url)
        assert result.status_code == 200, result.text

    assert FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph()).run_once()
    version = view(c, root)["default_knowledge_version_id"]
    assert version
    with engine.connect() as conn:
        support = conn.execute(
            sa.select(graph_supports.c.id).where(graph_supports.c.kind == "text")
        ).scalar_one()
    evidence_url = root + "/evidence/" + str(support)
    located = c.get(evidence_url, params={"knowledge_version_id": version})
    assert located.status_code == 200, located.text
    ref = located.json()["data"]
    assert ref["asset_kind"] == "material" and ref["excerpt"] == "Calibration record.\n"
    assert ref["source_pages"] == [2]
    Draft202012Validator(
        {
            "$ref": "#/components/schemas/ResolvedPublishedEvidence",
            "components": SPEC["components"],
        },
        format_checker=FormatChecker(),
    ).validate(ref)
    with engine.connect() as conn:
        file = (
            conn.execute(sa.select(objects).where(objects.c.id == UUID(ref["document_asset_id"])))
            .mappings()
            .one()
        )
    (tmp_path / ref["project_id"] / str(file["attempt_id"]) / str(file["id"])).unlink()
    missing = c.get(evidence_url, params={"knowledge_version_id": version})
    assert missing.status_code == 410


@pytest.mark.parametrize(
    "extension",
    ["txt", "md", "rst", "html", "htm", "json", "yaml", "yml", "toml", "ipynb", "py", "pdf"],
)
def test_browser_txt_analysis_draft_and_publication(monkeypatch, request, tmp_path, extension):
    page, panel, app, c, h, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    model = view(c, "/api/v1/me/model-selection")["selection"]
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
    if extension == "rst":
        included = tmp_path / "extra.rst"
        included.write_text("这段合成正文只存在于独立文件中。")
        text = f"观测结论\r\n========\r\n\r\n{TEXT}\r\n\r\n.. include:: {included}\r\n"
    elif extension == "md":
        text = f"**观测结论** {TEXT}"
    elif extension in {"html", "htm"}:
        text = (
            f"<h1>观测结论</h1><p>{escape(TEXT)}</p>"
            '<div hidden>未公开测试草稿</div><form action="https://example.invalid/form">'
            "<p>表单输入说明</p></form><script>脚本文本</script>"
        )
    elif extension == "json":
        text = (
            '{\r\n  "正文": ' + json.dumps(TEXT, ensure_ascii=False) + ",\r\n"
            '  "读数": 0.03400e2,\r\n  "$ref": "https://example.invalid/source"\r\n}\r\n'
        )
    elif extension in {"yaml", "yml"}:
        text = (
            f"# 观测记录\r\nobservations: &observations\r\n  正文: {TEXT}\r\n"
            "  读数: 3_400.00e-1\r\n  source: https://example.invalid/source\r\n"
            "selected: *observations\r\n"
        )
    elif extension == "toml":
        text = (
            f'[observations]\r\n"正文" = "{TEXT}"\r\n'
            '"读数" = 3_400.00e-1\r\nsource = "https://example.invalid/source"\r\n'
        )
    elif extension == "ipynb":
        from test_notebook_material import notebook_file, notebook_markdown

        text = notebook_file(
            notebook_markdown(TEXT),
            {
                "cell_type": "code",
                "metadata": {},
                "execution_count": 1,
                "source": "print('source only')",
                "outputs": [
                    {"output_type": "stream", "name": "stdout", "text": ["保存的读数", " 42"]},
                    {"output_type": "display_data", "data": {"text/html": "<b>omit me</b>"}},
                ],
            },
        )
    elif extension == "py":
        sentinel = tmp_path / "uploaded-source-must-not-run"
        text = f"# {TEXT}\r\nfrom pathlib import Path\r\nPath({str(sentinel)!r}).touch()\r\n"
    elif extension == "pdf":
        text = "Calibration remained stable in the cold chamber."
    else:
        text = TEXT
    url, _, _ = setup_txt(
        c, h, root, app.state.run_store, engine, model, extension=extension, text=text
    )
    panel.get_by_role("button", name="刷新运行与配置").click()
    panel.get_by_role("button", name="检索结果待确认", exact=False).click()
    panel.get_by_role("button", name="确认处理结果").click()
    panel.get_by_role("button", name="生成资料分析", exact=True).click()
    panel.get_by_role("button", name="确认生成分析").click()
    expect(panel.get_by_text("分析任务：queued")).to_be_visible()
    provider = Model()
    assert AnalysisWorker(app.state.run_store, provider).run_once()
    expected = f"观测结论\n\n{TEXT}" if extension in {"html", "htm"} else text
    if extension == "ipynb":
        expected = (
            f"[单元格 1 · Markdown]\n{TEXT}\n\n[单元格 2 · 代码]\nprint('source only')\n\n"
            "[单元格 2 · 已保存输出 1（本次未执行）]\n保存的读数 42"
        )
    if extension == "pdf":
        expected = text + "\n"
    assert provider.calls[0]["text"] == expected
    if extension == "py":
        assert not sentinel.exists()
    assert provider.calls[0]["text_source_kind"] == "material_text"
    assert view(c, root)["default_knowledge_version_id"] is None
    panel.get_by_role("button", name="刷新本次结果").click()
    expect(panel.get_by_text("AI 草稿，待人工确认")).to_be_visible()
    expect(panel.get_by_label("重要信息摘要")).to_have_value(DRAFT["important_summary"])
    expect(panel.get_by_label("可选标签（每行一条）")).to_have_value("观测")
    panel.get_by_label("重要信息摘要").fill("人工核对的低温摘要")
    panel.get_by_role("button", name="保存资料分析").click()
    expect(panel.get_by_text("已人工修改", exact=True)).to_be_visible()
    panel.get_by_role("button", name="重新生成资料分析", exact=True).click()
    expect(panel.get_by_text("将替换当前已保存或已确认的资料分析")).to_be_visible()
    panel.get_by_role("button", name="取消分析确认").click()
    expect(panel.get_by_label("重要信息摘要")).to_have_value("人工核对的低温摘要")
    panel.get_by_role("button", name="确认有效分析（失败项不纳入）").click()
    panel.get_by_role("button", name="确认资料入库").click()
    expect(panel.get_by_role("heading", name="正在构建知识版本")).to_be_visible()
    assert publisher.run_once()
    panel.get_by_role("button", name="刷新本次结果").click()
    panel.get_by_role("button", name="查看已发布版本").click()
    published = panel.get_by_role("region", name="已发布版本")
    published.get_by_text("低温资料", exact=True).click()
    expect(published.get_by_text("人工核对的低温摘要", exact=True)).to_be_visible()
    expect(published.get_by_text("低温实验", exact=True)).to_be_visible()
    expect(published.get_by_text("标签 观测", exact=True)).to_be_visible()
    (asset,) = view(c, root + "/materials")["items"]
    assert asset["content_format"] == extension
    assert asset["analysis"] == DRAFT | {"important_summary": "人工核对的低温摘要"}
    assert view(c, url)["status"] == "succeeded"
    with engine.connect() as conn:
        persisted = conn.scalar(
            sa.select(runs.c.payload).where(runs.c.id == UUID(url.rsplit("/", 1)[1]))
        )
    assert all("text" not in job["input"] for job in persisted["analysis_jobs"].values())
