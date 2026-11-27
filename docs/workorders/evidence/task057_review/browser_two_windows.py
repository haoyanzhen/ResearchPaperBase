"""Use the earlier disposable Review to test real tab duplication and stale saves."""
import json
import threading
import time

import uvicorn
from playwright.sync_api import expect, sync_playwright

from browser_workflow import HERE, ORIGIN, envelope, local, read, rt, save

prior = read(HERE / "live-2-reopen/observations.json")
project = prior["project"]
base = ORIGIN + "/api/v1/projects/" + project + "/review-runs"
url = base + "/" + prior["run_id"]
chapter_id = prior["selected_chapter"]
section_url = url + "/chapters/" + chapter_id
with rt.r.environment(local_configuration=True) as (_, _, app, _, _):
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
            ctx = browser.new_context(viewport={"width":1440,"height":980})
            first = ctx.new_page()
            first.goto(ORIGIN + "/workspace")
            account = read(local / "account.local.json")
            first.get_by_label("用户名或邮箱").fill(account["username"])
            first.get_by_label("密码",exact=True).fill(account["password"])
            first.get_by_role("button",name="登录账号").click()
            first.locator(f'a[href="/workspace?project={project}"]').first.click()
            index = next(i for i,x in enumerate(envelope(first.request.get(base))["items"]) if x["id"]==prior["run_id"])
            first.get_by_role("navigation",name="已有综述").get_by_role("button").nth(index).click()
            chapter = envelope(first.request.get(section_url))
            first.get_by_role("button",name="打开章节 "+chapter["title"],exact=True).click()
            editor = lambda tab: tab.get_by_role("textbox",name="章节正文",exact=True)
            btn = lambda tab,name: tab.get_by_role("button",name=name,exact=True)
            current = chapter["content"]["content"]
            a = current + "\n\n窗口甲的未提交编辑。"
            b = current + "\n\n窗口乙已核对的编辑。"
            editor(first).fill(a)
            with first.expect_popup() as popup:
                first.evaluate("window.open(location.href, '_blank')")
            second = popup.value
            expect(editor(second)).to_have_value(a)
            editor(second).fill(b)
            with second.expect_response(lambda r:r.url==section_url and r.request.method=="PATCH") as accepted:
                btn(second,"保存人工修改").click()
            saved = envelope(accepted.value)
            assert saved["content"]["content"] == b
            with first.expect_response(lambda r:r.url==section_url and r.request.method=="PATCH") as rejected:
                btn(first,"保存人工修改").click()
            assert rejected.value.status == 412
            expect(editor(first)).to_have_value(a)
            btn(first,"读取最新保存稿").click()
            compare = first.get_by_role("region",name="核对章节修订")
            expect(compare.locator("pre")).to_have_text(b)
            first.reload()
            expect(editor(first)).to_have_value(a)
            expect(compare.locator("pre")).to_have_text(b)
            save(HERE/"two-window-observations.json",
                 dict(run=prior["run_id"],chapter=chapter_id,original_revision=chapter["revision"],
                      saved_revision=saved["revision"],stale_status=rejected.value.status,
                      original_tab_restored=True,server_preserved=envelope(first.request.get(section_url))["content"]["content"]==b))
            assert envelope(first.request.get(section_url))["revision"] == saved["revision"]
            compare.screenshot(path=HERE/"two-window-comparison.png")
            browser.close()
    finally:
        server.should_exit=True
        thread.join(10)
