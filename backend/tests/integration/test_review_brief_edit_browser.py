"""Edit a saved brief and reconfirm its sources through the workbench."""

from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_business import browser_app as browser_app
from test_project_maintenance_browser import open_project
from test_review_final_editor_browser import MANUSCRIPT, seed_final

from rpb.adapters.project import projects
from rpb.adapters.review_tables import runs


def test_edit_brief_preview_reconfirmation_browser(browser_app):
    browser, base, engine, _ = browser_app
    with browser.new_context() as context:
        page = context.new_page()
        open_project(page, base, "简报修改及重新确认")
        pid = UUID(parse_qs(urlparse(page.url).query)["project"][0])
        rid, final = seed_final(engine, pid)
        with engine.begin() as conn:
            state = conn.scalar(sa.select(runs.c.data).where(runs.c.id == rid))
            owner = conn.scalar(sa.select(projects.c.owner_id).where(projects.c.id == pid))
            state.update(
                brief_author=str(owner),
                brief_version=final["knowledge_version_id"],
                secret=str(uuid4()),
                expanded_brief={"topic": "早期扩写", "scope": "早期范围", "background": "已有背景"},
            )
            conn.execute(runs.update().where(runs.c.id == rid).values(data=state))
        page.goto(f"{base}/workspace?project={pid}")
        page.get_by_role("button", name="终稿编辑验收", exact=True).click()
        page.get_by_role("button", name="打开输入简报").click()
        page.get_by_role("button", name="编辑输入简报").click()
        page.get_by_label("简报范围", exact=True).fill("仅纳入已复核的观测")
        page.get_by_role("button", name="预览简报修改影响").click()
        impact = page.get_by_role("dialog", name="简报修改影响")
        expect(impact.get_by_text("简报变更后须重新确认此来源。", exact=False)).to_have_count(2)
        expect(impact.get_by_text("保留旧简报、扩写结果和历次确认。")).to_be_visible()
        # Leaving the preview does not change the saved input or cancel confirmations.
        impact.get_by_role("button", name="返回修改").click()
        expect(page.get_by_text("大纲已确认", exact=True)).to_be_visible()
        page.get_by_role("button", name="预览简报修改影响").click()
        impact.get_by_role("button", name="确认影响并保存简报").click()
        expect(page.get_by_text("仅纳入已复核的观测", exact=True)).to_be_visible()
        expect(
            page.get_by_text(f"扩写依据较早的简报修订 {state['brief_source_id']}")
        ).to_be_visible()
        complete = page.get_by_role("button", name="完成综述", exact=True)
        expect(complete).to_be_disabled()
        expect(page.get_by_label("已保存的终稿正文")).to_have_text(MANUSCRIPT)
        page.get_by_role("button", name="重新确认大纲").click()
        page.get_by_role("dialog", name="大纲确认").get_by_role(
            "button", name="确认并开始写作"
        ).click()
        expect(complete).to_be_disabled()
        page.get_by_role("button", name="打开章节 第一章").click()
        expect(page.get_by_label("章节正文")).to_have_value("观测记录。")
        page.get_by_role("button", name="重新确认章节").click()
        page.get_by_role("dialog", name="章节确认").get_by_role(
            "button", name="确认当前修订"
        ).click()
        expect(complete).to_be_enabled()
        complete.click()
        expect(page.get_by_text("综述已完成，仅供阅读和下载。")).to_be_visible()
        page.reload()
        page.get_by_role("button", name="打开输入简报").click()
        expect(page.get_by_text("仅纳入已复核的观测", exact=True)).to_be_visible()
        expect(page.get_by_role("button", name="编辑输入简报")).to_have_count(0)
