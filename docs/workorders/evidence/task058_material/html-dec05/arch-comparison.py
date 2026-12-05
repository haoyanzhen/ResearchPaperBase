from pathlib import Path

root = Path("docs/workorders/evidence/task058_material/html-dec05")
baseline = {line.partition(": forbidden import ")[2] for line in (root / "arch-baseline.log").read_text().splitlines()}
candidate = (root / "arch-worktree.log").read_text().splitlines()
assert candidate and all(line.startswith("rpb/api/published_papers.py:") for line in candidate)
assert {line.partition(": forbidden import ")[2] for line in candidate} <= baseline
print(f"{len(candidate)} existing published_papers.py architecture diagnostics remain; all material upload imports satisfy the boundary.")
