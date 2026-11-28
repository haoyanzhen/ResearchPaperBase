"""Generate the five pending chapters in the accepted review's existing Run."""
import hashlib
import re
import sys
from pathlib import Path

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "d3-live-20261128")]
import browser_review
import browser_workflow as workflow

BASELINE = workflow.read(HERE.parent / "d3-live-20261128/reconnected/observations.json")


def verify(page, worker, state, out, resume):
    accepted = BASELINE["chapter"]
    run, version = BASELINE["run"], BASELINE["version"]
    assert state["selection"]["model_id"] == BASELINE["model"]
    url = workflow.ORIGIN + "/api/v1/projects/" + state["project_id"] + "/review-runs/" + run
    get = lambda route: workflow.envelope(page.request.get(url + route))
    failures = []
    page.on("pageerror", lambda e: failures.append(str(e)))
    button = browser_review.open_chapter(page, state, run, accepted["title"])
    base = get("")
    assert base["latest_knowledge_version_id"] == version
    outline = base["outline"]
    assert outline["revision"] == outline["confirmed_revision"]
    plans = outline["chapters"]
    assert len(plans) == 6 and all(p["required"] for p in plans)
    assert plans[0]["id"] == accepted["id"]
    initial = get("/chapters/" + accepted["id"])
    assert initial == accepted
    if resume:
        workflow.read(workflow.HERE / resume / "initial.json")
    workflow.save(out / "initial.json", base)
    records = []
    for plan in plans[1:]:
        chapter_path = "/chapters/" + plan["id"]
        button("打开章节 " + plan["title"]).click()
        draft = get(chapter_path)
        if draft["content"] is None:
            assert draft["trace"] is None and draft["confirmed_revision"] is None
            pending = [t for t in get("")["tasks"] if
                       t["target"]["id"] == plan["id"] and t["execution_status"] == "queued"]
            if pending:
                assert resume and len(pending) == 1
                task = pending[0]
            else:
                task = workflow.command(page, chapter_path + "/generate", button("生成章节草稿").click)
                workflow.save(out / ("admitted-" + str(plan["order"]) + ".json"), task)
                assert task["target"]["id"] == plan["id"] and task["knowledge_version_id"] == version
            print("Processing chapter", plan["order"] + 1, plan["title"], flush=True)
            assert worker.run_once()
            terminal = workflow.envelope(page.request.get(workflow.ORIGIN + task["status_url"]))
            workflow.save(out / ("terminal-" + str(plan["order"]) + ".json"), terminal)
            assert terminal["execution_status"] == "succeeded", terminal
            draft = get(chapter_path)
        else:
            assert resume
        editor = page.get_by_role("textbox", name="章节正文", exact=True)
        expect(editor).to_have_value(draft["content"]["content"], timeout=20000)
        assert draft["content"]["content_state"] == "agent_draft"
        assert draft["confirmed_revision"] is None and draft["knowledge_version_id"] == version
        assert draft["review_history"][-1]["content_revision"] == draft["revision"]
        assert draft["review_history"][-1]["knowledge_version_id"] == version
        numbers = sorted({int(n) for n in re.findall(r"\[(\d+)\]", editor.input_value())})
        assert numbers == list(range(1, len(draft["evidence"]) + 1)) and numbers
        refs, files = [], {}
        for number in numbers:
            with page.expect_response(lambda r: "/evidence/" in r.url and r.request.method == "GET") as result:
                button(f"查看章节引用 [{number}]").first.click()
            evidence = workflow.envelope(result.value)
            assert evidence["id"] == draft["evidence"][number - 1]["id"]
            assert evidence["knowledge_version_id"] == version
            assert evidence["resolution"]["integrity"] == "verified"
            panel = page.get_by_role("complementary", name="章节引用原文")
            expect(panel.locator("blockquote")).to_have_text(evidence["excerpt"])
            checked = workflow.original(evidence)
            if checked["paper"] not in files:
                panel.get_by_role("button", name="读取章节引用原版文件").first.click()
                with page.expect_download() as downloaded:
                    panel.get_by_role("link", name="下载章节引用原版文件").click()
                files[checked["paper"]] = hashlib.sha256(downloaded.value.path().read_bytes()).hexdigest()
                assert files[checked["paper"]] == checked["pdf_sha256"]
            refs.append(checked)
        page.get_by_role("region", name="当前章节").screenshot(path=out / f"chapter-{plan['order'] + 1}.png")
        records.append(dict(title=plan["title"], chapter=draft, original_citations=refs, downloaded=files))
        workflow.save(out / "progress.json", records)
        print("Verified chapter", plan["order"] + 1, len(refs), "original citations", flush=True)
    page.reload()
    expect(page.get_by_role("textbox", name="章节正文", exact=True)).to_have_value(records[-1]["chapter"]["content"]["content"])
    final = get("")
    assert final["outline"] == outline and final["latest_knowledge_version_id"] == version
    assert get("/chapters/" + accepted["id"]) == accepted
    for result in records:
        chapter = result["chapter"]
        assert get("/chapters/" + chapter["id"])["revision"] == chapter["revision"]
    assert not failures, failures
    workflow.save(out / "observations.json", dict(
        run=run, version=version, model=BASELINE["model"], pending_approval=records,
        introduction_revision=accepted["revision"], original_chapter_count=len(plans),
        before_tasks=len(base["tasks"]), after_tasks=len(final["tasks"]), page_errors=failures,
    ))


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
