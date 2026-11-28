import hashlib
import json
import re
import subprocess
from pathlib import Path

root = Path.cwd()
base = root / "docs/workorders/evidence/task057_review/completion-20261128"
task = root / "tasks/057-review-browser-workflow.md"
status = root / "docs/PROJECT_STATUS.md"
source = [
    "backend/src/rpb/adapters/review.py", "backend/src/rpb/api/review.py",
    "backend/tests/integration/test_review_final.py", "frontend/src/ReviewRuns.tsx",
    "frontend/src/ReviewRuns.test.tsx", str(task), str(status),
]
subprocess.run(["git", "diff", "--check", "--", *source], check=True)
assert "v1.259" in status.read_text().splitlines()[2]
assert "v1.24" in task.read_text().splitlines()[2]
for file in (status, task):
    assert "2026-11-28" in "\n".join(file.read_text().splitlines()[2:4])
for relative in re.findall(r"\]\(([^#)]+)\)", task.read_text().split("#### 终稿下载与显式完成验收", 1)[1]):
    assert (task.parent / relative).is_file(), relative
result = json.loads((base / "verified/observations.json").read_text())
assert result["completion_status"] == "succeeded" and result["read_only_edit_status"] == 409
assert result["final_revision"].startswith("daec91f0") and result["tasks_unchanged"] == 13
assert result["sha256"] in task.read_text()
for phase in ("before", "after"):
    data = (base / f"verified/{phase}.md").read_bytes()
    assert len(data) == result["bytes"] and hashlib.sha256(data).hexdigest() == result["sha256"]
assert json.loads((base / "independent-final-browser.summary.json").read_text())["exit_code"] == 0
assert json.loads((base / "independent-accepted-commit.summary.json").read_text())["exit_code"] == 0
manifest = {str(Path(p).resolve().relative_to(root)): hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in source}
(base / "milestone-files.json").write_text(json.dumps(manifest, indent=2) + "\n")
print("Verified document versions and links, accepted commit, exact download hashes, completed Run status and scope hashes.")
