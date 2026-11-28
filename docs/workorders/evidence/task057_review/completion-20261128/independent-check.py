import hashlib
import json
import sys
from pathlib import Path
root=Path("docs/workorders/evidence/task057_review")
accepted=root/"finalization-d5-20261128/corrected-verified"
done=root/"completion-20261128"/sys.argv[1]
first=root/"completion-20261128"/sys.argv[2] if len(sys.argv)>2 else done
read=lambda base,name:json.loads((base/name).read_text())
accepted_obs=read(accepted,"observations.json")
final=read(accepted,"saved.json")
before=read(first,"before.json")
after=read(first,"after.json")
completion=read(first,"completion-request.json")
observed=read(done,"observations.json")
old=(accepted/"manuscript.md").read_bytes()
assert observed["final_id"]==final["id"]==after["current_final_id"]==before["current_final_id"]
assert accepted_obs["run"]==observed["run"]==before["id"]==after["id"]
assert accepted_obs["final_revision"]==observed["final_revision"]==final["revision"]
assert observed["original_run_revision"]==before["revision"]!=after["revision"]==observed["completed_run_revision"]
assert before["lifecycle_status"]=="waiting_user" and after["lifecycle_status"]==observed["completion_status"]=="succeeded"
assert before["phase"]==after["phase"]=="final"
assert before==dict(after,revision=before["revision"],lifecycle_status=before["lifecycle_status"],updated_at=before["updated_at"])
assert before["tasks"]==after["tasks"] and observed["tasks_unchanged"]==len(before["tasks"])
assert completion=={"expected_revision":before["revision"],"final_id":final["id"],"final_revision":final["revision"]}
assert {x["id"]:x["confirmed_revision"] for x in after["chapter_summaries"] if x["required"]}=={x["chapter_id"]:x["revision"] for x in final["source_chapter_revisions"]}
assert after["outline"]["confirmed_revision"]==final["source_outline_revision"]
headers=observed["response_headers"]
assert observed["filename"]==f"review-{final['id']}.md"
assert headers=={"content-type":"text/markdown; charset=utf-8",
                 "content-disposition":f"attachment; filename=\"{observed['filename']}\"",
                 "cache-control":"no-store","x-content-type-options":"nosniff"}
assert observed["bytes"]==len(old) and observed["sha256"]==hashlib.sha256(old).hexdigest()==accepted_obs["manuscript_sha256"]
assert (first/"before.md").read_bytes()==old==(done/"after.md").read_bytes()
assert observed["read_only_edit_status"]==409 and not observed["page_errors"]
assert observed["first_original_locator_checked"]==final["references"][0]["id"]==accepted_obs["original_citations"][0]["id"]
assert not any((folder/name).exists() for folder in (done,first) for name in ("model-calls.jsonl","request-events.jsonl"))
print("Same accepted manuscript bytes before and after completion, exact MIME/security headers, and original locator still valid.")
print(f"Only run revision/state/timestamp changed and {observed['tasks_unchanged']} prior tasks and six source revisions preserved; after-save 409 and no model logs.")
print(f"Accepted manuscript hash {observed['sha256']}; completed Run revision {observed['completed_run_revision']}.")
