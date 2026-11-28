"""Verify the accepted final attachment and explicitly finish the original isolated review."""

import hashlib
import sys
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parent / "d3-live-20261128")]
import browser_review
import browser_workflow as workflow

ACCEPTED = HERE.parent / "finalization-d5-20261128" / "corrected-verified"
SNAPSHOT = workflow.read(ACCEPTED / "observations.json")
FINAL = workflow.read(ACCEPTED / "saved.json")
INTRO = browser_review.BASELINE["chapter"]


def verify(page, worker, state, out, resume):
    del worker
    project_url = f"{workflow.ORIGIN}/api/v1/projects/{state['project_id']}"
    run_url = project_url + "/review-runs/" + SNAPSHOT["run"]
    final_url = run_url + "/finals/" + SNAPSHOT["final_id"]
    download_url = final_url + "/download"
    manuscript = (ACCEPTED / "manuscript.md").read_bytes()
    revision = SNAPSHOT["final_revision"]
    filename = "review-" + SNAPSHOT["final_id"] + ".md"
    assert hashlib.sha256(manuscript).hexdigest() == SNAPSHOT["manuscript_sha256"]
    errors = []
    get = lambda owner, url: workflow.envelope(owner.request.get(url))

    def open_workspace(browser_page):
        browser_page.on("pageerror", lambda error: errors.append(str(error)))
        browser_review.open_chapter(browser_page, state, SNAPSHOT["run"], INTRO["title"])
        saved = browser_page.get_by_role("region", name="已保存终稿")
        expect(saved).to_be_visible()
        return saved

    def read_attachment(browser_page, region, name):
        with browser_page.expect_download() as download, browser_page.expect_response(
            lambda response: response.url.startswith(download_url + "?")
        ) as exact:
            region.get_by_role("button", name="下载终稿 Markdown", exact=True).click()
        response = exact.value
        assert response.request.method == "GET"
        assert response.url == download_url + "?expected_revision=" + revision
        assert response.status == 200, response.status
        transferred = response.body()
        direct = browser_page.request.get(response.url)
        actual = download.value.path().read_bytes()
        assert direct.status == 200 and direct.body() == manuscript
        assert actual == manuscript, (len(actual), hashlib.sha256(actual).hexdigest())
        if transferred != manuscript:
            print("Browser network inspection body differs from saved attachment:",
                  len(transferred), hashlib.sha256(transferred).hexdigest(), flush=True)
        headers = response.headers
        assert headers["content-type"] == "text/markdown; charset=utf-8"
        assert headers["content-disposition"] == f'attachment; filename="{filename}"'
        assert headers["cache-control"] == "no-store" and headers["x-content-type-options"] == "nosniff"
        assert download.value.suggested_filename == filename
        download.value.save_as(out / name)
        return {key: headers[key] for key in ("content-type", "content-disposition", "cache-control",
                                               "x-content-type-options")}

    region = open_workspace(page)
    before = get(page, run_url)
    assert before["current_final_id"] == FINAL["id"]
    assert get(page, final_url) == FINAL
    assert page.request.get(download_url).status == 428
    assert page.request.get(download_url, params={
        "expected_revision": SNAPSHOT["original_final_revision"],
    }).status == 412
    if not resume:
        assert before["lifecycle_status"] == "waiting_user"
        preflight_headers = read_attachment(page, region, "before.md")
        state_after_download = get(page, run_url)
        assert state_after_download == before
        workflow.save(out / "before.json", before)
        csrf = get(page, workflow.ORIGIN + "/api/v1/auth/csrf")["csrf_token"]
        request_headers = {"Origin": workflow.ORIGIN, "X-CSRF-Token": csrf}
        stale = page.request.post(run_url + "/complete", headers={
            **request_headers, "Idempotency-Key": str(uuid4()),
        }, data={
            "expected_revision": before["revision"], "final_id": FINAL["id"],
            "final_revision": SNAPSHOT["original_final_revision"],
        })
        assert stale.status == 412 and get(page, run_url) == before
        with page.expect_response(lambda r: r.url == run_url + "/complete") as complete:
            region.get_by_role("button", name="完成综述", exact=True).click()
        after = workflow.envelope(complete.value)
        workflow.save(out / "after.json", after)
        workflow.save(out / "completion-request.json", complete.value.request.post_data_json)
        assert complete.value.request.post_data_json == {
            "expected_revision": before["revision"], "final_id": FINAL["id"], "final_revision": revision,
        }
    else:
        earlier = workflow.HERE / resume
        before = workflow.read(earlier / "before.json")
        assert before["lifecycle_status"] == "waiting_user"
        assert (earlier / "before.md").read_bytes() == manuscript
        after = get(page, run_url)
        preflight_headers = None
    assert after["lifecycle_status"] == "succeeded" and after["revision"] != before["revision"]
    assert after["current_final_id"] == FINAL["id"] and after["tasks"] == before["tasks"]
    assert after["outline"] == before["outline"] and after["chapter_summaries"] == before["chapter_summaries"]
    ctx = page.context.browser.new_context(viewport={"width": 1440, "height": 950})
    try:
        fresh = ctx.new_page()
        readonly = open_workspace(fresh)
        expect(readonly.get_by_text("综述已完成，仅供阅读和下载。")).to_be_visible()
        expect(readonly.get_by_role("button", name="完成综述", exact=True)).to_have_count(0)
        expect(readonly.get_by_role("button", name="重新终审", exact=True)).to_have_count(0)
        expect(fresh.get_by_role("textbox", name="章节正文", exact=True)).to_be_disabled()
        assert get(fresh, run_url) == after and get(fresh, final_url) == FINAL
        post_headers = read_attachment(fresh, readonly, "after.md")
        if preflight_headers:
            assert preflight_headers == post_headers
        csrf = get(fresh, workflow.ORIGIN + "/api/v1/auth/csrf")["csrf_token"]
        denied = fresh.request.patch(final_url, headers={
            "Origin": workflow.ORIGIN, "X-CSRF-Token": csrf,
        }, data={"expected_revision": revision, "markdown": "Prohibited edit"})
        assert denied.status == 409
        with fresh.expect_response(lambda r: "/evidence/" in r.url) as source:
            readonly.get_by_role("button", name="查看章节引用 [1]", exact=True).click()
        evidence = workflow.envelope(source.value)
        assert workflow.original(evidence) == SNAPSHOT["original_citations"][0]
        assert get(fresh, run_url) == after and get(fresh, final_url) == FINAL
        readonly.get_by_text("综述已完成，仅供阅读和下载。").screenshot(path=out / "completed.png")
    finally:
        ctx.close()
    assert not errors
    assert not (out / "model-calls.jsonl").exists()
    workflow.save(out / "observations.json", {
        "run": after["id"], "original_run_revision": before["revision"],
        "completed_run_revision": after["revision"], "final_id": FINAL["id"],
        "final_revision": revision, "sha256": SNAPSHOT["manuscript_sha256"],
        "bytes": len(manuscript), "filename": filename, "response_headers": post_headers,
        "completion_status": after["lifecycle_status"], "tasks_unchanged": len(after["tasks"]),
        "read_only_edit_status": denied.status, "first_original_locator_checked": evidence["id"],
        "page_errors": errors,
    })
    print(f"Matched accepted final {revision} before and after completion, {len(manuscript)} bytes. "
          f"Run {after['id']} is succeeded and read-only; {len(after['tasks'])} historical tasks retained.")


if __name__ == "__main__":
    workflow.verify = verify
    workflow.main()
