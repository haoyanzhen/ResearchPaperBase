"""Run a real standalone review of the accepted introduction in its existing test Run."""

import json
import re
import sys
from pathlib import Path

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "manual")]
import browser_manual as manual
import browser_workflow as workflow

BASELINE = workflow.read(HERE.parent / "manual/readback-final/observations.json")
BASIS = "用户确认本次测试用论文均已公开，并授权按公开资料继续重审；核验对象为当前引言修订。"


def open_chapter(page, state, run, title):
    project = state["project_id"]
    page.goto(workflow.ORIGIN + "/workspace")
    account = workflow.read(workflow.local / "account.local.json")
    page.get_by_label("用户名或邮箱").fill(account["username"])
    page.get_by_label("密码", exact=True).fill(account["password"])
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    button("登录账号").click()
    page.locator(f'a[href="/workspace?project={project}"]').first.click()
    select = page.get_by_role("combobox", name="综述模型", exact=True)
    option = select.locator("option").filter(has_text=re.compile("qwen3.8-27b", re.I)).first
    option.wait_for(state="attached")
    assert json.loads(option.get_attribute("value")) == state["selection"]
    select.select_option(option.get_attribute("value"))
    page.get_by_role("navigation", name="已有综述").get_by_role(
        "button", name=workflow.TOPIC, exact=True
    ).first.click()
    page.wait_for_function("(id) => Object.values(localStorage).includes(id)", arg=run)
    button("打开章节 " + title).click()
    return button


def verify(page, worker, state, out, resume):
    old = BASELINE["chapter"]
    run, version = BASELINE["run"], BASELINE["version"]
    revision, chapter_id = old["revision"], old["id"]
    assert revision.startswith("84cd244f") and old["confirmed_revision"] == revision
    assert state["selection"]["model_id"] == BASELINE["model"] == "qwen3.8-27b"
    project = state["project_id"]
    path = "/chapters/" + chapter_id
    project_url = workflow.ORIGIN + "/api/v1/projects/" + project
    root = project_url + "/review-runs/" + run
    get = lambda suffix: workflow.envelope(page.request.get(root + suffix))
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    button = open_chapter(page, state, run, old["title"])
    initial = get("")
    assert initial["id"] == run and initial["latest_knowledge_version_id"] == version
    before = get(path)
    assert {k: before[k] for k in old if k not in {"confirmations", "review_history"}} == {
        k: v for k, v in old.items() if k not in {"confirmations", "review_history"}
    }
    assert before["review_history"][:len(old["review_history"])] == old["review_history"]

    task = None
    if resume:
        target = workflow.read(workflow.HERE / resume / "admitted.json")
        task = next(t for t in initial["tasks"] if t["task_id"] == target["task_id"])
        assert task["operation_id"] == "Review.ReviewChapter" and task["target"]["id"] == chapter_id
        assert len(initial["tasks"]) == BASELINE["task_count"] + 1
        if task["execution_status"] == "failed":
            assert task["error"]["code"] == "CONFIG_CONNECTION_FAILED"
            workflow.save(out / "previous-failed-task.json", task)
            task = None
    else:
        assert len(initial["tasks"]) == BASELINE["task_count"]

    if task is None:
        assert before["review_history"] == old["review_history"]
        if not before.get("review_source_id"):
            registered = workflow.command(page, path + "/source", button("为当前章节稿登记资料来源").click)
            assert registered["review_source_id"] == revision
        source_url = "/material-sources/" + revision + "/classification"
        source = workflow.envelope(page.request.get(project_url + source_url))
        assert source["source"]["content_revision"] == revision
        if source["confirmation_status"] != "confirmed":
            form = page.locator("summary").filter(has_text="当前章节修订资料分类")
            form.click()
            page.get_by_label("章节稿分类", exact=True).select_option("public")
            form.locator("..").get_by_label("分类依据").fill(BASIS)
            source = workflow.command(page, source_url + "/confirm", button("确认章节稿分类").click)
            expect(form).to_contain_text("已确认公开")
        assert source["classification"] == "public" and source["confirmation_status"] == "confirmed"
        assert source["confirmation"]["basis"] == BASIS
        workflow.save(out / "classification.json", source)
        assert get(path)["content"] == old["content"]
        task = workflow.command(page, path + "/review", button("重审当前章节").click)
        workflow.save(out / "admitted.json", task)
        assert task["operation_id"] == "Review.ReviewChapter"
        assert task["knowledge_version_id"] == version and task["target"]["id"] == chapter_id
        assert get(path)["review_history"] == old["review_history"]
        print("Review admitted for existing chapter revision", revision, flush=True)
    else:
        workflow.save(out / "admitted.json", task)

    if task["execution_status"] == "queued":
        assert worker.run_once()
    terminal = workflow.envelope(page.request.get(workflow.ORIGIN + task["status_url"]))
    workflow.save(out / "terminal.json", terminal)
    assert terminal["execution_status"] == "succeeded", terminal.get("error")
    assert get("")["tasks"][-1]["task_id"] == task["task_id"]
    after = get(path)
    assert after["review_source_id"] == revision
    assert len(after["review_history"]) == len(old["review_history"]) + 1
    assert after["review_history"][:-1] == old["review_history"]
    for k in ("content", "trace", "confirmed_revision", "revision", "evidence", "knowledge_version_id"):
        assert after[k] == old[k], k
    review = after["review_history"][-1]
    assert review["content_revision"] == revision and review["knowledge_version_id"] == version
    assert all(i["source_revision"] == revision and i["knowledge_version_id"] == version
               and i["resolution"] == "open" for i in review["issues"])

    context = page.context.browser.new_context(viewport={"width": 1440, "height": 980})
    try:
        fresh = context.new_page()
        fresh.on("pageerror", lambda error: errors.append(str(error)))
        open_chapter(fresh, state, run, old["title"])
        editor = fresh.get_by_role("textbox", name="章节正文", exact=True)
        expect(editor).to_have_value(old["content"]["content"])
        expect(fresh.get_by_text("已确认修订 " + revision, exact=True)).to_be_visible()
        history = fresh.get_by_role("region", name="章节审查记录")
        current = history.get_by_role("heading", name="当前修订审查 · " + revision).locator("..")
        expect(current).to_contain_text("审查使用知识版本 " + version)
        for issue in review["issues"]:
            expect(current).to_contain_text(issue["description"])
        for previous in old["review_history"]:
            archived = history.get_by_role("heading", name="对应旧稿 · " + previous["content_revision"]).locator("..")
            for issue in previous["issues"]:
                expect(archived).to_contain_text(issue["description"])
        fresh.get_by_role("region", name="当前章节").screenshot(path=out / "reviewed.png")
        refs, files = manual.sources(fresh, after, BASELINE, out)
    finally:
        context.close()
    assert not errors
    workflow.save(out / "observations.json", dict(
        run=run, version=version, model=BASELINE["model"], task=terminal, chapter=after,
        new_review=review, original_citations=refs, downloaded=files, page_errors=errors,
    ))
    print(f"Reopened same confirmed revision. {len(review['issues'])} new suggestions, {len(refs)} verified citations.", flush=True)


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
