"""Save the requested correction, confirm the saved revision, or read it back."""
import hashlib
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import browser_workflow as workflow


def sources(page, chapter, baseline, out):
    editor = page.get_by_role("textbox", name="章节正文", exact=True)
    numbers = sorted({int(n) for n in re.findall(r"\[(\d+)\]", editor.input_value())})
    assert numbers == list(range(1, len(chapter["evidence"]) + 1)) and numbers
    refs, files = [], {}
    for n in numbers:
        with page.expect_response(lambda r: "/evidence/" in r.url and r.request.method == "GET") as response:
            page.get_by_role("button", name=f"查看章节引用 [{n}]", exact=True).first.click()
        evidence = workflow.envelope(response.value)
        assert evidence["id"] == chapter["evidence"][n-1]["id"]
        assert evidence["knowledge_version_id"] == baseline["version"] and evidence["resolution"]["integrity"] == "verified"
        panel = page.get_by_role("complementary", name="章节引用原文")
        quote = panel.locator("blockquote")
        expect(quote).to_have_text(evidence["excerpt"])
        assert quote.text_content() == evidence["excerpt"]
        ref = workflow.original(evidence)
        if ref["paper"] not in files:
            panel.get_by_role("button", name="读取章节引用原版文件").first.click()
            with page.expect_download() as download:
                panel.get_by_role("link", name="下载章节引用原版文件").click()
            files[ref["paper"]] = hashlib.sha256(download.value.path().read_bytes()).hexdigest()
            assert files[ref["paper"]] == ref["pdf_sha256"]
            panel.screenshot(path=out/"source.png")
        refs.append(ref)
    assert refs == baseline["citations"] and files == baseline["downloaded"]
    return refs, files


def verify(page, worker, state, out, resume):
    mode = out.name
    assert mode in {"edit","confirm","readback"} or mode.startswith(("confirm-","readback-"))
    base = workflow.read(workflow.HERE/"confirmed/readback/observations.json")
    old = base["current"]
    project = state["project_id"]
    run = base["run"]
    version = base["version"]
    assert project == base["task"]["project_id"] and state["selection"]["model_id"] == base["model"]
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.goto(workflow.ORIGIN + "/workspace")
    account = workflow.read(workflow.local/"account.local.json")
    btn = lambda name: page.get_by_role("button",name=name,exact=True)
    page.get_by_label("用户名或邮箱").fill(account["username"])
    page.get_by_label("密码",exact=True).fill(account["password"])
    btn("登录账号").click()
    page.locator(f'a[href="/workspace?project={project}"]').first.click()
    url = workflow.ORIGIN + "/api/v1/projects/" + project + "/review-runs/" + run
    path = "/chapters/" + old["id"]
    get = lambda route: workflow.envelope(page.request.get(url + route))
    initial = get("")
    assert initial["id"] == run and initial["latest_knowledge_version_id"] == version
    assert initial["tasks"][-1] == base["task"] and len(initial["tasks"]) == 3
    select = page.get_by_role("combobox", name="综述模型")
    option = select.locator("option").filter(has_text=re.compile("qwen3.8-27b",re.I)).first
    option.wait_for(state="attached")
    assert json.loads(option.get_attribute("value")) == state["selection"]
    select.select_option(option.get_attribute("value"))
    page.get_by_role("navigation",name="已有综述").get_by_role("button",name=workflow.TOPIC,exact=True).first.click()
    page.wait_for_function("(id) => Object.values(localStorage).includes(id)",arg=run)
    btn("打开章节 " + old["title"]).click()
    editor = page.get_by_role("textbox",name="章节正文",exact=True)
    before = get(path)
    text = old["content"]["content"]
    assert text.count("白道耀发") == 1
    corrected = text.replace("白道耀发","白光耀发")
    if mode == "edit":
        assert all(before[k] == old[k] for k in old if k != "confirmations")
        expect(editor).to_have_value(text)
        editor.fill(corrected)
        current = workflow.command(page,path, btn("保存人工修改").click,"PATCH")
        assert current["revision"] != old["revision"] and current["confirmed_revision"] is None
        assert current["trace"]["at"] > old["trace"]["at"] and current["trace"]["actor_id"]
        workflow.save(out/"saved.json",current)
    else:
        saved = workflow.read(workflow.HERE/"manual/edit/saved.json")
        if mode.startswith("confirm"):
            assert before["revision"] == saved["revision"] and before["confirmed_revision"] is None
            expect(editor).to_have_value(corrected)
            preview = workflow.command(page,path+"/action-preview",btn("确认章节").click)
            assert preview["action"] == "confirm" and preview["subject_revision"] == saved["revision"]
            assert preview["target"] == {"type": "review_chapter", "id": old["id"]}
            assert preview["knowledge_version_id"] == version and not preview["blocked_reasons"]
            assert preview["affected_items"] == [] and get(path)["confirmed_revision"] is None
            workflow.save(out/"preview.json",{key: preview[key] for key in ("action","target","subject_revision","knowledge_version_id","risks","affected_items","blocked_reasons")})
            dialog = page.get_by_role("dialog", name="章节确认")
            dialog.screenshot(path=out/"preview.png")
            current = workflow.command(page,path+"/confirm",btn("确认当前修订").click)
            workflow.save(out/"confirmed.json",current)
        else:
            current = before
        assert current["confirmed_revision"] == saved["revision"] and current["content"] == saved["content"] and current["trace"] == saved["trace"]
    assert current["content"]["content"] == corrected and current["content"]["content_state"] == "manual_edit"
    assert current["trace"]["source_action"] == "Review.EditChapter"
    assert current["trace"]["content_revision"] == current["content"]["revision"]
    assert current["trace"]["actor_id"] == current["content"]["last_modified_by"] and current["trace"]["at"] == current["content"]["last_modified_at"]
    assert current["evidence"] == old["evidence"] and current["knowledge_version_id"] == version
    assert current["review_history"] == old["review_history"]
    page.reload()
    expect(editor).to_have_value(corrected)
    trace = page.get_by_role("region",name="当前修改记录")
    for label in ("人工修改", current["trace"]["at"],current["trace"]["actor_id"],"Review.EditChapter"):
        expect(trace).to_contain_text(label)
    hist = page.get_by_role("region", name="章节审查记录")
    for entry in current["review_history"]:
        block = hist.get_by_role("heading",name="对应旧稿 · " + entry["content_revision"]).locator("..")
        for issue in entry["issues"]:
            assert issue["source_revision"] == entry["content_revision"]
            expect(block).to_contain_text(issue["description"])
    reopened = get(path)
    assert all(reopened[k] == current[k] for k in current if k != "confirmations")
    assert get("")["tasks"] == initial["tasks"]
    if mode != "edit":
        expect(page.get_by_text("已确认修订 " + current["confirmed_revision"],exact=True)).to_be_visible()
    page.get_by_role("region",name="当前章节").screenshot(path=out/"chapter.png")
    refs,files = sources(page,current,base,out)
    assert not errors
    workflow.save(out/"observations.json",dict(run=run,version=version,model=base["model"],previous_revision=old["revision"],
        chapter=current,task_count=len(initial["tasks"]),citations=refs,downloaded=files,page_errors=errors))
    print(mode, current["revision"], current["confirmed_revision"], len(refs))


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
