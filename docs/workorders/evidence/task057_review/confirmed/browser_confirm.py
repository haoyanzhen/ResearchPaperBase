"""Continue the accepted chapter once; --resume reads back that exact replacement."""
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import browser_workflow as workflow
from playwright.sync_api import expect


def verify(page, worker, state, out, resume):
    baseline = workflow.read(workflow.HERE / "milestone/observations.json")
    run, version, project = (baseline[k] for k in ("run_id", "version", "project"))
    old = baseline["manual"]
    assert state["project_id"] == project and state["selection"]["model_id"] == baseline["model"]
    page_errors = []
    page.on("pageerror", lambda exc: page_errors.append(str(exc)))
    page.goto(workflow.ORIGIN + "/workspace")
    account = workflow.read(workflow.local / "account.local.json")
    page.get_by_label("用户名或邮箱").fill(account["username"])
    page.get_by_label("密码", exact=True).fill(account["password"])
    btn = lambda name: page.get_by_role("button", name=name, exact=True)
    btn("登录账号").click()
    page.locator(f'a[href="/workspace?project={project}"]').first.click()
    url = workflow.ORIGIN + "/api/v1/projects/" + project + "/review-runs/" + run
    chapter = "/chapters/" + old["id"]
    get = lambda path: workflow.envelope(page.request.get(url + path))
    initial = get("")
    assert initial["id"] == run and initial["latest_knowledge_version_id"] == version
    select = page.get_by_role("combobox", name="综述模型")
    option = select.locator("option").filter(has_text=re.compile("qwen3.8-27b",re.I)).first
    option.wait_for(state="attached")
    assert json.loads(option.get_attribute("value")) == state["selection"]
    select.select_option(option.get_attribute("value"))
    page.get_by_role("navigation", name="已有综述").get_by_role("button",name=workflow.TOPIC,exact=True).first.click()
    page.wait_for_function("(id) => Object.values(localStorage).includes(id)",arg=run)
    btn("打开章节 " + old["title"]).click()
    editor = page.get_by_role("textbox",name="章节正文",exact=True)
    if not resume:
        assert get(chapter) == old and len(initial["tasks"]) == 2
        expect(editor).to_have_value(old["content"]["content"])
        manual_trace = page.get_by_role("region",name="当前修改记录")
        for value in (old["trace"]["at"],old["trace"]["actor_id"],"Review.EditChapter","人工修改"):
            expect(manual_trace).to_contain_text(value)
        btn("重新生成章节").click()
        dialog = page.get_by_role("dialog", name="覆盖人工修改")
        expect(dialog).to_contain_text("将替换当前章节正文")
        for box in dialog.get_by_role("checkbox").all():
            box.check()
        dialog.screenshot(path=out/"explicit-confirmation.png")
        task = workflow.command(page,chapter + "/generate",btn("确认替换人工修改").click)
        assert get(chapter) == old
        tasks = get("")["tasks"]
        assert len(tasks) == 3 and tasks[:2] == initial["tasks"]
        workflow.save(out/"accepted.json",dict(run=run, version=version, previous_revision=old["revision"],task=task))
        assert worker.run_once()
    current = get(chapter)
    history = current["review_history"]
    assert current["id"] == old["id"] and current["knowledge_version_id"] == version
    assert current["revision"] != old["revision"] and current["content"]["content"] != old["content"]["content"]
    assert current["content"]["content_state"] == "agent_draft"
    trace = current["trace"]
    assert trace["content_revision"] == current["content"]["revision"] == current["revision"]
    assert trace["actor_id"] is current["content"]["last_modified_by"] is None
    assert trace["source_action"] == current["content"]["source_action"] == "Review.GenerateChapter"
    assert trace["at"] == current["content"]["last_modified_at"] and trace["at"] > old["trace"]["at"]
    assert history[:-1] == old["review_history"] and history[-1]["content_revision"] == current["revision"]
    completed = get("")
    assert len(completed["tasks"]) == 3 and completed["tasks"][-1]["execution_status"] == "succeeded"
    assert completed["outline"] == initial["outline"]
    if resume:
        previous = workflow.read(workflow.HERE / resume / "accepted.json")
        assert completed["tasks"][-1]["task_id"] == previous["task"]["task_id"]
    page.reload()
    expect(editor).to_have_value(current["content"]["content"])
    section = page.get_by_role("region",name="当前章节")
    for value in ("Agent","Review.GenerateChapter","生成草稿",trace["at"],current["revision"],"对应旧稿","当前修订审查"):
        expect(section).to_contain_text(value)
    section.screenshot(path=out/"regenerated.png")
    markers = sorted({int(n) for n in re.findall(r"\[(\d+)\]",editor.input_value())})
    assert markers and markers == list(range(1, len(current["evidence"])+1))
    refs, files = [], {}
    for number in markers:
        with page.expect_response(lambda r: "/evidence/" in r.url and r.request.method == "GET") as response:
            btn(f"查看章节引用 [{number}]").first.click()
        evidence = workflow.envelope(response.value)
        assert evidence["id"] == current["evidence"][number-1]["id"]
        assert evidence["knowledge_version_id"] == version and evidence["resolution"]["integrity"] == "verified"
        panel = page.get_by_role("complementary",name="章节引用原文")
        expect(panel.locator("blockquote")).to_have_text(evidence["excerpt"])
        assert panel.locator("blockquote").text_content() == evidence["excerpt"]
        ref = workflow.original(evidence)
        if ref["paper"] not in files:
            panel.get_by_role("button",name="读取章节引用原版文件").first.click()
            with page.expect_download() as downloaded:
                panel.get_by_role("link",name="下载章节引用原版文件").click()
            digest = hashlib.sha256(downloaded.value.path().read_bytes()).hexdigest()
            assert digest == ref["pdf_sha256"]
            files[ref["paper"]] = digest
            panel.screenshot(path=out/("source-" + ref["paper"] + ".png"))
        refs.append(ref)
    assert not page_errors
    workflow.save(out/"observations.json",dict(run=run,version=version,model=baseline["model"],previous=old,current=current,
        task=completed["tasks"][-1],citations=refs,downloaded=files,chapter_display=section.inner_text(),page_errors=page_errors))
    print(f"Verified chapter {old['id']}, revision {current['revision']}, {len(refs)} citations.")


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
