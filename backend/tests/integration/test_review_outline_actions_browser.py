"""A protected outline edit must survive reopening without enabling confirmation."""

from copy import deepcopy
from urllib.parse import parse_qs, urlparse
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from playwright.sync_api import expect
from test_browser_business import browser_app as browser_app
from test_project_maintenance_browser import open_project
from test_review_final_editor_browser import MANUSCRIPT, seed_final
from test_search_terms import subject as subject

from rpb.adapters.review_tables import runs


def test_review_outline_edit_preview_and_reassessment_browser(browser_app):
    browser, base, engine, _ = browser_app
    with browser.new_context() as context:
        page = context.new_page()
        open_project(page, base, "大纲局部编辑验收")
        pid = UUID(parse_qs(urlparse(page.url).query)["project"][0])
        rid, _ = seed_final(engine, pid)
        with engine.begin() as conn:
            state = conn.scalar(sa.select(runs.c.data).where(runs.c.id == rid))
            sid = state["brief_source_id"]
            state.update(
                secret=str(uuid4()),
                outline_dependencies={
                    "source_ids": [sid],
                    "source_revisions": {sid: sid},
                },
            )
            outline = state["outline"]
            outline.update(content_state="manual_confirm", trace={"at": "2026-12-01T00:00:00Z"})
            outline["chapters"][0]["type"] = "引言"
            conn.execute(runs.update().where(runs.c.id == rid).values(data=state))
        page.goto(f"{base}/workspace?project={pid}")
        page.get_by_role("button", name="终稿编辑验收", exact=True).click()
        page.get_by_role("button", name="编辑大纲", exact=True).click()
        page.get_by_label("章节标题", exact=True).fill("修订后的第一章")
        page.close()
        page = context.new_page()
        page.goto(f"{base}/workspace?project={pid}")
        expect(page.get_by_label("章节标题", exact=True)).to_have_value("修订后的第一章")
        page.get_by_role("button", name="预览大纲修改影响").click()
        impact = page.get_by_role("dialog", name="大纲变更影响")
        expect(impact.get_by_text(outline["chapters"][0]["id"], exact=False).first).to_be_visible()
        impact.get_by_role("button", name="取消预览").click()
        expect(page.get_by_text("大纲已确认", exact=True)).to_be_visible()
        page.get_by_role("button", name="预览大纲修改影响").click()
        impact.get_by_role("button", name="确认保存大纲").click()
        expect(page.get_by_text("此修订须先完成独立审查，才能确认大纲。")).to_be_visible()
        page.reload()
        expect(page.get_by_role("button", name="打开章节 修订后的第一章")).to_be_disabled()
        expect(page.get_by_role("button", name="确认大纲", exact=True)).to_be_disabled()
        page.get_by_text("大纲修改记录", exact=True).click()
        expect(page.get_by_text("Review.EditOutline", exact=True)).to_be_visible()
        expect(page.get_by_text("人工修改", exact=True).first).to_be_visible()
        expect(page.get_by_label("已保存的终稿正文")).to_have_text(MANUSCRIPT)
        with engine.begin() as conn:
            updated = conn.scalar(sa.select(runs.c.data).where(runs.c.id == rid))
            identity = outline["chapters"][0]["id"]
            assert (
                updated["chapters"][identity]["content"] == state["chapters"][identity]["content"]
            )


@pytest.fixture
def browser_app_key(subject):
    return subject[-1]


@pytest.mark.usefixtures("browser_app_key")
def test_review_outline_browser_independent_review_and_replace(browser_app, subject):
    from test_review_commands import classify
    from test_search_terms import ready

    browser, base, engine, _ = browser_app
    c, headers, root, app, _, _ = subject
    pid = UUID(root.split("/")[-1])
    model = ready(subject, materials=False)
    rid, _ = seed_final(engine, pid)
    store = app.state.review_store
    with engine.begin() as conn:
        state = conn.scalar(sa.select(runs.c.data).where(runs.c.id == rid))
        sid = state["brief_source_id"]
        chapter_id = state["outline"]["chapters"][0]["id"]
        chapter = state["chapters"][chapter_id]
        previous = deepcopy(chapter)
        previous["revision"] = "Legacy/Observed+1"
        previous["content"].update(revision=previous["revision"], content="早期观测记录。")
        chapter.setdefault("review_history", []).append(
            {
                "id": str(uuid4()),
                "content_revision": previous["revision"],
                "knowledge_version_id": previous["knowledge_version_id"],
                "issues": [],
            }
        )
        state.setdefault("archive", []).append(previous)
        state.update(
            secret=str(uuid4()),
            outline_dependencies={
                "source_ids": [sid],
                "source_revisions": {sid: sid},
            },
        )
        state["outline"].update(
            content_state="manual_confirm", trace={"at": "2026-12-01T00:00:00Z"}
        )
        state["outline"]["chapters"][0]["type"] = "引言"
        conn.execute(runs.update().where(runs.c.id == rid).values(data=state))
    classify(c, headers, root + "/material-sources/" + sid + "/classification")
    with browser.new_context() as context:
        context.add_cookies(
            [{"name": "rpb_session", "value": c.cookies["rpb_session"], "url": base}]
        )
        page = context.new_page()
        page.goto(f"{base}/workspace?project={pid}")
        page.get_by_role("button", name="终稿编辑验收", exact=True).click()
        pick = page.get_by_label("综述模型")
        pick.select_option(label="个人 / fake / " + model["model_id"])
        with page.expect_response(
            lambda r: r.url.endswith("/outline/review") and r.request.method == "POST"
        ) as reviewing:
            page.get_by_role("button", name="独立审查大纲").click()
        assert reviewing.value.status == 202, reviewing.value.text()
        job = store.claim()
        assert job["operation"] == "outline_review"
        store.finish(
            job,
            {
                "review_issues": [{"description": "核对仪器范围", "suggestion": "补充依据"}],
                "chapters": [{"support_summary": "资料支撑充足", "risk_codes": []}],
                "input_dependencies": job["input_dependencies"],
            },
        )
        expect(page.get_by_text("核对仪器范围 补充依据", exact=True).first).to_be_visible()
        page.get_by_role("button", name="重新生成整份大纲").click()
        impact = page.get_by_role("dialog", name="大纲变更影响")
        expect(impact.get_by_text(chapter_id, exact=False).first).to_be_visible()
        with page.expect_response(
            lambda r: r.url.endswith("/outline/generate") and r.request.method == "POST"
        ) as generating:
            impact.get_by_role("button", name="确认重新生成整纲").click()
        assert generating.value.status == 202, generating.value.text()
        job = store.claim()
        assert job["operation"] == "outline"
        store.finish(
            job,
            {
                "title": "重写的观测综述",
                "abstract_prompt": "介绍新结构",
                "chapters": [
                    {
                        "title": "新结构",
                        "type": "方法",
                        "required": True,
                        "key_points": ["样本"],
                        "support_summary": "限于演示数据",
                        "risk_codes": ["low"],
                    }
                ],
                "review_issues": [],
                "input_dependencies": job["input_dependencies"],
            },
        )
        expect(page.get_by_role("heading", name="重写的观测综述")).to_be_visible()
        page.reload()
        page.get_by_text("保留的旧章正文").click()
        page.get_by_role("button", name="查看旧章 第一章").click()
        retained = page.get_by_role("region", name="保留的旧章", exact=True)
        expect(retained.get_by_text("观测记录。", exact=True).first).to_be_visible()
        expect(retained.get_by_text("原确认修订", exact=False)).to_be_visible()
        retained.get_by_role("button", name="查看这次审查的旧稿").click()
        historic = retained.get_by_role("complementary", name="历史稿章节侧栏")
        expect(historic.locator("pre")).to_have_text("早期观测记录。")
        expect(historic.get_by_text("旧稿修订 Legacy/Observed+1")).to_be_visible()
        expect(historic.get_by_label("未引用的重要知识资产")).to_have_count(0)
        expect(page.get_by_role("button", name="打开章节 新结构")).to_be_disabled()


@pytest.mark.usefixtures("browser_app_key")
def test_protected_final_model_bound_preview_and_components(browser_app, subject, tmp_path):
    from test_review_commands import classify
    from test_search_terms import ready

    from rpb.adapters import review_generation as g
    from rpb.adapters.review_worker import ReviewWorker

    browser, base, engine, _ = browser_app
    c, headers, root, app, _, _ = subject
    pid = UUID(root.split("/")[-1])
    model = ready(subject, materials=False)
    rid, final = seed_final(engine, pid)
    with engine.begin() as conn:
        state = conn.scalar(sa.select(runs.c.data).where(runs.c.id == rid))
        sid = state["brief_source_id"]
        lineage = {"source_ids": [sid], "source_revisions": {sid: sid}}
        chapter_id = state["outline"]["chapters"][0]["id"]
        state.update(outline_dependencies=lineage, chapter_dependencies={chapter_id: lineage})
        conn.execute(runs.update().where(runs.c.id == rid).values(data=state))
    classify(c, headers, root + "/material-sources/" + sid + "/classification")

    class Provider:
        def review_proposal(self, config, model, secret, query, evidence, authorize, system):
            with authorize():
                return (
                    {"abstract": "新摘要", "keywords": ["观测"]}
                    if system == g.FINAL_METADATA
                    else {"issues": []}
                )

    worker = ReviewWorker(app.state.review_store, tmp_path, None, Provider())
    endpoint = root + "/review-runs/" + str(rid)
    target = endpoint + "/finals/" + final["id"]
    edited = c.patch(
        target,
        headers=headers,
        json={
            "expected_revision": final["revision"],
            "markdown": MANUSCRIPT + "\n\n## 参考文献\n无\n",
        },
    )
    assert edited.status_code == 200
    revision = edited.json()["data"]["revision"]
    with browser.new_context() as context:
        context.add_cookies(
            [{"name": "rpb_session", "value": c.cookies["rpb_session"], "url": base}]
        )
        page = context.new_page()
        page.goto(f"{base}/workspace?project={pid}")
        page.get_by_role("button", name="终稿编辑验收", exact=True).click()
        page.get_by_label("综述模型").select_option(label="个人 / fake / " + model["model_id"])
        page.get_by_text("当前终稿修订资料分类：尚未确认", exact=True).click()
        page.get_by_label("终稿分类", exact=True).select_option("public")
        selector = page.get_by_label("终稿分类", exact=True)
        classification = page.locator("details").filter(has=selector)
        classification.get_by_label("分类依据").fill("测试稿仅含本项目的公开观测记录")
        classification_url = f"/{revision}/classification/confirm"
        with page.expect_response(lambda r: r.url.endswith(classification_url)) as classified:
            page.get_by_role("button", name="确认终稿分类", exact=True).click()
        assert classified.value.ok, classified.value.text()
        expect(page.get_by_text("当前终稿修订资料分类：已确认公开", exact=True)).to_be_visible()
        page.get_by_role("button", name="重新生成摘要", exact=True).click()
        confirm = page.get_by_role("group", name="确认替换终稿组件")
        expect(confirm.get_by_text(revision, exact=False)).to_be_visible()
        with page.expect_response(lambda r: r.url.endswith("/generate-components")) as result:
            confirm.get_by_role("button", name="确认替换", exact=True).click()
        assert result.value.status == 202, result.value.text()
        assert worker.run_once()
        expect(page.get_by_label("已保存的终稿正文")).to_contain_text("新摘要")
        with page.expect_response(lambda r: "/finalization-preview?" in r.url) as preview:
            page.get_by_role("button", name="查看汇总来源").click()
        assert preview.value.ok, preview.value.text()
        assert preview.value.json()["data"]["confirmations"]
        with page.expect_response(lambda r: r.url.endswith("/finalize")) as accepted:
            page.get_by_role("button", name="确认重汇总并替换当前稿").click()
        assert accepted.value.status == 202, accepted.value.text()
        assert worker.run_once()
        assert c.get(endpoint).json()["data"]["current_final_id"] != final["id"]
        assert c.get(target).json()["data"]["content"]["content"] == edited.json()["data"][
            "content"
        ]["content"].replace("初稿摘要", "新摘要")


def test_chapter_review_pages_hold_position_after_new_assessment(browser_app):
    browser, base, engine, _ = browser_app
    with browser.new_context() as context:
        page = context.new_page()
        open_project(page, base, "审查历史翻页")
        pid = UUID(parse_qs(urlparse(page.url).query)["project"][0])
        rid, final = seed_final(engine, pid)
        chapter_id = final["source_chapter_revisions"][0]["chapter_id"]
        endpoint = (
            f"{base}/api/v1/projects/{pid}/review-runs/{rid}/chapters/{chapter_id}/review-history"
        )
        ids = [str(uuid4()) for _ in range(23)]

        def append_history(new_ids):
            with engine.begin() as conn:
                data = conn.scalar(sa.select(runs.c.data).where(runs.c.id == rid))
                ch = data["chapters"][chapter_id]
                ch["review_history"].extend(
                    {
                        "id": identity,
                        "content_revision": ch["revision"],
                        "knowledge_version_id": ch["knowledge_version_id"],
                        "issues": [],
                    }
                    for identity in new_ids
                )
                conn.execute(runs.update().where(runs.c.id == rid).values(data=data))

        append_history(ids)
        compact = page.request.get(
            endpoint.removesuffix("/review-history"), params={"history_mode": "paged"}
        ).json()["data"]
        assert compact["review_count"] == len(ids) and compact["review_history"] == []
        page.reload()
        page.get_by_role("button", name="终稿编辑验收", exact=True).click()
        page.get_by_role("button", name="打开章节 第一章").click()
        with page.expect_response(lambda r: "/review-history?" in r.url) as response:
            page.get_by_role("button", name="查看审查历史").click()
        first = response.value.json()
        assert [r["id"] for r in first["data"]["items"]] == ids[:2:-1]
        cursor = first["meta"]["next_cursor"]
        append_history([str(uuid4())])
        with page.expect_response(
            lambda r: "cursor=" in r.url and "/review-history?" in r.url
        ) as response:
            page.get_by_role("button", name="加载更早的审查").click()
        second = response.value.json()
        assert [r["id"] for r in second["data"]["items"]] == ids[2::-1]
        assert not second["meta"]["has_more"]
        expect(page.get_by_role("button", name="加载更早的审查")).to_have_count(0)
        assert page.request.get(endpoint, params={"cursor": cursor + "invalid"}).status == 400
        assert page.request.get(endpoint.replace(chapter_id, str(uuid4()))).status == 404
