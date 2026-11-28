"""Apply and verify the user's two corrections on the original saved final."""

import hashlib
import sys
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "d3-live-20261128")]
import browser_review
import browser_workflow as workflow

LIVE = HERE / "live"
PRIOR = workflow.read(LIVE / "observations.json")
FINAL = workflow.read(LIVE / "final.json")
INTRO = browser_review.BASELINE["chapter"]
ABSTRACT = (
    "本文综合埃夫里斯科普（Evryscope）测光与 HARPS 光谱，讨论比邻星超级耀发的峰值亮度、"
    "时间尺度、发生率及其对比邻星 b 宜居性的潜在影响。2016 年 3 月 18 日的超级耀发在两分钟"
    "积分内的平均通量约为静息值的 38 倍，模板拟合推得瞬时峰值约为 68 倍。采用 9000 K 黑体"
    "假设得到的全波段辐射能量约为 10^33.5 erg，属于依赖模型的下限估计。将该事件纳入耀发频率"
    "分布后，高能端的发生率可能高于由低能样本外推的结果，但稀有事件的统计不确定性仍大。"
    "在类地大气等假设下，反复耀发及其伴随粒子的情景模拟显示，五年内臭氧柱密度可能减少约 "
    "90%，从而增加地表紫外辐照。上述估计受到测光时间分辨率、耀发与粒子通量的间接标度关系，"
    "以及缺少同步多波段观测的限制。"
)
KEYWORDS = ["比邻星", "超级耀发", "光学测光", "高分辨率光谱", "耀发频率分布", "比邻星 b",
            "臭氧损耗", "行星宜居性"]
NOTE = "误报：183 个编号指向同一篇 Howard 等（2018）论文中的原文片段，均已回查。单条参考文献已对应全部片段。"


def verify(page, worker, state, out, resume):
    project = f"{workflow.ORIGIN}/api/v1/projects/{state['project_id']}"
    run = project + "/review-runs/" + PRIOR["run"]
    path = run + "/finals/" + PRIOR["final_id"]
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    browser_review.open_chapter(page, state, PRIOR["run"], INTRO["title"])
    get = lambda owner, url: workflow.envelope(owner.request.get(url))
    before_run, before = get(page, run), get(page, path)
    assert before_run["current_final_id"] == FINAL["id"]
    assert before["references"] == FINAL["references"] and len(before["references"]) == 183
    chapters = {
        item["chapter_id"]: get(page, run + "/chapters/" + item["chapter_id"])
        for item in FINAL["source_chapter_revisions"]
    }
    assert all(chapters[i["chapter_id"]]["confirmed_revision"] == i["revision"]
               for i in FINAL["source_chapter_revisions"])
    finding = FINAL["review_history"][0]["issues"][0]
    assert "183 distinct numbered references" in finding["description"]
    original = FINAL["content"]["content"]
    new = original.replace(FINAL["abstract"], ABSTRACT, 1).replace(
        "、".join(FINAL["keywords"]), "、".join(KEYWORDS), 1
    )
    assert new != original
    csrf = get(page, workflow.ORIGIN + "/api/v1/auth/csrf")["csrf_token"]
    headers = {"Origin": workflow.ORIGIN, "X-CSRF-Token": csrf}
    stored_issue = before["review_history"][0]["issues"][0]
    if stored_issue["resolution"] == "open":
        assert before == FINAL
        resolve = path + "/issues/" + finding["id"] + "/resolve"
        marked = workflow.envelope(page.request.post(resolve, data={
            "expected_revision": before["revision"], "issue_revision": finding["revision"],
            "action": "ignore", "note": NOTE,
        }, headers={**headers, "Idempotency-Key": str(uuid4())}))
        assert marked["content"] == before["content"] and marked["revision"] == before["revision"]
    else:
        marked = before
    workflow.save(out / "marked.json", marked)
    if marked["revision"] == FINAL["revision"]:
        edited = workflow.envelope(page.request.patch(path, headers=headers, data={
            "expected_revision": marked["revision"], "markdown": new,
        }))
    else:
        edited = marked
    workflow.save(out / "saved.json", edited)
    assert edited["revision"] != FINAL["revision"]
    assert edited["content"]["content"] == new and edited["content"]["content_state"] == "manual_edit"
    assert edited["abstract"] == ABSTRACT and edited["keywords"] == KEYWORDS
    assert edited["references"] == FINAL["references"] and edited["citation_issues"] == []
    for key in ("id", "source_outline_revision", "source_chapter_revisions", "knowledge_version_id",
                "acceptance", "acceptance_source"):
        assert edited[key] == FINAL[key]
    assert len(edited["review_history"]) == 1
    history = edited["review_history"][0]
    assert history["content_revision"] == FINAL["revision"]
    assert history["issues"][1:] == FINAL["review_history"][0]["issues"][1:]
    result = history["issues"][0]
    assert result["id"] == finding["id"] and result["source_revision"] == finding["source_revision"]
    assert result["resolution"] == "ignored" and result["note"] == NOTE
    assert all(result[k] == finding[k] for k in ("description", "suggestion"))
    assert get(page, run)["tasks"] == before_run["tasks"]

    ctx = page.context.browser.new_context(viewport={"width": 1440, "height": 950})
    try:
        fresh = ctx.new_page()
        fresh.on("pageerror", lambda error: errors.append(str(error)))
        browser_review.open_chapter(fresh, state, PRIOR["run"], INTRO["title"])
        region = fresh.get_by_role("region", name="已保存终稿")
        expect(region).to_be_visible()
        assert region.locator("pre").text_content() == new and get(fresh, path) == edited
        review = region.get_by_role("region", name="终审记录")
        issue = review.get_by_role("paragraph").filter(has_text=finding["description"])
        expect(issue).to_contain_text("已忽略：" + NOTE)
        issue.screenshot(path=out / "false-positive.png")
        verified = []
        for ref in edited["references"]:
            origin = workflow.envelope(fresh.request.get(project + "/evidence/" + ref["id"],
                params={"knowledge_version_id": ref["knowledge_version_id"]}))
            assert origin["resolution"]["integrity"] == "verified"
            verified.append(workflow.original(origin))
        assert verified == PRIOR["original_citations"]
        for identity, saved in chapters.items():
            assert get(fresh, run + "/chapters/" + identity) == saved
    finally:
        ctx.close()
    assert not errors
    (out / "manuscript.md").write_text(new)
    workflow.save(out / "observations.json", {
        "run": PRIOR["run"], "final_id": edited["id"], "final_revision": edited["revision"],
        "original_final_revision": FINAL["revision"], "knowledge_version": edited["knowledge_version_id"],
        "body_and_bibliography_unchanged": True, "reference_count": len(verified),
        "unchanged_chapters": len(chapters), "prior_review_unchanged_count": len(history["issues"]) - 1,
        "false_positive": result, "original_citations": verified, "page_errors": errors,
        "manuscript_sha256": hashlib.sha256(new.encode()).hexdigest(),
    })
    print(f"Saved {edited['revision']}; verified identical six chapters, 183 original locators, and one false-positive disposition.")


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
