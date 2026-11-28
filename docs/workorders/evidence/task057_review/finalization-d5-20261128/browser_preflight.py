"""Read the existing test Run with the finalization browser entry point."""

import sys
from pathlib import Path

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "d3-live-20261128")]
import browser_review
import browser_workflow as workflow

BASE = workflow.read(HERE.parent / "chapter-confirmation-20261128/live/observations.json")
INTRO = browser_review.BASELINE["chapter"]


def verify(page, worker, state, out, resume):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    button = browser_review.open_chapter(page, state, BASE["run"], INTRO["title"])
    project = f"{workflow.ORIGIN}/api/v1/projects/{state['project_id']}"
    root = project + "/review-runs/" + BASE["run"]
    get = lambda url: workflow.envelope(page.request.get(url))
    run = get(root)
    assert run["latest_knowledge_version_id"] == BASE["version"]
    assert run["current_final_id"] is None
    assert len(run["tasks"]) == BASE["task_count"]
    with page.expect_response(lambda r: r.url.endswith("/finalization-preview")) as sent:
        button("查看汇总来源").click()
    preview = workflow.envelope(sent.value)
    assert preview["blocked_reasons"] == ["CHAPTER_SOURCE_RESTRICTED"], preview
    expected = [INTRO, *[item["chapter"] for item in BASE["confirmed"]]]
    assert preview["source_revisions"] == {
        "outline_revision": BASE["outline_revision"],
        "chapters": [{"chapter_id": c["id"], "revision": c["revision"]} for c in expected],
    }
    for saved in expected:
        actual = get(root + "/chapters/" + saved["id"])
        for key in ("revision", "confirmed_revision", "content", "evidence"):
            assert actual[key] == saved[key]
    expect(button("汇总终稿并终审")).to_be_disabled()
    expect(page.get_by_text("已确认必需章节 6 / 6")).to_be_visible()
    page.get_by_role("region", name="综述终稿").screenshot(path=out / "preflight.png")
    assert get(root)["tasks"] == run["tasks"] and not errors
    workflow.save(out / "observations.json", {
        "run": run["id"], "knowledge_version": run["latest_knowledge_version_id"],
        "preview": preview, "unchanged_chapters": len(expected), "task_count": len(run["tasks"]),
        "submit_disabled": True, "page_errors": errors,
    })
    print("Six exact confirmed revisions preserved; browser blocks dispatch for restricted chapter sources.")


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
