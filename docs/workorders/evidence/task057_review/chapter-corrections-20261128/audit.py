"""Check the five saved corrections against the accepted drafts and editorial plan."""
import json
import re
from pathlib import Path

from editorial_plan import DECISIONS, EDITS, revised

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text())


baseline = read(HERE.parent / "chapters-20261128/format/observations.json")
first = read(HERE / "live/observations.json")
end = read(HERE / "final/observations.json")
for key in ("run", "version", "introduction_revision"):
    assert end[key] == first[key] == baseline[key]
assert end["task_count"] == first["task_count"] == baseline["after_tasks"]
assert end["page_errors"] == first["page_errors"] == []
summary = []
for n, (old, initial, result) in enumerate(zip(baseline["pending_approval"], first["revised"], end["revised"], strict=True), 2):
    old, first_chapter, saved = old["chapter"], initial["chapter"], result["chapter"]
    previous = old["content"]["content"]
    assert saved["content"]["content"] == revised(n, previous)
    assert saved["revision"] != old["revision"] and saved["confirmed_revision"] is None
    assert (saved["revision"] != first_chapter["revision"]) == (n == 5)
    assert saved["trace"]["source_action"] == "Review.EditChapter"
    assert saved["content"]["content_state"] == "manual_edit"
    assert saved["trace"]["content_revision"] == saved["revision"]
    for key in ("id", "knowledge_version_id", "evidence", "review_history"):
        assert saved[key] == old[key]
    assert re.findall(r"\[(\d+)\]", saved["content"]["content"]) == re.findall(r"\[(\d+)\]", previous)
    assert len(result["assessments"]) == len(DECISIONS[n]) == len(old["review_history"][0]["issues"])
    assert len(result["changes"]) == len(EDITS[n])
    summary.append({"chapter": n, "revision": saved["revision"], "edits": len(result["changes"]),
                    "self_review_entries": len(DECISIONS[n]), "citations": len(saved["evidence"])})
assert sum(s["citations"] for s in summary) == 167
assert sum(s["self_review_entries"] for s in summary) == 12
assert not (HERE / "live/model-calls.jsonl").exists() and not (HERE / "final/model-calls.jsonl").exists()
print(json.dumps({"unchanged_task_count": end["task_count"], "chapters": summary,
                  "model_dispatches": 0}, ensure_ascii=False, indent=2))
