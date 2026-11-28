"""Confirm only the five explicitly accepted revisions in the original Review Run."""
import sys
from pathlib import Path

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "d3-live-20261128")]
import browser_review
import browser_workflow as workflow

BASE = workflow.read(HERE.parent / "chapter-corrections-20261128/final/observations.json")
INTRO = workflow.read(HERE.parent / "d3-live-20261128/reconnected/observations.json")


def assert_preserved(current, old, confirmed):
    assert current["id"] == old["id"] and current["revision"] == old["revision"]
    assert current["confirmed_revision"] == confirmed
    for key, value in old.items():
        if key not in {"confirmations", "confirmed_revision"}:
            assert current[key] == value, key


def verify(page, worker, state, out, resume):
    project, run = state["project_id"], BASE["run"]
    root = f"{workflow.ORIGIN}/api/v1/projects/{project}/review-runs/{run}"
    get = lambda p, route="": workflow.envelope(p.request.get(root + route))
    intro = INTRO["chapter"]
    intro_route = "/chapters/" + intro["id"]
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    button = browser_review.open_chapter(page, state, run, intro["title"])
    before = get(page)
    assert before["latest_knowledge_version_id"] == BASE["version"]
    assert len(before["tasks"]) == BASE["task_count"]
    assert before["outline"]["confirmed_revision"] == before["outline"]["revision"]
    assert get(page, intro_route) == intro
    entries = before["outline"]["chapters"]
    assert len(entries) == 6 and all(e["required"] for e in entries)
    assert [e["id"] for e in entries] == [intro["id"], *[x["chapter"]["id"] for x in BASE["revised"]]]
    results = []
    for item in BASE["revised"]:
        old = item["chapter"]
        revision = old["revision"]
        route = "/chapters/" + old["id"]
        button("打开章节 " + item["title"]).click()
        current = get(page, route)
        assert_preserved(current, old, current["confirmed_revision"])
        expect(page.get_by_role("textbox", name="章节正文", exact=True)).to_have_value(old["content"]["content"])
        if current["confirmed_revision"] is None:
            preview = workflow.command(page, route + "/action-preview", button("确认章节").click)
            assert preview["action"] == "confirm" and preview["subject_revision"] == revision
            assert preview["target"] == {"type": "review_chapter", "id": old["id"]}
            assert preview["knowledge_version_id"] == BASE["version"]
            assert not preview["risks"] and not preview["blocked_reasons"] and not preview["affected_items"]
            dialog = page.get_by_role("dialog", name="章节确认")
            expect(dialog).to_contain_text(revision)
            current = workflow.command(page, route + "/confirm", button("确认当前修订").click)
        else:
            assert resume, "Unexpected preexisting confirmation"
        assert_preserved(current, old, revision)
        results.append(dict(number=item["chapter_number"], title=item["title"], chapter=current))
        workflow.save(out / "confirmed.json", results)
        print("Confirmed chapter", item["chapter_number"], revision, flush=True)

    context = page.context.browser.new_context(viewport={"width": 1440, "height": 980})
    try:
        fresh = context.new_page()
        fresh.on("pageerror", lambda e: errors.append(str(e)))
        control = browser_review.open_chapter(fresh, state, run, intro["title"])
        after = get(fresh)
        assert after["tasks"] == before["tasks"] and after["outline"] == before["outline"]
        assert after["latest_knowledge_version_id"] == BASE["version"]
        assert get(fresh, intro_route) == intro
        indexed = {c["id"]: c for c in after["chapter_summaries"]}
        assert len(indexed) == 6
        for item in results:
            chapter = item["chapter"]
            revision = chapter["revision"]
            assert indexed[chapter["id"]]["confirmed_revision"] == revision
            control("打开章节 " + item["title"]).click()
            expect(fresh.get_by_text("已确认修订 " + revision, exact=True)).to_be_visible()
            expect(fresh.get_by_role("textbox", name="章节正文", exact=True)).to_have_value(chapter["content"]["content"])
            assert_preserved(get(fresh, "/chapters/" + chapter["id"]), chapter, revision)
            fresh.get_by_role("region", name="当前章节").screenshot(path=out / f"confirmed-{item['number']}.png")
        assert indexed[intro["id"]]["confirmed_revision"] == intro["revision"]
    finally:
        context.close()
    assert not errors, errors
    workflow.save(out / "observations.json", dict(
        run=run, version=BASE["version"], outline_revision=before["outline"]["revision"],
        introduction_revision=intro["revision"], confirmed=results,
        required_confirmed=len(indexed), task_count=len(before["tasks"]), page_errors=errors,
        previous_citations_retained=sum(len(item["chapter"]["evidence"]) for item in results),
    ))
    print("All six required source revisions confirmed; task history and authorized chapter bodies unchanged.", flush=True)


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
