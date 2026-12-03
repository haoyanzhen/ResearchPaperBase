"""Exercise the terminal editor and review disposition over real isolated storage."""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_business import browser_app as browser_app
from test_browser_business import login_ui
from test_project_maintenance_browser import open_project
from test_research_sessions import seed_version

from rpb.adapters.project import projects
from rpb.adapters.research_turns import stamp
from rpb.adapters.review import source
from rpb.adapters.review_protection import review_issues, write_content
from rpb.adapters.review_tables import runs

MANUSCRIPT = "# 观测综述\n\n## 摘要\n\n初稿摘要\n\n## 关键词\n\n观测\n\n## 第一章\n\n观测记录。"


def seed_final(engine, project_id):
    version = seed_version(engine, project_id)
    run_id, final_id = uuid4(), str(uuid4())
    outline_id, chapter_id = str(uuid4()), str(uuid4())
    now = datetime.now(UTC)
    chapter = {
        "id": chapter_id,
        "title": "第一章",
        "required": True,
        "knowledge_version_id": version,
        "evidence": [],
        "review_history": [],
    }
    write_content(chapter, "观测记录。", None, "Review.GenerateChapter", stamp(now))
    chapter["confirmed_revision"] = chapter["revision"]
    outline = {
        "revision": outline_id,
        "confirmed_revision": outline_id,
        "title": "观测综述",
        "abstract_prompt": "概述观测",
        "knowledge_version_id": version,
        "review_issues": [],
        "chapters": [
            {
                "id": chapter_id,
                "order": 0,
                "title": "第一章",
                "required": True,
                "key_points": ["观测"],
                "support_summary": "仅有演示文字",
                "risk_codes": [],
            }
        ],
    }
    final = {
        "id": final_id,
        "acceptance": "accepted",
        "acceptance_source": "default",
        "knowledge_version_id": version,
        "source_outline_revision": outline_id,
        "source_chapter_revisions": [{"chapter_id": chapter_id, "revision": chapter["revision"]}],
        "references": [],
        "citation_issues": [],
        "input_dependencies": {"source_ids": [], "source_revisions": {}},
    }
    write_content(final, MANUSCRIPT, None, "Review.Finalize", stamp(now))
    final.pop("confirmed_revision")
    final["issues"] = review_issues(
        [
            {"description": "核对摘要范围", "suggestion": "限定到观测"},
            {"description": "核对资料重复", "suggestion": "删除重复项"},
            {"description": "待核对细节", "suggestion": "核对来源"},
        ],
        version,
        final["revision"],
        "chapter_assessment",
    )
    final["review_history"] = [
        {
            "id": str(uuid4()),
            "knowledge_version_id": version,
            "content_revision": final["revision"],
            "created_at": stamp(now),
            "issues": final["issues"],
        }
    ]
    brief_source_id = str(uuid4())
    with engine.begin() as conn:
        project = (
            conn.execute(sa.select(projects).where(projects.c.id == project_id)).mappings().one()
        )
        source(conn, project, brief_source_id, now)
        conn.execute(
            runs.insert().values(
                id=run_id,
                project_id=project_id,
                revision=uuid4(),
                created_at=now,
                updated_at=now,
                data={
                    "secret": uuid4().hex,
                    "topic": "终稿编辑验收",
                    "scope": "",
                    "requirements": "",
                    "brief_source_id": brief_source_id,
                    "outline": outline,
                    "chapters": {chapter_id: chapter},
                    "archive": [],
                    "current_final_id": final_id,
                    "finals": {final_id: final},
                },
            )
        )
    return run_id, final


def test_review_final_editor_two_windows_and_issue_disposition(browser_app):
    browser, base, engine, _ = browser_app
    with browser.new_context() as first_context, browser.new_context() as second_context:
        first, second = first_context.new_page(), second_context.new_page()
        open_project(first, base, "终稿编辑验证")
        project = parse_qs(urlparse(first.url).query)["project"][0]
        run_id, old = seed_final(engine, UUID(project))
        endpoint = f"{base}/api/v1/projects/{project}/review-runs/{run_id}"
        url = f"{base}/workspace?project={project}"
        second.goto(base + "/workspace")
        login_ui(second)
        regions = []
        for page in (first, second):
            page.goto(url)
            with page.expect_response(lambda response: response.url == endpoint) as run_read:
                page.get_by_role("button", name="终稿编辑验收", exact=True).click()
            assert run_read.value.ok, run_read.value.text()
            run = run_read.value.json()["data"]
            assert run["current_final_id"] == old["id"]
            final_read = page.request.get(endpoint + "/finals/" + old["id"])
            assert final_read.ok, final_read.text()
            region = page.get_by_role("region", name="综述终稿", exact=True)
            expect(region).to_be_visible()
            editor_button = region.get_by_role("button", name="编辑终稿", exact=True)
            expect(editor_button).to_be_enabled()
            editor_button.click()
            expect(region.get_by_role("textbox", name="终稿 Markdown")).to_have_value(MANUSCRIPT)
            expect(region.get_by_role("button", name="保存终稿", exact=True)).to_be_disabled()
            regions.append(region)
        left, right = regions
        first_new = MANUSCRIPT.replace("初稿摘要", "第一窗口摘要") + " [999]"
        second_new = MANUSCRIPT.replace("初稿摘要", "第二窗口已核对摘要")
        left.get_by_role("textbox", name="终稿 Markdown").fill(first_new)
        right.get_by_role("textbox", name="终稿 Markdown").fill(second_new)
        expect(right.get_by_role("button", name="完成综述", exact=True)).to_be_disabled()

        left.get_by_role("button", name="保存终稿", exact=True).click()
        expect(left.get_by_text("引用标记 [999] 缺少已登记的证据。", exact=False)).to_be_visible()
        expect(left.get_by_label("已保存的终稿正文")).to_have_text(first_new)
        final_endpoint = endpoint + "/finals/" + old["id"]
        with second.expect_response(
            lambda response: response.url == final_endpoint and response.request.method == "PATCH"
        ) as stale:
            right.get_by_role("button", name="保存终稿", exact=True).click()
        assert stale.value.status == 412
        expect(
            second.get_by_role("region", name="主题综述", exact=True).get_by_role("alert")
        ).to_have_text("终稿已变化或暂不可编辑。已保留本窗口的输入。")
        expect(right.get_by_role("textbox", name="终稿 Markdown")).to_have_value(second_new)
        expect(right.get_by_label("已保存的终稿正文")).to_have_text(first_new)
        expect(right.get_by_role("button", name="保存终稿", exact=True)).to_be_disabled()
        right.get_by_role("button", name="保留本窗口编辑并采用最新修订号", exact=True).click()
        right.get_by_role("button", name="保存终稿", exact=True).click()
        expect(right.get_by_label("已保存的终稿正文")).to_have_text(second_new)

        review = right.get_by_role("region", name="终审记录")
        expect(
            review.get_by_role("heading", name="对应旧稿 · " + old["knowledge_version_id"])
        ).to_be_visible()
        for description, action, note, badge in (
            ("核对摘要范围", "标记已处理", "已核对范围", "已处理"),
            ("核对资料重复", "忽略意见", "误报", "已忽略"),
        ):
            issue = review.get_by_role("paragraph").filter(has_text=description).locator("..")
            issue.get_by_role("button", name="处理意见", exact=True).click()
            issue.get_by_role("textbox", name="处理说明（可选）").fill(note)
            issue.get_by_role("button", name=action, exact=True).click()
            expect(issue).to_contain_text(badge + "：" + note)
            expect(right.get_by_label("已保存的终稿正文")).to_have_text(second_new)

        second.reload()
        expect(right.get_by_label("已保存的终稿正文")).to_have_text(second_new)
        expect(review.get_by_text("已忽略：误报", exact=False)).to_be_visible()
        expect(review.get_by_text("已处理：已核对范围", exact=False)).to_be_visible()
        expect(right.get_by_text("人工修改", exact=False)).to_be_visible()
        saved = second.request.get(final_endpoint).json()["data"]
        assert saved["content"]["content"] == second_new
        assert saved["source_chapter_revisions"] == old["source_chapter_revisions"]
        assert saved["knowledge_version_id"] == old["knowledge_version_id"]
        assert saved["review_history"][0]["content_revision"] == old["revision"]
        assert [issue["resolution"] for issue in saved["review_history"][0]["issues"]] == [
            "handled",
            "ignored",
            "open",
        ]
        expect(review.get_by_role("button", name="处理意见", exact=True)).to_have_count(1)
        right.get_by_role("button", name="完成综述", exact=True).click()
        expect(right.get_by_text("综述已完成，仅供阅读和下载。")).to_be_visible()
        expect(right.get_by_role("button", name="编辑终稿", exact=True)).to_have_count(0)
        expect(review.get_by_role("button", name="处理意见", exact=True)).to_have_count(0)
        expect(right.get_by_role("button", name="下载终稿 Markdown", exact=True)).to_be_enabled()


def test_final_rejection_preview_retains_manuscript_until_confirmed(browser_app):
    browser, base, engine, _ = browser_app
    with browser.new_context() as context:
        page = context.new_page()
        open_project(page, base, "终稿拒绝验证")
        project = parse_qs(urlparse(page.url).query)["project"][0]
        run_id, old = seed_final(engine, UUID(project))
        endpoint = f"{base}/api/v1/projects/{project}/review-runs/{run_id}/finals/{old['id']}"
        page.reload()
        page.get_by_role("button", name="终稿编辑验收", exact=True).click()
        region = page.get_by_role("region", name="综述终稿", exact=True)
        region.get_by_text("终稿来源与确认状态").click()
        expect(region.get_by_text("当前确认一致", exact=False).first).to_be_visible()
        region.get_by_role("button", name="拒绝此终稿").click()
        region.get_by_role("button", name="保留此稿").click()
        expect(region.get_by_label("已保存的终稿正文")).to_have_text(MANUSCRIPT)
        region.get_by_role("button", name="拒绝此终稿").click()
        with page.expect_response(lambda response: response.url == endpoint + "/reject") as result:
            region.get_by_role("button", name="确认拒绝此稿").click()
        assert result.value.ok, result.value.text()
        assert page.request.get(endpoint).status == 404
        assert (
            page.request.get(
                endpoint + "/download", params={"expected_revision": old["revision"]}
            ).status
            == 404
        )
