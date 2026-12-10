from copy import deepcopy
from uuid import uuid4

from rpb.adapters.retrieved_materials import separate, summary
from rpb.modules.account_config.application.ports import AccountError


def uuid():
    return str(uuid4())


published_id = uuid()
first, second, third = uuid(), uuid(), uuid()


def material(identity, state, match):
    return {
        "id": identity,
        "revision": uuid(),
        "availability": "download_hint",
        "deduplication": {"state": state, "matched_candidate_id": match, "matched_project_asset_id": published_id},
    }


lead = material(first, "match_existing", None)
successor = material(second, "match", first)
remaining = material(third, "match", first)
run = {
    "id": uuid(),
    "status": "waiting_user",
    "phase": "ingestion_preview",
    "input_snapshot": {"base_knowledge_version_id": "b"},
    "baseline_loaded_version_id": "b",
    "baseline_papers": [],
    "candidates": [{"id": uuid(), "analysis": "paper contents", "fixed": True}],
    "candidate_version": {"content_locked": False},
    "retrieved_materials": [lead, successor, remaining],
    "waiting": {"id": uuid(), "revision": uuid()},
    "analysis_confirmation": {"paper": "unchanged"},
    "processing_confirmation": {"paper": "unchanged"},
}
before = deepcopy(run)
body = {"run_id": run["id"], "candidate_id": lead["id"], "expected_revision": lead["revision"], "reason": "正文不同", "decision": "distinct"}
actor = uuid()
data = separate(run, lead, body, actor)
assert data["deduplication"]["matched_project_asset_id"] is None
assert data["deduplication"]["history"][-1]["matched_project_asset_id"] == published_id
assert data["deduplication"]["history"][-1]["actor_id"] == actor
assert successor["deduplication"]["state"] == "match_existing"
assert remaining["deduplication"]["matched_candidate_id"] == successor["id"]
assert run["waiting"] != before["waiting"]
for key in ("phase", "candidates", "analysis_confirmation", "processing_confirmation", "input_snapshot"):
    assert run[key] == before[key], key
assert summary(run) == {"unique_count": 1, "duplicate_count": 2, "unresolved_count": 0}

locked = deepcopy(before)
locked["candidate_version"]["content_locked"] = True
unchanged = deepcopy(locked)
try:
    separate(locked, locked["retrieved_materials"][0], body, actor)
except AccountError as exc:
    assert exc.code == "STATE_OPERATION_NOT_ALLOWED"
else:
    raise AssertionError("Locked material correction accepted")
assert locked == unchanged
print("Material correction retains paper analysis/processing in ingestion preview, re-points existing group and refuses content-locked states.")
