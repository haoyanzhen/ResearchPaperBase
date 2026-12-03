"""Independently reopen new and legacy briefs through Chromium and real storage."""

from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_business import browser_app as browser_app
from test_browser_runs import configured_browser
from test_incremental_graph_view import Extractor
from test_incremental_vector_view import published_baseline_and_second_run
from test_ingestion_preview import accepted_vector_run
from test_project_maintenance_browser import open_project
from test_research_worker import QueryPort, Reply
from test_review_final_editor_browser import seed_final

from rpb.adapters import review_generation as g
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.llm import event_record
from rpb.adapters.project import projects
from rpb.adapters.review_tables import runs, tasks
from rpb.adapters.review_worker import ReviewWorker


def test_independent_review_brief_browser_legacy(browser_app):
    browser, base, engine, _ = browser_app
    with browser.new_context() as context:
        page = context.new_page()
        open_project(page, base, "输入简报回读")
        project = UUID(parse_qs(urlparse(page.url).query)["project"][0])
        run_id, final = seed_final(engine, project)
        version = final["knowledge_version_id"]
        url = page.url
        with engine.begin() as conn:
            row = conn.execute(sa.select(runs).where(runs.c.id == run_id)).mappings().one()
            owner = conn.scalar(sa.select(projects.c.owner_id).where(projects.c.id == project))
            historical = dict(row["data"], scope="用户范围原文", requirements="用户写作要求")
            conn.execute(runs.update().where(runs.c.id == run_id).values(data=historical))
            revision = uuid4()
            conn.execute(
                tasks.insert().values(
                    id=uuid4(),
                    attempt_id=uuid4(),
                    project_id=project,
                    owner_id=owner,
                    run_id=run_id,
                    operation="outline",
                    status="succeeded",
                    knowledge_version_id=UUID(version),
                    created_at=row["created_at"],
                    data={
                        "initial": True,
                        "revision": str(revision),
                        "events": [event_record("succeeded", revision, row["created_at"])],
                    },
                )
            )
        page.goto(url)
        page.get_by_role("button", name="终稿编辑验收", exact=True).click()
        page.get_by_role("button", name="完成综述", exact=True).click()
        expect(page.get_by_text("综述已完成，仅供阅读和下载。", exact=True)).to_be_visible()
        button = page.get_by_role("button", name="打开输入简报", exact=True)
        panel = page.get_by_role("region", name="已保存的输入简报")
        button.click()
        expect(panel.get_by_text("用户范围原文", exact=True)).to_be_visible()
        expect(panel.get_by_text("未记录", exact=True)).to_be_visible()
        expect(panel.get_by_text(f"简报知识版本 {version}", exact=True)).to_be_visible()


def test_independent_review_brief_browser_persisted_expansion(monkeypatch, request, tmp_path):
    page, _, app, client, headers, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    subject = client, headers, root, app, engine, None
    accepted = accepted_vector_run.__wrapped__(subject)
    version, _, _ = published_baseline_and_second_run(subject, accepted, tmp_path, Extractor())
    page.reload()
    region = page.get_by_role("region", name="主题综述", exact=True)
    region.get_by_label("综述主题").fill("原始主题")
    region.get_by_label("综述范围").fill("用户范围")
    region.get_by_label("写作要求").fill("用户要求")
    with page.expect_response(
        lambda r: r.url.endswith(root + "/review-runs") and r.request.method == "POST"
    ) as accepted:
        region.get_by_role("button", name="生成大纲", exact=True).click()
    assert accepted.value.status == 202, accepted.value.text()
    run_id = accepted.value.json()["data"]["run"]["id"]
    page.get_by_text("综述简报资料分类：尚未确认", exact=True).click()
    page.get_by_label("简报分类", exact=True).select_option("public")
    region.get_by_label("分类依据", exact=True).fill("公开的测试材料")
    page.get_by_role("button", name="确认简报分类").click()
    expect(page.get_by_text("综述简报资料分类：已确认公开", exact=True)).to_be_visible()
    region.get_by_role("button", name="打开输入简报").click()
    panel = region.get_by_role("region", name="已保存的输入简报")
    expect(panel.get_by_text("未记录", exact=True)).to_be_visible()
    expanded = {"topic": "扩写主题原文", "scope": "扩写研究范围", "background": "研究背景原文"}

    class Model(Reply):
        def review_proposal(self, config, model, secret, query, evidence, authorize, system):
            with authorize():
                if system == g.OUTLINE:
                    return {
                        "expanded_brief": expanded,
                        "title": "演示大纲",
                        "abstract_prompt": "总结观测",
                        "chapters": [
                            {
                                "title": "观测",
                                "type": "背景",
                                "required": True,
                                "key_points": ["证据"],
                            }
                        ],
                    }
                if system == g.CHAPTER:
                    return {"paragraphs": [{"text": "已核验观测。", "passages": ["P1"]}]}
                if system in {g.CHAPTER_ASSESS, g.CHAPTER_REVIEW}:
                    assert "P1" in evidence[0]["passages"]
                    return {
                        "issues": [
                            {
                                "description": "遗漏本次审查的观测论文",
                                "suggestion": "补充观测对照",
                                "omitted_passages": ["P1"],
                            }
                        ]
                    }
                assert system == g.OUTLINE_ASSESS
                return {
                    "chapters": [
                        {
                            "support_summary": "证据有限",
                            "suggestion": "补充资料",
                            "low_support": True,
                        }
                    ],
                    "issues": [],
                }

    assert ReviewWorker(app.state.review_store, tmp_path, QueryPort, Model()).run_once()
    status = client.get(accepted.value.json()["data"]["task"]["status_url"]).json()["data"]
    assert status["execution_status"] == "succeeded", status
    expect(panel.get_by_text("研究背景原文", exact=True)).to_be_visible(timeout=10000)
    url, saved_browser = page.url, page.context.storage_state()
    page.close()
    browser = request.getfixturevalue("browser_app")[0]
    page = browser.new_page(storage_state=saved_browser)
    page.goto(url)
    with page.expect_response(lambda r: r.url.endswith(f"/{run_id}/brief")) as read:
        page.get_by_role("button", name="打开输入简报").click()
    assert read.value.ok and read.value.request.method == "GET"
    panel = page.get_by_role("region", name="已保存的输入简报")
    for value in (
        "原始主题",
        "用户范围",
        "用户要求",
        *expanded.values(),
        f"简报知识版本 {version}",
    ):
        expect(panel.get_by_text(value, exact=True)).to_be_visible()
    expect(panel.get_by_text("未记录", exact=True)).to_have_count(0)
    page.get_by_role("button", name="确认大纲", exact=True).click()
    dialog = page.get_by_role("dialog", name="大纲确认")
    expect(dialog.get_by_role("checkbox").first).to_be_visible()
    for risk in dialog.get_by_role("checkbox").all():
        risk.check()
    dialog.get_by_role("button", name="确认并开始写作").click()
    page.get_by_role("button", name="打开章节 观测").click()

    def execute(action, endpoint):
        with page.expect_response(
            lambda r: r.request.method == "POST" and r.url.endswith(endpoint)
        ) as response:
            page.get_by_role("button", name=action, exact=True).click()
        assert response.value.status == 202, response.value.text()
        assert ReviewWorker(app.state.review_store, tmp_path, QueryPort, Model()).run_once()
        task = client.get(response.value.json()["data"]["status_url"]).json()["data"]
        assert task["execution_status"] == "succeeded", task

    execute("生成章节草稿", "/generate")
    sidebar = page.get_by_role("complementary", name="未引用的重要知识资产")
    expect(sidebar.get_by_text("当前修订的审查没有指出可定位的遗漏资产。")).to_be_visible()
    editor = page.get_by_role("textbox", name="章节正文")
    expect(editor).to_have_value("已核验观测。 [1]")
    refs = page.get_by_role("region", name="章节引用", exact=True)
    expect(refs.get_by_text(f"章节知识版本 {version}", exact=True)).to_be_visible()
    refs.get_by_role("button", name="查看章节引用 [1]", exact=True).click()
    original = refs.get_by_role("complementary", name="章节引用原文")
    with page.expect_response(
        lambda r: "/graph?" in r.url and r.request.method == "GET"
    ) as graph:
        original.get_by_role("button", name="查看来源资产节点").first.click()
    assert graph.value.ok
    query = parse_qs(urlparse(graph.value.url).query)
    assert query["knowledge_version_id"] == [str(version)]
    focus = query["focus_node_id"][0]
    node = next(n for n in graph.value.json()["data"]["nodes"] if n["id"] == focus)
    expect(original.get_by_label("原版节点摘要")).to_have_text(f"{node['label']} · {node['kind']}")
    original.get_by_role("button", name="关闭章节引用").click()
    editor.fill("人工删除最后一个文内引用。")
    page.get_by_role("button", name="保存人工修改").click()
    page.get_by_role("button", name="查看这次审查的旧稿").click()
    historic = page.get_by_role("complementary", name="历史稿章节侧栏")
    expect(historic.locator("pre")).to_have_text("已核验观测。 [1]")
    expect(historic.get_by_text(f"章节知识版本 {version}", exact=True)).to_be_visible()
    expect(historic.get_by_label("未引用的重要知识资产")).to_have_count(0)
    historic.get_by_role("button", name="查看章节引用 [1]").click()
    expect(historic.locator("blockquote")).to_be_visible()
    expect(editor).to_have_value("人工删除最后一个文内引用。")
    historic.get_by_role("button", name="关闭旧稿侧栏").click()
    classification = (
        page.locator("details")
        .filter(has=page.get_by_text("当前章节修订资料分类：尚未确认", exact=True))
        .last
    )
    classification.locator("summary").click()
    classification.get_by_label("章节稿分类").select_option("public")
    classification.get_by_label("分类依据").fill("隔离测试公开观测")
    classification.get_by_role("button", name="确认章节稿分类").click()
    expect(page.get_by_text("当前章节修订资料分类：已确认公开")).to_be_visible()
    execute("重审当前章节", "/review")
    expect(sidebar.get_by_text("遗漏本次审查的观测论文")).to_be_visible()
    sidebar.get_by_role("button", name="查看遗漏论文原文").click()
    source = page.get_by_role("complementary", name="章节引用原文")
    expect(source.get_by_text(f"证据版本 {version}")).to_be_visible()
    expect(source.locator("blockquote")).to_be_visible()
    expect(editor).to_have_value("人工删除最后一个文内引用。")
    page.close()
