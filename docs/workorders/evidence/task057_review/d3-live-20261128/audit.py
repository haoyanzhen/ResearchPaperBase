"""Audit browser readback and recorded real-provider input without repeating a call."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BASE = ROOT.parent / "manual/readback-final/observations.json"
run = ROOT / sys.argv[1]


def read(path):
    return json.loads(path.read_text())


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


before = read(BASE)
after = read(run / "observations.json")
sources = read(run / "classification.json")
assert after["model"] == before["model"] == "qwen3.8-27b"
assert after["run"] == before["run"] and after["version"] == before["version"]
old, new, review = before["chapter"], after["chapter"], after["new_review"]
revision = old["revision"]
assert sources["source"]["content_revision"] == revision
assert sources["classification"] == "public" and sources["confirmation_status"] == "confirmed"
for key in ("content", "revision", "confirmed_revision", "trace", "knowledge_version_id", "evidence"):
    assert old[key] == new[key]
assert new["review_history"] == old["review_history"] + [review]
assert review["content_revision"] == revision and review["knowledge_version_id"] == before["version"]
assert after["original_citations"] == before["citations"] and after["downloaded"] == before["downloaded"]

assert not (ROOT / "first/model-calls.jsonl").exists()
failure = rows(ROOT / "first/request-events.jsonl")
assert [(e["path"], e["status"]) for e in failure] == [
    ("/v1/models", "started"), ("/v1/models", "failed")
]
raw_calls = run / "model-calls.jsonl"
chats = ([c for c in rows(raw_calls) if c["path"] == "/chat/completions"]
         if raw_calls.exists() else [read(run / "reviewed-call.json")])
assert len(chats) == 1
call = chats[0]
payload = call["request"]
assert payload["model"] == before["model"]
data = json.loads(payload["messages"][-1]["content"])
inputs = json.loads(data["question"])
assert inputs["saved_markdown"] == old["content"]["content"]
sent = inputs["original_citations"]
assert len(sent) == len(before["citations"]) == 17
for i, (entry, original) in enumerate(zip(sent, before["citations"], strict=True), start=1):
    assert entry["marker"] == f"[{i}]"
    assert entry["knowledge_version_id"] == before["version"] and entry["excerpt"] == original["quote"]
provider_issues = json.loads(call["response"]["choices"][0]["message"]["content"])["issues"]
assert provider_issues == [
    {k: issue[k] for k in ("description", "suggestion")} for issue in review["issues"]
]
events = rows(run / "request-events.jsonl")
assert not [e for e in events if e["status"] == "failed"]
tokens = call["response"]["usage"]
assert call["response"]["choices"][0]["finish_reason"] == "stop"
print(json.dumps({
    "task": after["task"]["task_id"], "model": after["model"], "chapter_revision": revision,
    "knowledge_version": before["version"], "new_issues": len(review["issues"]),
    "prior_reviews_retained": len(old["review_history"]), "verified_original_citations": len(sent),
    "verified_original_pdfs": len(after["downloaded"]), "chat_completions": len(chats),
    "new_evidence_packets": len(data["evidence"]), "usage": tokens,
    "saved_markdown_sha256": digest(inputs["saved_markdown"]), "browser_errors": after["page_errors"],
}, ensure_ascii=False, indent=2))
