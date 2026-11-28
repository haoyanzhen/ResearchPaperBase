"""Classify the five authorized exact revisions, then run and verify the original final."""

import hashlib
import re
import sys
from pathlib import Path

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "d3-live-20261128")]
import browser_review
import browser_workflow as workflow

BASE = workflow.read(HERE.parent / "chapter-confirmation-20261128/live/observations.json")
INTRO = workflow.read(HERE.parent / "d3-live-20261128/reconnected/observations.json")["chapter"]
BASIS = (
    "2026-11-28 用户确认第 2–6 章这五个已保存修订均可作为公开资料供模型读取，"
    "明确授权用 27B 汇总和终审。此前用户已确认本轮测试论文均已公开。"
)
PREFIXES = ("8d3dd83b", "e434a628", "67d87d62", "131609c4", "b9f1fe7d")


def verify(page, worker, state, out, resume):
    project, run, version = state["project_id"], BASE["run"], BASE["version"]
    project_url = f"{workflow.ORIGIN}/api/v1/projects/{project}"
    root = project_url + "/review-runs/" + run
    expected = [INTRO, *[item["chapter"] for item in BASE["confirmed"]]]
    assert tuple(c["revision"].split("-")[0] for c in expected[1:]) == PREFIXES
    assert state["selection"]["model_id"] == "qwen3.8-27b"
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    button = browser_review.open_chapter(page, state, run, INTRO["title"])
    get = lambda url: workflow.envelope(page.request.get(url))
    initial = get(root)
    assert initial["latest_knowledge_version_id"] == version
    assert initial["outline"]["confirmed_revision"] == BASE["outline_revision"]
    assert len(initial["tasks"]) == BASE["task_count"] or resume
    before = {}
    records = []
    for index, saved in enumerate(expected):
        revision = saved["revision"]
        route = "/chapters/" + saved["id"]
        actual = get(root + route)
        for key in ("content", "revision", "evidence", "confirmed_revision", "trace", "review_history"):
            assert actual[key] == saved[key], (revision, key)
        before[saved["id"]] = actual
        if index == 0:
            continue
        button("打开章节 " + saved["title"]).click()
        if not actual.get("review_source_id"):
            source = workflow.command(page, route + "/source", button("为当前章节稿登记资料来源").click)
            assert source["review_source_id"] == revision
        classification = "/material-sources/" + revision + "/classification"
        source = get(project_url + classification)
        assert source["source"]["content_revision"] == revision
        if source["confirmation_status"] != "confirmed":
            form = page.locator("summary").filter(has_text="当前章节修订资料分类")
            form.click()
            page.get_by_label("章节稿分类", exact=True).select_option("public")
            form.locator("..").get_by_label("分类依据").fill(BASIS)
            source = workflow.command(page, classification + "/confirm", button("确认章节稿分类").click)
            expect(form).to_contain_text("已确认公开")
        assert source["classification"] == "public" and source["confirmation_status"] == "confirmed"
        assert source["confirmation"]["basis"] == BASIS
        records.append(source)
        workflow.save(out / "classifications.json", records)
        print("Confirmed public source", revision, flush=True)
    if out.name == "classification-only":
        assert get(root)["tasks"] == initial["tasks"]
        return

    with page.expect_response(lambda r: r.url.endswith("/finalization-preview")) as sent:
        button("查看汇总来源").click()
    preview = workflow.envelope(sent.value)
    assert not preview["blocked_reasons"], preview
    sources = {
        "outline_revision": BASE["outline_revision"],
        "chapters": [{"chapter_id": c["id"], "revision": c["revision"]} for c in expected],
    }
    assert preview["source_revisions"] == sources
    workflow.save(out / "preview.json", preview)
    task = None
    if resume:
        prior = workflow.read(workflow.HERE / resume / "admitted.json")
        task = next(x for x in initial["tasks"] if x["task_id"] == prior["task_id"])
        if task["execution_status"] == "failed":
            assert task["error"]["code"] == "CONFIG_CONNECTION_FAILED", task
            task = None
    if task is None:
        task = workflow.command(page, "/finalize", button("汇总终稿并终审").click)
    assert task["operation_id"] == "Review.Finalize" and task["knowledge_version_id"] == version
    workflow.save(out / "admitted.json", task)
    print("Finalization admitted", task["task_id"], flush=True)
    if task["execution_status"] == "queued":
        assert worker.run_once()
    terminal = get(workflow.ORIGIN + task["status_url"])
    workflow.save(out / "terminal.json", terminal)
    assert terminal["execution_status"] == "succeeded", terminal
    final_id = terminal["result_refs"][0]["id"]
    assert get(root)["current_final_id"] == final_id
    final = get(root + "/finals/" + final_id)
    workflow.save(out / "final.json", final)
    assert final["acceptance"] == "accepted" and final["acceptance_source"] == "default"
    assert final["source_outline_revision"] == sources["outline_revision"]
    assert final["source_chapter_revisions"] == sources["chapters"]
    refs = list({ref["id"]: ref for ch in expected for ref in ch["evidence"]}.values())
    assert len(refs) == 183 and final["references"] == refs and not final["citation_issues"]
    numbers = {ref["id"]: i for i, ref in enumerate(refs, start=1)}
    blocks = []
    for ch in expected:
        content = re.sub(r"\[([0-9]+)\]", lambda m: f"[{numbers[ch['evidence'][int(m[1])-1]['id']]}]",
                         ch["content"]["content"])
        blocks.append(f"## {ch['title']}\n\n{content}")
    markdown = final["content"]["content"]
    assert final["abstract"] and final["keywords"] and "## 参考文献" in markdown
    assert "\n\n".join(blocks) + "\n\n## 参考文献" in markdown
    assert len(final["review_history"]) == 1
    review = final["review_history"][0]
    assert review["content_revision"] == final["revision"] and review["knowledge_version_id"] == version
    assert all(i["source_revision"] == final["revision"] and i["resolution"] == "open" for i in review["issues"])
    ctx = page.context.browser.new_context(viewport={"width": 1450, "height": 980})
    try:
        fresh = ctx.new_page()
        fresh.on("pageerror", lambda error: errors.append(str(error)))
        browser_review.open_chapter(fresh, state, run, INTRO["title"])
        region = fresh.get_by_role("region", name="已保存终稿")
        expect(region).to_be_visible()
        assert region.locator("pre").text_content() == markdown
        for issue in review["issues"]:
            expect(region.get_by_role("region", name="终审记录")).to_contain_text(issue["description"])
        region.get_by_role("heading", name="当前修订终审 · " + version).screenshot(path=out / "review-heading.png")
        with fresh.expect_response(lambda r: "/evidence/" in r.url) as resolved:
            region.get_by_role("button", name="查看章节引用 [1]", exact=True).click()
        opened = workflow.envelope(resolved.value)
        assert opened["id"] == refs[0]["id"]
        panel = region.get_by_role("complementary", name="章节引用原文")
        expect(panel.locator("blockquote")).to_have_text(opened["excerpt"])
        panel.screenshot(path=out / "source.png")
        verified = []
        for ref in refs:
            origin = workflow.envelope(fresh.request.get(
                project_url + "/evidence/" + ref["id"],
                params={"knowledge_version_id": ref["knowledge_version_id"]},
            ))
            assert origin["id"] == ref["id"] and origin["resolution"]["integrity"] == "verified"
            verified.append(workflow.original(origin))
    finally:
        ctx.close()
    for identity, actual in before.items():
        after = get(root + "/chapters/" + identity)
        assert {k: v for k, v in after.items() if k != "review_source_id"} == {
            k: v for k, v in actual.items() if k != "review_source_id"
        }
    assert not errors, errors
    (out / "manuscript.md").write_text(markdown)
    workflow.save(out / "observations.json", {
        "run": run, "version": version, "final_id": final_id, "final_revision": final["revision"],
        "model": state["selection"]["model_id"], "task": terminal, "review": review,
        "original_citations": verified, "source_revisions": sources, "unchanged_chapters": len(before),
        "manuscript_sha256": hashlib.sha256(markdown.encode()).hexdigest(), "page_errors": errors,
    })
    print(f"Reopened final {final_id}: six chapter bodies, {len(refs)} exact original citations and "
          f"{len(review['issues'])} terminal review suggestions.", flush=True)


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
