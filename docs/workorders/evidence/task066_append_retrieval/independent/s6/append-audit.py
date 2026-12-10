from copy import deepcopy
from unittest.mock import patch
from uuid import uuid4

from rpb.adapters import construction_append, ingestion_confirmation, paper_deduplication


def uid():
    return str(uuid4())


actor, original, new, cfg, rev = (uid() for _ in range(5))
frozen_ref = {"source": "user", "config_id": cfg}
source = f"user:{cfg}"


def term(identity, query):
    return {"term_id": identity, "confirmed_revision": rev, "content": {"query": query, "source_policy": {"mode": "all_resolvable"}}}


class Store:
    def confirmed_terms(self, conn, project, requested):
        assert [ref["term_id"] for ref in requested] == [new]
        return [term(new, "Added")]

    def retrieval_source(self, conn, run, ref):
        assert ref["config_id"] == cfg


def candidate(title):
    return {
        "id": uid(), "revision": uid(), "metadata": {"title": title},
        "screening": {"score": 8, "valid": True}, "analysis": {"prior": title},
    }


old_match, unaffected = candidate("Related"), candidate("Independent")
run = {
    "status": "waiting_user", "phase": "screening", "id": uid(), "revision": uid(),
    "project_id": uid(), "owner_id": actor, "attempt_id": uid(), "slot_epoch": 2,
    "candidate_version": {"revision": uid(), "state": "preparing"}, "candidate_revision": uid(),
    "effective_input_revision": uid(), "waiting": {"id": uid(), "revision": uid()},
    "input_snapshot": {
        "mode": "retrieval", "selected_terms": [term(original, "Original")],
        "result_limit_per_source": 5, "frozen_at": "old", "base_knowledge_version_id": "base",
        "graph_mode": "incremental",
    },
    "retrieval_confirmation": {"basis": "initial"},
    "source_results": [dict(frozen_ref, count=3)],
    "source_configs": {source: dict(frozen_ref, config={})},
    "candidates": [old_match, unaffected],
    "confirmation_secret": "fixture",
}
paper_deduplication.initialize(run, [])
before = deepcopy(run)
append = {"run_id": run["id"], "expected_revision": run["revision"], "selected_terms": [{"term_id": new, "confirmed_revision": rev}], "reason": "查询扩展"}
assert construction_append.remaining_budget(run) == {source: 2}
construction_append.accept(None, Store(), actor, None, run, append)
record = run["input_revisions"][-1]
assert record["source_revision"] == before["effective_input_revision"]
assert record["invalidated_waiting_item_id"] == before["waiting"]["id"]
assert record["affected_stages"] == ["retrieval", "screening"]
assert run["input_snapshot"] == before["input_snapshot"]
assert run["attempt_id"] != before["attempt_id"]
new_candidate = candidate("Related")
run["candidates"].append(new_candidate)
changed = paper_deduplication.extend(run, actor)
assert changed == {old_match["id"]}
assert old_match["screening_stale"] is True and old_match["analysis"] == before["candidates"][0]["analysis"]
assert unaffected == before["candidates"][1]
assert new_candidate["deduplication"]["matched_candidate_id"] == old_match["id"]
record["affected_existing_candidate_ids"] = sorted(changed)
with patch.object(ingestion_confirmation.ingestion_preview, "preview", return_value={"waiting_item": None}):
    original_digest = ingestion_confirmation.signature(run, actor, "deadline")
with patch.object(ingestion_confirmation.ingestion_preview, "preview", return_value={"waiting_item": None}):
    altered = deepcopy(run)
    altered["input_revisions"][-1]["affected_existing_candidate_ids"] = []
    altered_digest = ingestion_confirmation.signature(altered, actor, "deadline")
assert original_digest != altered_digest
print("Append preserves frozen original input, consumes current allowance, rotates attempt, tracks affected candidates only, and binds repair history in publication confirmation.")
