"""Revision history and remaining allowances for explicit retrieval additions."""

from collections import Counter
from typing import Any
from uuid import UUID, uuid4

from rpb.adapters import paper_analysis, paper_processing, paper_screening
from rpb.adapters.llm import require_revision
from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.search_terms import now
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.terms import resolve_terms


def source_key(ref: Any) -> str:
    return f"{ref['source']}:{ref['config_id']}"


def initial_revision(run: Any) -> dict[str, Any]:
    snapshot = run["input_snapshot"]
    return {
        "revision": run["effective_input_revision"],
        "source_revision": None,
        "created_at": snapshot["frozen_at"],
        "reason": "initial",
        "input_snapshot": snapshot,
    }


def effective_snapshot(run: Any) -> Any:
    revisions = run.get("input_revisions")
    return revisions[-1]["input_snapshot"] if revisions else run.get("input_snapshot")


def remaining_budget(run: Any) -> dict[str, int]:
    used: Counter[str] = Counter()
    for result in run["source_results"]:
        used[source_key(result)] += result["count"]
    limit = run["input_snapshot"]["result_limit_per_source"]
    return {binding: max(0, limit - used[binding]) for binding in run["source_configs"]}


def can_append(run: Any) -> bool:
    return (
        run["status"] == "waiting_user"
        and run.get("phase") == "screening"
        and (run.get("input_snapshot") or {}).get("mode") == "retrieval"
        and bool(run.get("source_configs"))
        and bool(run.get("retrieval_confirmation"))
        and paper_screening.baseline_ready(run)
        and not paper_screening.content_locked(run)
        and not paper_screening.busy(run)
        and not paper_processing.busy(run)
        and not paper_analysis.busy(run)
    )


def accept(conn: Any, store: Any, actor: Any, project: Any, run: Any, body: Any) -> None:
    if not can_append(run) or str(actor) != run["owner_id"]:
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    if set(body) != {"run_id", "expected_revision", "selected_terms", "reason"}:
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    require_revision(run["revision"], body["expected_revision"])
    submitted = body["selected_terms"]
    reason = body["reason"]
    if (
        not isinstance(submitted, list)
        or not submitted
        or not isinstance(reason, str)
        or not 1 <= len(reason.strip()) <= 10000
    ):
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    snapshot = effective_snapshot(run)
    seen = {term["term_id"] for term in snapshot["selected_terms"]}
    requested = []
    for ref in submitted:
        if not isinstance(ref, dict) or set(ref) != {"term_id", "confirmed_revision"}:
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        try:
            term_id = str(UUID(ref["term_id"]))
            revision = str(UUID(ref["confirmed_revision"]))
        except ValueError, TypeError, AttributeError:
            raise AccountError("VALIDATION_FIELD_INVALID", 422) from None
        if term_id in seen:
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        seen.add(term_id)
        requested.append({"term_id": term_id, "confirmed_revision": revision})
    selected = store.confirmed_terms(conn, project, requested)
    budgets = remaining_budget(run)
    resolutions = []
    for item in selected:
        policy = item["content"]["source_policy"]
        requested_bindings = (
            [source_key(ref) for ref in policy["source_refs"]]
            if policy["mode"] == "selected"
            else list(run["source_configs"])
        )
        if any(key not in run["source_configs"] for key in requested_bindings):
            raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
        sources, rejected = [], []
        for key in requested_bindings:
            frozen = run["source_configs"][key]
            ref = {name: value for name, value in frozen.items() if name != "config"}
            try:
                store.retrieval_source(conn, run, frozen)
            except ProviderFailure as exc:
                rejected.append({**ref, "reason_code": exc.code})
            else:
                sources.append(ref)
        resolutions.append(
            {
                "term_id": item["term_id"],
                "source_policy": policy,
                "resolution": {"sources": sources, "rejected": rejected, "valid": bool(sources)},
            }
        )
    resolution = resolve_terms(resolutions)
    if not resolution["valid"]:
        raise AccountError("CONFIG_CONNECTION_FAILED", 409)
    if not any(
        budgets[source_key(ref)] for term in resolution["executable"] for ref in term["sources"]
    ):
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    queries = {term["term_id"]: term["content"]["query"] for term in selected}
    for term in resolution["executable"] + resolution["failed"]:
        term["query"] = queries[term["term_id"]]
    revision = str(uuid4())
    history = run.setdefault("input_revisions", [initial_revision(run)])
    history.append(
        {
            "revision": revision,
            "source_revision": run["effective_input_revision"],
            "created_at": now(),
            "reason": reason.strip(),
            "invalidated_waiting_item_id": run["waiting"]["id"],
            "affected_stages": ["retrieval", "screening"],
            "input_snapshot": {
                **snapshot,
                "selected_terms": [*snapshot["selected_terms"], *selected],
            },
        }
    )
    run.setdefault("retrieval_confirmation_history", []).append(run["retrieval_confirmation"])
    candidate_revision = str(uuid4())
    run["candidate_version"].update(state="preparing", revision=candidate_revision)
    run.update(
        effective_input_revision=revision,
        candidate_revision=candidate_revision,
        append_retrieval={"state": "queued", "resolution": resolution},
        attempt_id=str(uuid4()),
        phase="retrieval",
        waiting=None,
    )
