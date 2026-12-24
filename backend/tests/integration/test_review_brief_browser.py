"""Independently reopen new and legacy briefs through Chromium and real storage."""

import json
from io import BytesIO
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_business import browser_app as browser_app
from test_browser_runs import configured_browser
from test_incremental_graph_view import Extractor
from test_incremental_vector_view import published_baseline_and_second_run
from test_ingestion_preview import FakePort, accepted_vector_run
from test_project_maintenance_browser import open_project
from test_research_worker import QueryPort, Reply
from test_review_final_editor_browser import seed_final

from rpb.adapters import review_generation as g
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_tables import versions
from rpb.adapters.llm import event_record
from rpb.adapters.local_stream import LocalStream
from rpb.adapters.project import projects
from rpb.adapters.research_provider import ResearchProvider
from rpb.adapters.review_tables import runs, tasks
from rpb.adapters.review_worker import ReviewWorker
from rpb.adapters.run_tables import runs as construction_runs


class StreamModel(ResearchProvider):
    def _complete(self, *args):
        class Stream(BytesIO):
            def getheader(self, *args):
                return "text/event-stream"

        raw = '[{"text":"可读观测。","passages":["P1","P999"]},{"text":"未完的结论","passages":['
        frame = {"choices": [{"index": 0, "delta": {"content": raw}}]}
        return LocalStream(120, {}, chapter=True).read(
            Stream(b"data: " + json.dumps(frame).encode() + b"\n\n")
        )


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


@pytest.mark.parametrize(
    ("publish_at", "incomplete"),
    [
        ("chapter_admitted", False),
        ("run_completed", False),
        ("chapter_admitted", True),
        ("recover", False),
        ("recover-stream", False),
    ],
)
def test_independent_review_brief_browser_persisted_expansion(
    monkeypatch, request, tmp_path, publish_at, incomplete
):
    page, _, app, client, headers, root = configured_browser(monkeypatch, request)
    engine = request.getfixturevalue("browser_app")[2]
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    subject = client, headers, root, app, engine, None
    accepted = accepted_vector_run.__wrapped__(subject)
    version, baseline, second = published_baseline_and_second_run(
        subject, accepted, tmp_path, Extractor()
    )

    (first_paper,) = baseline["papers"]
    first_asset = first_paper["project_paper_id"]
    first_text = first_paper["objects"]["text"]
    frozen = (tmp_path / str(accepted[1]) / accepted[3]["attempt_id"] / first_text).read_text()

    def open_original(section, reference, label="章节引用"):
        assert reference["asset_id"] == first_asset
        assert reference["asset_revision"] == first_paper["paper_revision_id"]
        assert reference["knowledge_version_id"] == str(version)
        assert reference["target"]["text_revision_id"] == first_text
        with page.expect_response(lambda r: "/evidence/" in r.url) as read:
            marker = "[1]" if label == "大纲支撑证据" else "[1 p1]"
            section.get_by_role("button", name=f"查看{label} {marker}", exact=True).click()
        assert read.value.ok and read.value.request.method == "GET"
        parsed = urlparse(read.value.url)
        assert parsed.path == root + "/evidence/" + reference["id"]
        assert parse_qs(parsed.query) == {"knowledge_version_id": [str(version)]}
        resolved = read.value.json()["data"]
        assert all(
            resolved[k] == reference[k]
            for k in ("id", "asset_id", "asset_revision", "target", "locator")
        )
        locator = reference["locator"]
        excerpt = frozen[locator["start_offset"] : locator["end_offset"]]
        assert excerpt and resolved["excerpt"] == excerpt
        expect(section.locator("blockquote")).to_have_text(excerpt)

    def publish_next():
        assert client.get(root).json()["data"]["default_knowledge_version_id"] == str(version)
        assert FirstPublicationWorker(
            app.state.run_store, tmp_path, FakePort, Extractor()
        ).run_once()
        current = client.get(root).json()["data"]["default_knowledge_version_id"]
        assert current and current != str(version)
        with engine.connect() as conn:
            published = conn.scalar(
                sa.select(versions.c.manifest).where(versions.c.id == UUID(current))
            )
            run = conn.scalar(
                sa.select(construction_runs.c.payload).where(
                    construction_runs.c.id == UUID(second["id"])
                )
            )
            assert run["status"] == "succeeded" and run["published_knowledge_version_id"] == current
            assert len(published["papers"]) == 2 and first_paper in published["papers"]
            assert len({p["project_paper_id"] for p in published["papers"]}) == 2
        print(f"Construction {second['id']} published {current} from {version} ({publish_at})")
        return current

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

    recover = publish_at in ("recover", "recover-stream")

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
                if system == g.FINAL_METADATA:
                    return {"abstract": "观测结果摘要", "keywords": ["观测"]}
                if system == g.FINAL_REVIEW:
                    return {"issues": []}
                if (
                    recover
                    and publish_at == "recover-stream"
                    and system in (g.CHAPTER, g.CHAPTER_RETRY, g.CHAPTER_ASSESS)
                ):
                    # An interrupted first response must not start another call or audit.
                    assert system == g.CHAPTER
                    return StreamModel().review_proposal(
                        config, model, secret, query, evidence, authorize, system
                    )
                if recover and system in (g.CHAPTER, g.CHAPTER_RETRY):
                    return {
                        "paragraphs": [
                            {"text": "可读观测。", "passages": ["P1", "P999"]},
                            {"text": "未完的结论"},
                        ]
                    }
                if system == g.CHAPTER:
                    assert {item["asset_id"] for item in evidence} == {first_asset}
                    return {"paragraphs": [{"text": "已核验观测。", "passages": ["P1"]}]}
                if incomplete and system == g.CHAPTER_ASSESS:
                    return {"issues": [{"description": "incomplete response"}]}
                if system in {g.CHAPTER_ASSESS, g.CHAPTER_REVIEW}:
                    selected = "P1"
                    if system == g.CHAPTER_REVIEW:
                        (old,) = json.loads(query)["original_citations"]
                        assert (
                            old["marker"] == "[1 p1]"
                            and old["knowledge_version_id"] == str(version)
                            and old["excerpt"] in frozen
                        )
                        (extra,) = [item for item in evidence if item["asset_id"] != first_asset]
                        selected = next(iter(extra["passages"]))
                    assert "P1" in evidence[0]["passages"]
                    return {
                        "issues": [
                            {
                                "description": "遗漏本次审查的观测论文",
                                "suggestion": "补充观测对照",
                                "omitted_passages": [selected],
                            }
                        ]
                    }
                assert system == g.OUTLINE_ASSESS
                return {
                    "chapters": [
                        {
                            "support_summary": "证据有限",
                            "support_passages": ["P1"],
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
    support = client.get(root + "/review-runs/" + run_id + "/outline").json()["data"]
    assert support["support_version"] == str(version)
    (support_ref,) = support["chapter_support"][support["chapters"][0]["id"]]
    page.get_by_text("查看本章大纲支撑", exact=False).click()
    section = page.get_by_role("region", name="大纲支撑证据")
    open_original(section, support_ref, "大纲支撑证据")
    section.get_by_role("button", name="查看来源资产节点").first.click()
    expect(section.get_by_label("原版节点摘要")).to_be_visible()
    section.get_by_role("button", name="关闭大纲支撑证据").click()
    page.get_by_text("查看本章大纲支撑", exact=False).click()
    page.get_by_role("button", name="确认大纲", exact=True).click()
    dialog = page.get_by_role("dialog", name="大纲确认")
    expect(dialog.get_by_role("checkbox").first).to_be_visible()
    for risk in dialog.get_by_role("checkbox").all():
        risk.check()
    dialog.get_by_role("button", name="确认并开始写作").click()
    page.get_by_role("button", name="打开章节 观测").click()

    next_version = None

    def execute(action, endpoint):
        nonlocal next_version
        with page.expect_response(
            lambda r: r.request.method == "POST" and r.url.endswith(endpoint)
        ) as response:
            page.get_by_role("button", name=action, exact=True).click()
        assert response.value.status == 202, response.value.text()
        handle = response.value.json()["data"]
        expected_version = next_version or str(version)
        assert handle["knowledge_version_id"] == expected_version
        if endpoint == "/generate" and publish_at == "chapter_admitted":
            next_version = publish_next()
        assert ReviewWorker(app.state.review_store, tmp_path, QueryPort, Model()).run_once()
        task = client.get(response.value.json()["data"]["status_url"]).json()["data"]
        if recover:
            assert task["execution_status"] == "failed" and "可读观测" not in str(task)
            return
        assert task["execution_status"] == "succeeded", task
        assert task["knowledge_version_id"] == expected_version
        print(f"Review {run_id} {endpoint} task {task['task_id']} bound to {expected_version}")

    if recover:
        run_url = root + "/review-runs/" + run_id
        (summary,) = client.get(run_url).json()["data"]["chapter_summaries"]
        chapter_url = run_url + "/chapters/" + summary["id"]
        before = client.get(chapter_url).json()["data"]
        execute("生成章节草稿", "/generate")
        preview = page.get_by_role("region", name="未核验草稿")
        expect(preview).to_be_visible(timeout=10000)
        after = client.get(chapter_url).json()["data"]
        draft = after.pop("unverified_draft")
        assert before == after and draft["unverified_paragraphs"] == [1, 2]
        assert "可读观测" not in client.get(run_url).text
        assert draft["knowledge_version_id"] == str(version)
        open_original(preview, draft["evidence"][0], "草稿引用")
        editor = preview.get_by_label("草稿文本")
        expect(editor).to_have_value("可读观测。 [1 p1]\n\n未完的结论")
        editor.fill("临时修改")
        page.reload()
        expect(editor).to_have_value(draft["markdown"], timeout=10000)
        recover = False
        publish_at = "chapter_admitted"
    execute("生成章节草稿", "/generate")
    expect(page.get_by_role("region", name="未核验草稿")).to_have_count(0, timeout=10000)
    sidebar = page.get_by_role("complementary", name="未引用的重要知识资产")
    if incomplete:
        expect(sidebar.get_by_text("自审未完成，尚无法判断是否有遗漏资产。")).to_be_visible()
        expect(page.get_by_text("章节草稿已保存，自审未完成", exact=False)).to_be_visible()
        expect(page.get_by_text("该次审查未提出修改建议。")).to_have_count(0)
    else:
        expect(sidebar.get_by_text("当前修订的审查没有指出可定位的遗漏资产。")).to_be_visible()
    editor = page.get_by_role("textbox", name="章节正文")
    expect(editor).to_have_value("已核验观测。 [1 p1]")
    refs = page.get_by_role("region", name="章节引用", exact=True)
    expect(refs.get_by_text(f"章节知识版本 {version}", exact=True)).to_be_visible()
    run_url = root + "/review-runs/" + run_id
    (summary,) = client.get(run_url).json()["data"]["chapter_summaries"]
    chapter = client.get(run_url + "/chapters/" + summary["id"]).json()["data"]
    assert chapter["citation_format"] == "paper_passage"
    (reference,) = chapter["evidence"]
    open_original(refs, reference)
    original = refs.get_by_role("complementary", name="章节引用原文")
    with page.expect_response(lambda r: "/graph?" in r.url and r.request.method == "GET") as graph:
        original.get_by_role("button", name="查看来源资产节点").first.click()
    assert graph.value.ok
    query = parse_qs(urlparse(graph.value.url).query)
    assert query["knowledge_version_id"] == [str(version)]
    focus = query["focus_node_id"][0]
    node = next(n for n in graph.value.json()["data"]["nodes"] if n["id"] == focus)
    expect(original.get_by_label("原版节点摘要")).to_have_text(f"{node['label']} · {node['kind']}")
    original.get_by_role("button", name="关闭章节引用").click()
    if incomplete:
        assert chapter["review_history"][-1]["incomplete"] is True
        execute("重审当前章节", "/review")
        expect(sidebar.get_by_text("遗漏本次审查的观测论文")).to_be_visible()
        expect(page.get_by_text("章节草稿已保存，自审未完成", exact=False)).to_have_count(0)
        expect(page.get_by_text("该次自审未完成。")).to_be_visible()
        reviewed = client.get(run_url + "/chapters/" + summary["id"]).json()["data"]
        assert reviewed["review_history"][0] == chapter["review_history"][0]
        assert reviewed["review_history"][-1]["knowledge_version_id"] == str(next_version)
        for key in ("content", "revision", "knowledge_version_id", "evidence"):
            assert reviewed[key] == chapter[key]
        page.close()
        return
    if publish_at == "run_completed":
        page.get_by_role("button", name="确认章节", exact=True).click()
        confirm = page.get_by_role("dialog", name="章节确认")
        for risk in confirm.get_by_role("checkbox").all():
            risk.check()
        confirm.get_by_role("button", name="确认当前修订").click()
        page.get_by_role("button", name="查看汇总来源").click()
        execute("汇总终稿并终审", "/finalize")
        page.get_by_role("button", name="完成综述").click()
        expect(page.get_by_text("综述已完成，仅供阅读和下载。")).to_be_visible()
        completed = client.get(run_url).json()["data"]
        final_url = run_url + "/finals/" + completed["current_final_id"]
        final = client.get(final_url).json()["data"]
        download = final_url + "/download"
        params = {"expected_revision": final["revision"]}
        before = client.get(download, params=params)
        assert before.is_success and "已核验观测。 [1]" in before.text
        assert "[1 p1]" not in before.text
        next_version = publish_next()
        page.reload()
        expect(page.get_by_text("综述已完成，仅供阅读和下载。")).to_be_visible()
        expect(page.get_by_text("检测到知识库版本更新", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="编辑终稿")).to_have_count(0)
        assert client.get(run_url).json()["data"]["lifecycle_status"] == "succeeded"
        assert client.get(final_url).json()["data"] == final
        after = client.get(download, params=params)
        assert after.is_success and after.content == before.content
        saved = page.get_by_role("region", name="已保存终稿")
        assert final["references"] == [reference]
        saved.get_by_role("button", name="查看正文此处引用 [1]", exact=True).click()
        expect(saved.locator("blockquote")).to_contain_text(
            frozen[reference["locator"]["start_offset"] : reference["locator"]["end_offset"]]
        )
        saved.get_by_role("button", name="关闭终稿引用").click()
        open_original(saved, reference, "终稿引用")
        expect(saved.get_by_text(f"证据版本 {version}", exact=True)).to_be_visible()
        expect(saved.locator("blockquote")).to_be_visible()
        page.close()
        return
    expect(page.get_by_text("检测到知识库版本更新", exact=True)).to_be_visible()
    editor.fill("人工删除最后一个文内引用。")
    page.get_by_role("button", name="保存人工修改").click()
    page.get_by_role("button", name="查看这次审查的旧稿").click()
    old = client.get(
        run_url + "/chapters/" + summary["id"], params={"content_revision": chapter["revision"]}
    ).json()["data"]
    assert (old["citation_format"], old["content"], old["evidence"]) == (
        "paper_passage",
        chapter["content"],
        [reference],
    )
    historic = page.get_by_role("complementary", name="历史稿章节侧栏")
    expect(historic.locator("pre")).to_have_text("已核验观测。 [1 p1]")
    expect(historic.get_by_text(f"章节知识版本 {version}", exact=True)).to_be_visible()
    expect(historic.get_by_label("未引用的重要知识资产")).to_have_count(0)
    open_original(historic, reference)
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
    expect(source.get_by_text(f"证据版本 {next_version}")).to_be_visible()
    expect(source.locator("blockquote")).to_be_visible()
    expect(editor).to_have_value("人工删除最后一个文内引用。")
    page.close()
