"""Verify that the exact accepted content revisions entered the finalization input set."""
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE / "live"


def read(path):
    return json.loads(path.read_text())


accepted = read(HERE.parent / "chapter-corrections-20261128/final/observations.json")
old_intro = read(HERE.parent / "d3-live-20261128/reconnected/observations.json")["chapter"]
confirmed = read(RUN / "observations.json")
assert confirmed["required_confirmed"] == 6
for key in ("run", "version", "introduction_revision", "task_count"):
    assert confirmed[key] == accepted[key]
assert confirmed["page_errors"] == accepted["page_errors"] == []
assert confirmed["confirmed"] == read(RUN / "confirmed.json")
assert not (RUN / "model-calls.jsonl").exists() and not (RUN / "request-events.jsonl").exists()
assert old_intro["revision"] == old_intro["confirmed_revision"] == confirmed["introduction_revision"]
chapters = [old_intro]
for after, before in zip(confirmed["confirmed"], accepted["revised"], strict=True):
    c, old = after["chapter"], before["chapter"]
    assert after["number"] == before["chapter_number"]
    assert c["revision"] == c["confirmed_revision"] == old["revision"]
    assert old["confirmed_revision"] is None
    assert {k: v for k, v in c.items() if k not in {"confirmed_revision", "confirmations"}} == {
        k: v for k, v in old.items() if k not in {"confirmed_revision", "confirmations"}
    }
    chapters.append(c)
assert len(chapters) == 6 and len({c["id"] for c in chapters}) == 6
assert all(c["required"] and c["knowledge_version_id"] == confirmed["version"] for c in chapters)
assert sum(len(c["evidence"]) for c in chapters) == 184
assert sum(len(c["evidence"]) for c in chapters[1:]) == confirmed["previous_citations_retained"] == 167
print(json.dumps({
    "run": confirmed["run"], "outline_revision": confirmed["outline_revision"],
    "published_version": confirmed["version"], "unchanged_task_count": confirmed["task_count"],
    "source_chapters": [{"id": c["id"], "revision": c["revision"], "version": c["knowledge_version_id"],
                         "citation_count": len(c["evidence"]),
                         "markdown_sha256": hashlib.sha256(c["content"]["content"].encode()).hexdigest()}
                        for c in chapters],
}, ensure_ascii=False, indent=2))
