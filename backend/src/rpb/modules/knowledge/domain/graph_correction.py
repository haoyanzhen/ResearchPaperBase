"""One bounded location-only correction, with replayable original evidence."""

import copy
import json
from typing import Any

from rpb.modules.knowledge.domain.graph_anchors import anchored_span
from rpb.modules.knowledge.domain.graph_partial import (
    BOUNDARY_REVISION,
    CONDITIONAL_REVISION,
    STRUCTURED_BOUNDARY_REVISION,
    STRUCTURED_REVISION,
    ExtractionRejected,
    PartialExtraction,
    resolve_partial,
)

CORRECTION_REVISION = "location-correction-v1"
CORRECTION_POLICY = {
    "revision": CORRECTION_REVISION,
    "max_corrections": 1,
    "mutable_fields": ["prefix", "suffix", "structure_id"],
}


def _core(proposal: dict) -> str:
    return json.dumps(
        {
            key: [
                {k: v for k, v in item.items() if k not in CORRECTION_POLICY["mutable_fields"]}
                for item in proposal[key]
            ]
            for key in ("entities", "claims")
        },
        sort_keys=True,
        allow_nan=False,
    )


def correction_feedback(text: str, report: dict, scopes: dict | None = None) -> list[dict]:
    """Return indexed diagnostics only when every entity failed solely on location."""
    allowed = (
        {STRUCTURED_REVISION, STRUCTURED_BOUNDARY_REVISION}
        if scopes is not None
        else {CONDITIONAL_REVISION, BOUNDARY_REVISION}
    )
    revision = report.get("revision")
    if revision not in allowed or report.get("status") != "failed":
        return []
    proposal = report["proposal"]
    try:
        resolve_partial(text, proposal, revision=revision, structure_scopes=scopes)
    except ExtractionRejected as exc:
        if json.dumps(exc.report, sort_keys=True, allow_nan=False) != json.dumps(
            report, sort_keys=True, allow_nan=False
        ):
            return []
    else:
        return []
    optional = {"prefix", "suffix"} | ({"structure_id"} if scopes is not None else set())
    feedback = []
    entities = proposal["entities"]
    if not entities:
        return []
    for name, required, quote_key in (
        ("entities", {"kind", "label"}, "label"),
        ("claims", {"source", "target", "predicate", "quote"}, "quote"),
    ):
        for index, item in enumerate(proposal[name]):
            if (
                not isinstance(item, dict)
                or not required <= set(item) <= required | optional
                or any(not isinstance(item[k], str) for k in optional if k in item)
                or not isinstance(item[quote_key], str)
                or not item[quote_key].strip()
                or item[quote_key] not in text
            ):
                return []
            if name == "entities":
                if item["kind"] not in ("concept", "method", "dataset", "keyword"):
                    return []
                try:
                    anchored_span(
                        text,
                        item,
                        quote_key,
                        conditional=True,
                        structure_scopes=scopes,
                        name_boundary=revision in {BOUNDARY_REVISION, STRUCTURED_BOUNDARY_REVISION},
                    )
                except ValueError as exc:
                    if str(exc) not in {
                        "quotation is missing or ambiguous",
                        "unknown structure identity",
                    }:
                        return []
                    feedback.append({"kind": "entity", "index": index, "reason": str(exc)})
                else:
                    return []
            else:
                source, target, predicate = item["source"], item["target"], item["predicate"]
                if type(target) is not int or not 0 <= target < len(entities):
                    return []
                kind = entities[target]["kind"]
                valid = (
                    (
                        predicate == "mentions"
                        and isinstance(source, str)
                        and source in {"asset", "chunk"}
                        and kind in {"concept", "keyword"}
                    )
                    or (
                        predicate in ("uses_method", "uses_dataset")
                        and source == "asset"
                        and kind == predicate.removeprefix("uses_")
                    )
                    or (
                        predicate == "related_to"
                        and type(source) is int
                        and 0 <= source < len(entities)
                        and entities[source]["kind"] in {"concept", "method", "dataset"}
                        and kind in {"concept", "method", "dataset"}
                    )
                )
                if not valid:
                    return []
                feedback.append({"kind": "claim", "index": index, "reason": "rejected_endpoint"})
    return feedback


def resolve_correction(
    text: str, first: dict, proposal: Any, scopes: dict | None = None
) -> PartialExtraction:
    if not correction_feedback(text, first, scopes):
        raise ValueError("correction not eligible")
    if (
        not isinstance(proposal, dict)
        or set(proposal) != {"entities", "claims"}
        or any(
            not isinstance(proposal[k], list)
            or any(not isinstance(item, dict) for item in proposal[k])
            for k in proposal
        )
        or _core(first["proposal"]) != _core(proposal)
    ):
        raise ValueError("correction changed semantic proposal")
    try:
        result = resolve_partial(
            text, proposal, revision=first["revision"], structure_scopes=scopes
        )
    except ExtractionRejected as exc:
        raise ExtractionRejected(_report(first, exc.report)) from None
    return PartialExtraction(result.entities, result.claims, _report(first, result.report))


def _report(first: dict, second: dict) -> dict:
    return {
        **copy.deepcopy(second),
        "revision": CORRECTION_REVISION,
        "validation_revision": second["revision"],
        "correction_policy": copy.deepcopy(CORRECTION_POLICY),
        "attempts": [copy.deepcopy(first), copy.deepcopy(second)],
    }


def replay_report(text: str, report: dict, scopes: dict | None = None) -> PartialExtraction:
    from .graph_mentions import ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION, resolve_mentions
    from .graph_mentions import REVISION as MR
    from .graph_mentions import STRUCTURED_REVISION as MS
    from .mention_correction import ALL_KINDS_CORRECTION_REVISION, correct
    from .mention_correction import CORRECTION_REVISION as MC

    if report["revision"] in {MC, ALL_KINDS_CORRECTION_REVISION}:
        if not isinstance(report.get("attempts"), list) or len(report["attempts"]) != 2:
            raise ValueError("invalid mention correction attempts")
        result = correct(text, report["attempts"][0], report["proposal"], scopes)
    elif report["revision"] in {MR, MS, ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION}:
        if (report["revision"] in {MS, ALL_KINDS_STRUCTURED_REVISION}) != (scopes is not None):
            raise ValueError("mention scope revision mismatch")
        result = resolve_mentions(
            text,
            report["proposal"],
            structure_scopes=scopes,
            mentions_all_kinds=report["revision"]
            in {ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION},
        )
    elif report["revision"] == CORRECTION_REVISION:
        attempts = report.get("attempts")
        if (
            not isinstance(attempts, list)
            or len(attempts) != 2
            or any(not isinstance(attempt, dict) for attempt in attempts)
        ):
            raise ValueError("invalid correction attempts")
        result = resolve_correction(text, report["attempts"][0], report["proposal"], scopes)
    else:
        result = resolve_partial(
            text, report["proposal"], revision=report["revision"], structure_scopes=scopes
        )
    if "evidence_row_normalization" in report:
        from .evidence_first_prompt import normalize_rows

        if scopes is not None or report["revision"] not in (
            ALL_KINDS_REVISION,
            ALL_KINDS_CORRECTION_REVISION,
        ):
            raise ValueError("unexpected evidence-row audit")
        expanded, audit = normalize_rows(
            {"rows": report["evidence_row_normalization"]["input_rows"]}
        )
        initial = (
            report["attempts"][0] if report["revision"] == ALL_KINDS_CORRECTION_REVISION else report
        )
        if expanded != initial["proposal"]:
            raise ValueError("evidence rows do not reproduce the proposal")
        result.report["evidence_row_normalization"] = audit
    if json.dumps(result.report, sort_keys=True, allow_nan=False) != json.dumps(
        report, sort_keys=True, allow_nan=False
    ):
        raise ValueError("report differs")
    return result
