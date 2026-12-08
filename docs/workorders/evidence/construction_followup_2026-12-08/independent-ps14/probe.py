from copy import deepcopy

from rpb.adapters.runs import transition


def scenario(proof, protection=None, status="cancelled"):
    candidate = {
        "deduplication": {"state": "distinct"},
        "screening": {"valid": True},
        "metadata": {"abstract": "source text"},
    }
    if protection == "manual history":
        candidate["screening_history"] = [{"state": "manual_edit"}]
    if protection == "processing":
        candidate["processing"] = {"state": "available"}
    if protection == "files":
        candidate["document_refs"] = ["candidate-file"]
    if protection == "analysis":
        candidate["analysis_state"] = "confirmed"
    if protection == "dedup history":
        candidate["deduplication"]["history"] = [{"decision": "manual"}]
    old_candidates = [candidate]
    old_jobs = {
        "finished": {"state": "succeeded", "input": {"abstract": "copy"}, "results": ["score copy"], "events": []},
        "running": {"state": "running", "input": {"abstract": "copy"}, "results": [], "events": []},
        "queued": {"state": "queued", "input": {"abstract": "copy"}, "results": [], "events": []},
    }
    run = {
        "status": "waiting_user", "phase": "screening", "candidates": deepcopy(old_candidates),
        "candidate_version": {"state": "preparing"}, "scoring_jobs": deepcopy(old_jobs),
        "events": [],
    }
    if proof:
        run["retrieval_confirmation"] = {"candidate_revision": "confirmed"}
    transition(run, status)
    if status != "cancelled":
        assert run["candidates"] == old_candidates
        assert run["scoring_jobs"] == old_jobs
        return
    assert run["candidate_version"]["state"] == "discarded"
    assert run["screening_summary"]["valid_count"] == run["deduplication_summary"]["unique_count"] == 1
    assert run["candidates"] == (old_candidates if proof or protection else [])
    assert ("retrieval_confirmation" in run) is proof
    for name, job in run["scoring_jobs"].items():
        assert job["state"] == ("cancelled" if name in {"queued", "running"} else "succeeded")
        assert bool(job["events"]) == (name in {"queued", "running"})
        assert job["input"] == (old_jobs[name]["input"] if protection else {})
        assert job["results"] == (old_jobs[name]["results"] if protection else [])
    assert ("cleaned_candidate_count" in run) == (not proof and not protection)


for proof in [False, True]:
    for protection in [None, "manual history", "processing", "files", "analysis", "dedup history"]:
        scenario(proof, protection)
for status in ["waiting_user", "failed", "succeeded"]:
    scenario(True, status=status)
print("15 transition scenarios passed")
