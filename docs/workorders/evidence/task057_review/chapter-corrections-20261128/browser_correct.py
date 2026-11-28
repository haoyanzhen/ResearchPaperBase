"""Save source-checked edits on the original browser Run without a generation task."""
import hashlib
import re
import sys
from pathlib import Path

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "d3-live-20261128")]
import browser_review
import browser_workflow as workflow
from editorial_plan import DECISIONS, EDITS, revised

BASE = workflow.read(HERE.parent / "chapters-20261128/format/observations.json")
INTRO = workflow.read(HERE.parent / "d3-live-20261128/reconnected/observations.json")


def check_saved(chapter, old, desired):
    assert chapter["revision"] != old["revision"]
    assert chapter["trace"]["content_revision"] == chapter["revision"]
    assert chapter["trace"]["source_action"] == "Review.EditChapter" and chapter["trace"]["actor_id"]
    assert chapter["content"]["content"] == desired and chapter["content"]["content_state"] == "manual_edit"
    assert chapter["confirmed_revision"] is None
    assert chapter["review_source_id"] == chapter["revision"]
    for key in ("id", "knowledge_version_id", "evidence", "review_history"):
        assert chapter[key] == old[key], key
    assert not chapter["citation_issues"]


def verify(page, worker, state, out, resume):
    project, run, version = state["project_id"], BASE["run"], BASE["version"]
    root = workflow.ORIGIN + "/api/v1/projects/" + project + "/review-runs/" + run
    get = lambda route: workflow.envelope(page.request.get(root + route))
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    button = browser_review.open_chapter(page, state, run, INTRO["chapter"]["title"])
    before = get("")
    assert before["latest_knowledge_version_id"] == version
    assert len(before["tasks"]) == BASE["after_tasks"]
    assert before["outline"]["confirmed_revision"] == before["outline"]["revision"]
    intro_path = "/chapters/" + INTRO["chapter"]["id"]
    assert get(intro_path) == INTRO["chapter"]
    earlier = {}
    if resume:
        previous_results = workflow.read(workflow.HERE / resume / "saved.json")
        earlier = {item["chapter_number"]: item["chapter"] for item in previous_results}
    results = []
    for n, row in enumerate(BASE["pending_approval"], 2):
        old = row["chapter"]
        path = "/chapters/" + old["id"]
        source = old["content"]["content"]
        desired = revised(n, source)
        assert re.findall(r"\[(\d+)\]", desired) == re.findall(r"\[(\d+)\]", source)
        current = get(path)
        button("打开章节 " + row["title"]).click()
        editor = page.get_by_role("textbox", name="章节正文", exact=True)
        if current["revision"] == old["revision"]:
            for k in ("content", "evidence", "review_history", "confirmed_revision", "trace"):
                assert current[k] == old[k], k
            expect(editor).to_have_value(source)
            editor.fill(desired)
            current = workflow.command(page, path, button("保存人工修改").click, "PATCH")
        elif current["content"]["content"] != desired:
            assert n == 5 and current["revision"] == earlier[n]["revision"]
            assert all(current[k] == value for k, value in earlier[n].items() if k != "confirmations")
            expect(editor).to_have_value(current["content"]["content"])
            editor.fill(desired)
            current = workflow.command(page, path, button("保存人工修改").click, "PATCH")
        else:
            assert resume, "Unexpected preexisting chapter revision"
        check_saved(current, old, desired)
        expect(editor).to_have_value(desired)
        references = []
        for _, _, numbers in EDITS[n]:
            references.extend(numbers)
        issues = old["review_history"][0]["issues"]
        assert len(issues) == len(DECISIONS[n])
        results.append({
            "chapter_number": n, "title": row["title"], "old_revision": old["revision"],
            "chapter": current, "changes": [
                {"before": a, "after": b, "original_citations": [row["original_citations"][i - 1] for i in refs]}
                for a, b, refs in EDITS[n]
            ],
            "assessments": [{"original_issue_id": i["id"], "source_check": decision}
                            for i, decision in zip(issues, DECISIONS[n], strict=True)],
            "citations": len(current["evidence"]), "checked_for_edits": len(set(references)),
        })
        workflow.save(out / "saved.json", results)
        print(f"Saved chapter {n}, {len(EDITS[n])} source-checked edits", flush=True)

    context = page.context.browser.new_context(viewport={"width": 1440, "height": 980})
    try:
        fresh = context.new_page()
        fresh.on("pageerror", lambda e: errors.append(str(e)))
        control = browser_review.open_chapter(fresh, state, run, INTRO["chapter"]["title"])
        get_fresh = lambda route: workflow.envelope(fresh.request.get(root + route))
        assert get_fresh(intro_path) == INTRO["chapter"]
        for result, row in zip(results, BASE["pending_approval"], strict=True):
            chapter = result["chapter"]
            path = "/chapters/" + chapter["id"]
            reopened = get_fresh(path)
            assert all(reopened[k] == value for k, value in chapter.items() if k != "confirmations")
            control("打开章节 " + row["title"]).click()
            editor = fresh.get_by_role("textbox", name="章节正文", exact=True)
            expect(editor).to_have_value(chapter["content"]["content"])
            expect(fresh.get_by_role("heading", name="对应旧稿 · " + row["chapter"]["revision"])).to_be_visible()
            files = {}
            for index, previous in enumerate(row["original_citations"], 1):
                with fresh.expect_response(lambda r: "/evidence/" in r.url and r.request.method == "GET") as response:
                    control(f"查看章节引用 [{index}]").first.click()
                evidence = workflow.envelope(response.value)
                assert evidence["knowledge_version_id"] == version and evidence["resolution"]["integrity"] == "verified"
                checked = workflow.original(evidence)
                assert checked == previous
                panel = fresh.get_by_role("complementary", name="章节引用原文")
                assert panel.locator("blockquote").text_content() == previous["quote"]
                if checked["paper"] not in files:
                    panel.get_by_role("button", name="读取章节引用原版文件").first.click()
                    with fresh.expect_download() as download:
                        panel.get_by_role("link", name="下载章节引用原版文件").click()
                    files[checked["paper"]] = hashlib.sha256(download.value.path().read_bytes()).hexdigest()
                    assert files[checked["paper"]] == checked["pdf_sha256"]
            assert files == row["downloaded"]
            fresh.get_by_role("region", name="当前章节").screenshot(
                path=out / f"corrected-{result['chapter_number']}.png"
            )
        after = get_fresh("")
        assert after["tasks"] == before["tasks"] and after["outline"] == before["outline"]
    finally:
        context.close()

    assert not errors, errors
    workflow.save(out / "observations.json", {
        "run": run, "version": version, "introduction_revision": INTRO["chapter"]["revision"],
        "task_count": len(before["tasks"]), "page_errors": errors, "revised": results,
    })
    print(f"Reopened {len(results)} revised chapters and verified {sum(x['citations'] for x in results)} original citations.", flush=True)


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
