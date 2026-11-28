import hashlib
import json
import re
from pathlib import Path
root=Path("docs/workorders/evidence/task057_review/finalization-d5-20261128")
read=lambda d,n:json.loads((root/d/n).read_text())
old=read("live","final.json")
basis=read("live","observations.json")
marked=read("corrected","marked.json")
new=read("corrected-verified","saved.json")
assert new==read("corrected","saved.json")
assert old["revision"]==marked["revision"]!=new["revision"]
for field in old.keys()-{"review_history","issues"}:
    assert marked[field]==old[field],field
old_review,=old["review_history"]
marked_review,=marked["review_history"]
new_review,=new["review_history"]
assert marked_review==new_review
assert {k:v for k,v in old_review.items() if k!="issues"}=={k:v for k,v in new_review.items() if k!="issues"}
assert old_review["content_revision"]==old["revision"]
assert old_review["issues"][1:]==new_review["issues"][1:]
before=old_review["issues"][0]
after=new_review["issues"][0]
assert before["id"]==after["id"] and before["source_revision"]==after["source_revision"]==old["revision"]
assert all(before[key]==after[key] for key in ("knowledge_version_id","description","suggestion"))
assert before["resolution"]=="open" and after["resolution"]=="ignored"
assert after["note"].startswith("误报：183 个编号指向同一篇")
assert after["revision"]!=before["revision"] and after["actor_id"] and after["resolved_at"]
assert marked["issues"]==[after,*old["issues"][1:]]
for key in ("id","source_outline_revision","source_chapter_revisions","knowledge_version_id","acceptance","acceptance_source","references"):
    assert old[key]==new[key],key
assert new["trace"]["source_action"]=="Review.EditFinal" and new["trace"]["actor_id"]
assert new["trace"]["content_revision"]==new["revision"]==new["content"]["revision"]==new["review_source_id"]
assert new["content"]["content_state"]=="manual_edit"
assert not new["citation_issues"] and not new["issues"]
assert re.search("[一-鿿]",new["abstract"]) and all(re.search("[一-鿿]",word) for word in new["keywords"])
before_md=old["content"]["content"]
after_md=new["content"]["content"]
leading="\n\n## 摘要\n\n"
keyword="\n\n## 关键词\n\n"
old_prefix,before_md=before_md.split(leading,1)
new_prefix,after_md=after_md.split(leading,1)
assert old_prefix==new_prefix
abstract_before,body_before=before_md.split(keyword,1)
abstract_after,body_after=after_md.split(keyword,1)
assert abstract_before==old["abstract"] and abstract_after==new["abstract"]
keywords_before,body_before=body_before.split("\n\n",1)
keywords_after,body_after=body_after.split("\n\n",1)
assert keywords_before=="、".join(old["keywords"]) and keywords_after=="、".join(new["keywords"])
assert body_before==body_after
print("Compared exact saved snapshots: Chinese metadata only, exact six source revisions and bibliography, original historical review retained with one ignored disposition.")
observed=read("corrected-verified","observations.json")
assert observed["run"]==basis["run"] and observed["final_id"]==old["id"]
assert observed["original_final_revision"]==old["revision"] and observed["final_revision"]==new["revision"]
assert observed["false_positive"]==after and observed["original_citations"]==basis["original_citations"]
assert observed["reference_count"]==len(new["references"])==183
assert observed["body_and_bibliography_unchanged"] and observed["unchanged_chapters"]==6
assert observed["prior_review_unchanged_count"]==5 and not observed["page_errors"]
md=new["content"]["content"]
assert (root/"corrected-verified/manuscript.md").read_text()==md
assert hashlib.sha256(md.encode()).hexdigest()==observed["manuscript_sha256"]
assert not any((root/folder/p).exists() for folder in ("corrected","corrected-verified") for p in ("model-calls.jsonl","request-events.jsonl"))
print(f"Fresh browser evidence matches saving and all 183 exact origin records, no model logs. Corrected SHA-256 {observed['manuscript_sha256']}")
