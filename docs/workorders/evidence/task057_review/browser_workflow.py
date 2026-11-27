"""Exercise the Review workspace against the original disposable joint Project."""
import argparse
import hashlib
import json
import logging
import re
import shutil
import sys
import threading
import time
from functools import cache
from pathlib import Path
from uuid import uuid4

import uvicorn
from playwright.sync_api import expect, sync_playwright
from pypdf import PdfReader

HERE = Path(__file__).resolve().parent
PREVIOUS = HERE.parent / "task056_real_eval"
JOINT = PREVIOUS / "joint-20261126"
sys.path.insert(0, str(JOINT))
from run import local, rt
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.review_worker import ReviewWorker
from vllm_capacity import EvaluatedResearchProvider

ORIGIN = "http://127.0.0.1:8765"
TOPIC = "比邻星超级耀发的光学测光与光谱观测：峰值亮度、时间尺度和观测局限"
HUMAN = "编者按：比较峰值亮度时，请分别说明积分时间和估计方法。"


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def envelope(response):
    assert response.ok, (response.status, response.url, response.text()[:700])
    return response.json()["data"]


def command(page, suffix, action, method="POST"):
    with page.expect_response(lambda r: r.url.split("?")[0].endswith(suffix) and r.request.method == method) as sent:
        action()
    return envelope(sent.value)


@cache
def frozen_pdf(name):
    pdf = PREVIOUS / "blind-20261121/sources" / (name + ".pdf")
    pages = [(n, t + "\n") for n, p in enumerate(PdfReader(pdf).pages, 1) if (t := p.extract_text()).strip()]
    return pages, "".join(t for _, t in pages), hashlib.sha256(pdf.read_bytes()).hexdigest()


def original(evidence):
    """Check the registered immutable revision and its actual PDF page/character range."""
    sources = read(JOINT / "membership-audit.json")["papers"]
    name, member = next((n,m) for n,m in sources.items() if m["text_revision"] == evidence["target"]["text_revision_id"])
    pages, text, file_digest = frozen_pdf(name)
    assert hashlib.sha256(text.encode()).hexdigest() == member["text_sha256"]
    start = evidence["locator"]["start_offset"]
    end = evidence["locator"]["end_offset"]
    assert 0 <= start < end <= len(text) and text[start:end] == evidence["excerpt"]
    offset = 0
    for number, page in pages:
        if offset <= start < end <= offset + len(page):
            return dict(paper=name, page=number, doi=member["doi"], start=start, end=end,
                        source_revision=member["text_revision"], pdf_sha256=file_digest,
                        quote=evidence["excerpt"], id=evidence["id"])
        offset += len(page)
    raise ValueError("Cross-page citation requires explicit verification")


def verify(page, worker, state, out, resume):
    release = read(JOINT / "readback.json")
    project = release["project"]
    version = release["version"]
    assert state["project_id"] == project
    records = {"project": project, "version": version, "model": state["selection"]["model_id"]}
    path = out / "observations.json"
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(ORIGIN + "/workspace")
    account = read(local / "account.local.json")
    page.get_by_label("用户名或邮箱").fill(account["username"])
    page.get_by_label("密码", exact=True).fill(account["password"])
    page.get_by_role("button", name="登录账号").click()
    page.locator(f'a[href="/workspace?project={project}"]').first.click()
    project_url = ORIGIN + "/api/v1/projects/" + project
    assert envelope(page.request.get(project_url))["default_knowledge_version_id"] == version
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    select = page.get_by_role("combobox",name=re.compile("^综述模型"))
    option = select.locator("option").filter(has_text=re.compile("qwen3.8-27b", re.I)).first
    option.wait_for(state="attached")
    value = option.get_attribute("value")
    assert json.loads(value) == state["selection"]
    select.select_option(value)
    if resume:
        records.update(read(HERE / resume / "observations.json"))
        assert records["project"] == project and records["version"] == version
        records["continued_from"] = resume
        run_url = project_url + "/review-runs/" + records["run_id"]
        get = lambda p: envelope(page.request.get(run_url + p))
        historical = get("")
        outline = historical["outline"]
        confirmed = outline
        item = next(c for c in outline["chapters"] if c["id"] == records["selected_chapter"])
        chapter_path = "/chapters/" + item["id"]
        page.get_by_role("navigation",name="已有综述").get_by_role("button",name=TOPIC,exact=True).first.click()
        assert historical["id"] in page.evaluate("Object.values(localStorage)") or page.wait_for_function(
            "(id) => Object.values(localStorage).includes(id)", arg=historical["id"]
        )
        button("打开章节 " + item["title"]).click()
        pending = records.get("pending")
        queued = records.get("queued")
    else:
        page.get_by_label("综述主题").fill(TOPIC)
        created = command(page, "/review-runs", button("生成大纲").click)
        run_id = created["run"]["id"]
        run_url = project_url + "/review-runs/" + run_id
        get = lambda p: envelope(page.request.get(run_url + p))
        records.update(run_id=run_id, first_task=created["task"]["task_id"])
        save(path, records)

        classification = page.locator("summary").filter(has_text="综述简报资料分类")
        classification.click()
        page.get_by_label("简报分类", exact=True).select_option("public")
        classification.locator("..").get_by_label("分类依据").fill("本次简报只描述已公开发表的比邻星耀发观测主题。")
        command(page, "/classification/confirm", button("确认简报分类").click)
        expect(classification).to_contain_text("已确认公开")
        assert worker.run_once()
        outline = get("")["outline"]
        assert outline and outline["knowledge_version_id"] == version and outline["chapters"]
        records.update(outline=outline, selected_chapter=outline["chapters"][0]["id"])
        save(path, records)
        button("确认大纲").click()
        commit = button("确认并开始写作")
        # Only acknowledge the displayed low-support flags of this disposable review outline.
        dialog = page.get_by_role("dialog", name="大纲确认")
        expect(dialog).to_be_visible()
        for box in dialog.get_by_role("checkbox").all():
            if box.is_visible() and not box.is_checked() and not commit.is_enabled():
                box.check()
        confirmed = command(page, "/outline/confirm", commit.click)
        assert confirmed["confirmed_revision"] and confirmed["knowledge_version_id"] == version
        item = outline["chapters"][0]
        open_chapter = button("打开章节 " + item["title"])
        open_chapter.click()
        chapter_path = "/chapters/" + item["id"]
        pending = get(chapter_path)
        assert pending["id"] == item["id"] and pending["revision"] and pending["content"] is None and pending["trace"] is None
        expect(button("生成章节草稿")).to_be_visible()
        page.screenshot(path=out/"pending.png")
        accepted = command(page, chapter_path + "/generate", button("生成章节草稿").click)
        queued = get(chapter_path)
        assert queued["content"] is None and queued["trace"] is None and queued["id"] == pending["id"]
        records.update(confirmed_revision=confirmed["confirmed_revision"], pending=pending, queued=queued)
        save(path, records)
        assert worker.run_once()
    draft = get(chapter_path)
    assert draft["id"] == item["id"]
    if pending is not None:
        assert draft["revision"] != pending["revision"]
    readback = bool(resume and "manual" in records)
    assert draft["knowledge_version_id"] == version and draft["trace"]
    assert draft["content"]["content_state"] == ("manual_edit" if readback else "agent_draft")
    if readback:
        assert draft["content"] == records["manual"]["content"] and draft["revision"] == records["manual"]["revision"]
    editor = page.get_by_role("textbox",name="章节正文",exact=True)
    records.setdefault("draft",draft)
    save(path, records)
    markdown = draft["content"]["content"]
    expect(editor).to_have_value(markdown, timeout=25000)
    markers = sorted({int(n) for n in re.findall(r"\[(\d+)\]", markdown)})
    assert markers and markers == list(range(1,len(draft["evidence"])+1))
    refs = []
    downloaded = {}
    for number in markers:
        with page.expect_response(lambda r: "/evidence/" in r.url and r.request.method == "GET") as result:
            button(f"查看章节引用 [{number}]").first.click()
        evidence = envelope(result.value)
        assert evidence["id"] == draft["evidence"][number-1]["id"]
        assert evidence["knowledge_version_id"] == version and evidence["resolution"]["integrity"] == "verified"
        panel = page.get_by_role("complementary",name="章节引用原文")
        expect(panel.locator("blockquote")).to_have_text(evidence["excerpt"],use_inner_text=False)
        assert panel.locator("blockquote").text_content() == evidence["excerpt"]
        checked = original(evidence)
        if checked["paper"] not in downloaded:
            panel.get_by_role("button",name="读取章节引用原版文件").first.click()
            with page.expect_download() as download:
                panel.get_by_role("link",name="下载章节引用原版文件").click()
            assert download.value.failure() is None
            digest = hashlib.sha256(download.value.path().read_bytes()).hexdigest()
            assert digest == checked["pdf_sha256"]
            downloaded[checked["paper"]] = digest
        refs.append(checked)
        if number == markers[0]:
            panel.screenshot(path=out/"source.png")
    records.update(confirmed_revision=confirmed["confirmed_revision"],pending=pending,queued=queued, citations=refs, downloaded_originals=downloaded)
    save(path, records)
    if readback:
        edited, saved = markdown, draft
    else:
        edited = markdown.replace("白道耀发", "白光耀发") + "\n\n" + HUMAN
        editor.fill(edited)
        saved = command(page, chapter_path, button("保存人工修改").click,"PATCH")
    assert saved["content"]["content"] == edited and saved["content"]["content_state"] == "manual_edit"
    before = get("")
    button("重新生成章节").click()
    expect(button("保留人工修改")).to_be_visible()
    page.screenshot(path=out/"overwrite-preview.png")
    button("保留人工修改").click()
    def assert_preserved():
        current = get(chapter_path)
        for key in ("id","revision","content","trace","confirmed_revision","evidence","knowledge_version_id"):
            assert current[key] == saved[key], key
    assert_preserved()
    csrf = envelope(page.request.get(ORIGIN + "/api/v1/auth/csrf"))["csrf_token"]
    denied = page.request.post(run_url + chapter_path + "/generate",
                               headers={"Origin":ORIGIN,"X-CSRF-Token":csrf,"Idempotency-Key":str(uuid4())},
                               data=dict(expected_revision=saved["revision"], model_selection=state["selection"], acknowledged_risk_ids=[]))
    assert denied.status in (409, 412, 428), (denied.status,denied.text())
    after = get("")
    assert before["tasks"] == after["tasks"]
    assert_preserved()
    page.reload()

    expect(editor).to_have_value(edited)
    page.screenshot(path=out/"preserved.png")
    assert not errors
    records.update(manual=saved, rejected=dict(status=denied.status,code=denied.json()["error"]["code"]),
                   task_count=len(after["tasks"]),author_preserved_after_reload=True,page_errors=errors)
    save(path,records)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("label")
    parser.add_argument("--resume")
    args = parser.parse_args()
    out = HERE / args.label
    out.mkdir(exist_ok=False)
    for name in ("compatibility.json","none-template-proof.json"):
        shutil.copyfile(HERE/"model-ready"/name, out/name)
    rt.OUT = out
    rt.configure_budget()
    with rt.environment() as (_, _, app, state, http):
        files = local / "knowledge-files"
        app.state.research_store.files = ImmutableFileStore(files)
        worker = ReviewWorker(app.state.review_store, files, rt.embedding_factory, EvaluatedResearchProvider(http))
        server = uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=8765,lifespan="off",access_log=False))
        thread = threading.Thread(target=server.run,daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started or not thread.is_alive(): break
                time.sleep(.05)
            assert server.started
            with sync_playwright() as pw:
                browser = pw.chromium.launch()
                page = browser.new_page(viewport={"width":1440,"height":980})
                try:
                    verify(page,worker,state,out,args.resume)
                except Exception:
                    page.screenshot(path=out/"stopped.png")
                    print(page.locator("body").inner_text()[-3500:])
                    raise
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(10)

if __name__ == "__main__":
    logging.getLogger("pypdf").setLevel(logging.ERROR)
    main()
