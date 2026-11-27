"""One immutable-identity, location-only correction for entity/mention proposals."""

import copy
import json
from dataclasses import replace

from .graph_mentions import (
    ALL_KINDS_REVISION,
    ALL_KINDS_STRUCTURED_REVISION,
    REVISION,
    STRUCTURED_REVISION,
    resolve_mentions,
)
from .graph_partial import ExtractionRejected

CORRECTION_REVISION = "mention-location-correction-v1"
POLICY = {
    "revision": CORRECTION_REVISION,
    "max_corrections": 1,
    "mutable_fields": ["prefix", "suffix", "structure_id"],
    "mutable_lists": ["mentions", "claims"],
}


ALL_KINDS_CORRECTION_REVISION = "mention-location-correction-v2"
ALL_KINDS_POLICY = {**POLICY, "revision": ALL_KINDS_CORRECTION_REVISION}


def feedback(text, report, scopes=None):
    if (
        report.get("revision")
        not in (
            {STRUCTURED_REVISION, ALL_KINDS_STRUCTURED_REVISION}
            if scopes is not None
            else {REVISION, ALL_KINDS_REVISION}
        )
        or report.get("status") != "failed"
    ):
        return []
    try:
        resolve_mentions(
            text,
            report["proposal"],
            structure_scopes=scopes,
            mentions_all_kinds=report["revision"]
            in {ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION},
        )
    except ExtractionRejected as exc:
        if json.dumps(exc.report, sort_keys=True, allow_nan=False) != json.dumps(
            report, sort_keys=True, allow_nan=False
        ):
            return []
    except ValueError, KeyError, TypeError:
        return []
    else:
        return []
    p = report["proposal"]
    optional = {"prefix", "suffix"} | ({"structure_id"} if scopes is not None else set())
    try:
        entities = {e["id"]: e for e in p["entities"]}
        if not entities or not p["mentions"]:
            return []
        for e in p["entities"]:
            if (
                set(e) != {"id", "kind", "label"}
                or not isinstance(e["id"], str)
                or not e["id"].strip()
                or e["id"] in {"asset", "chunk"}
                or e["kind"] not in ("concept", "method", "dataset", "keyword")
                or not isinstance(e["label"], str)
                or not e["label"].strip()
                or e["label"] not in text
            ):
                return []
        mentions = {m["id"]: m for m in p["mentions"]}
        for m in p["mentions"]:
            if (
                not {"id", "entity_id", "quote"}
                <= set(m)
                <= {"id", "entity_id", "quote"} | optional
                or not isinstance(m["id"], str)
                or not m["id"].strip()
                or m["quote"] != entities[m["entity_id"]]["label"]
                or any(not isinstance(m[k], str) for k in optional if k in m)
            ):
                return []
        for c in p["claims"]:
            required = {"source", "target", "target_mention", "predicate", "quote"}
            if not required <= set(c) <= required | {"source_mention"} | optional or any(
                not isinstance(c[k], str) for k in c
            ):
                return []
            target = entities[c["target"]]
            source = c["source"]
            pred = c["predicate"]
            if (
                not c["quote"].strip()
                or c["quote"] not in text
                or mentions[c["target_mention"]]["entity_id"] != target["id"]
            ):
                return []
            if source in ("asset", "chunk"):
                if "source_mention" in c:
                    return []
            elif mentions[c["source_mention"]]["entity_id"] != entities[source]["id"]:
                return []
            valid = (
                (
                    pred == "mentions"
                    and source in ("asset", "chunk")
                    and target["kind"]
                    in (
                        ("concept", "keyword", "method", "dataset")
                        if report["revision"] in {ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION}
                        else ("concept", "keyword")
                    )
                )
                or (
                    pred in ("uses_method", "uses_dataset")
                    and source == "asset"
                    and target["kind"] == pred.removeprefix("uses_")
                )
                or (
                    pred == "related_to"
                    and source in entities
                    and entities[source]["kind"] in ("concept", "method", "dataset")
                    and target["kind"] in ("concept", "method", "dataset")
                )
            )
            if not valid:
                return []
    except ValueError, KeyError, TypeError:
        return []
    return copy.deepcopy(report["rejected"])


def core(p):
    return json.dumps(
        {
            k: [
                {
                    key: value
                    for key, value in x.items()
                    if k == "entities" or key not in POLICY["mutable_fields"]
                }
                for x in p[k]
            ]
            for k in ("entities", "mentions", "claims")
        },
        sort_keys=True,
        allow_nan=False,
    )


def correct(text, first, proposal, scopes=None):
    if not feedback(text, first, scopes):
        raise ValueError("correction not eligible")
    if (
        not isinstance(proposal, dict)
        or set(proposal) != {"entities", "mentions", "claims"}
        or any(
            not isinstance(v, list) or any(not isinstance(x, dict) for x in v)
            for v in proposal.values()
        )
        or core(first["proposal"]) != core(proposal)
    ):
        raise ValueError("correction changed identity or semantic proposal")

    def wrap(report):
        return {
            **copy.deepcopy(report),
            "revision": (
                ALL_KINDS_CORRECTION_REVISION
                if first["revision"] in {ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION}
                else CORRECTION_REVISION
            ),
            "validation_revision": report["revision"],
            "correction_policy": copy.deepcopy(
                ALL_KINDS_POLICY
                if first["revision"] in {ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION}
                else POLICY
            ),
            "attempts": [copy.deepcopy(first), copy.deepcopy(report)],
        }

    try:
        r = resolve_mentions(
            text,
            proposal,
            structure_scopes=scopes,
            mentions_all_kinds=first["revision"]
            in {ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION},
        )
    except ExtractionRejected as e:
        raise ExtractionRejected(wrap(e.report)) from None
    return replace(r, report=wrap(r.report))
