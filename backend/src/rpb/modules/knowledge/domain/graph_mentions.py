"""Versioned entity identities, exact mentions and relation-local endpoint evidence."""

import copy
from dataclasses import asdict, dataclass
from typing import Any

from .graph_anchors import anchored_span, name_span
from .graph_partial import ExtractionRejected
from .graph_validation import validate_extraction

REVISION = "entity-mentions-v1"
STRUCTURED_REVISION = "entity-mentions-structures-v1"
ALL_KINDS_REVISION = "entity-mentions-v2"
ALL_KINDS_STRUCTURED_REVISION = "entity-mentions-structures-v2"
REVISIONS = {REVISION, STRUCTURED_REVISION, ALL_KINDS_REVISION, ALL_KINDS_STRUCTURED_REVISION}


@dataclass(frozen=True)
class MentionEntity:
    id: str
    kind: str
    label: str


@dataclass(frozen=True)
class Mention:
    id: str
    entity_id: str
    start: int
    end: int


@dataclass(frozen=True)
class MentionClaim:
    source: str
    target: str
    source_mention: str | None
    target_mention: str
    predicate: str
    start: int
    end: int


@dataclass(frozen=True)
class MentionExtraction:
    entities: list[MentionEntity]
    mentions: list[Mention]
    claims: list[MentionClaim]
    report: dict[str, Any]


def resolve_mentions(text, proposal, *, structure_scopes=None, mentions_all_kinds=False):
    """Only exact locations; a model's local identity declaration is not verified truth."""
    if not isinstance(proposal, dict) or set(proposal) != {"entities", "mentions", "claims"}:
        raise ValueError("invalid extraction")
    if any(not isinstance(proposal[k], list) for k in proposal):
        raise ValueError("invalid extraction")
    if any(
        len(proposal[k]) > cap for k, cap in [("entities", 100), ("mentions", 500), ("claims", 200)]
    ):
        raise ValueError("extraction limit exceeded")
    for kind in ("entities", "mentions"):
        ids = [
            x.get("id")
            for x in proposal[kind]
            if isinstance(x, dict) and isinstance(x.get("id"), str)
        ]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate local identity")
    entities, mentions, candidates, standalone, rejected = {}, {}, {}, {}, []

    def bad(kind, index, reason):
        rejected.append(dict(kind=kind, index=index, reason=reason))

    optional = {"prefix", "suffix"} | ({"structure_id"} if structure_scopes is not None else set())
    for i, e in enumerate(proposal["entities"]):
        if (
            not isinstance(e, dict)
            or set(e) != {"id", "kind", "label"}
            or not isinstance(e["id"], str)
            or not e["id"].strip()
            or e["id"] in {"asset", "chunk"}
            or not isinstance(e["kind"], str)
            or e["kind"] not in {"concept", "method", "dataset", "keyword"}
            or not isinstance(e["label"], str)
            or not e["label"].strip()
        ):
            bad("entity", i, "invalid_entity")
            continue
        entities[e["id"]] = MentionEntity(**e)
    for i, m in enumerate(proposal["mentions"]):
        try:
            if (
                not isinstance(m, dict)
                or not {"id", "entity_id", "quote"}
                <= set(m)
                <= {"id", "entity_id", "quote"} | optional
            ):
                raise ValueError("invalid mention")
            if (
                not isinstance(m["id"], str)
                or not m["id"].strip()
                or not isinstance(m["entity_id"], str)
            ):
                raise ValueError("invalid mention identity")
            entity = entities[m["entity_id"]]
            if m["quote"] != entity.label or any(
                not isinstance(m.get(k, ""), str) for k in ("prefix", "suffix")
            ):
                raise ValueError("invalid mention quotation")
            item = {k: v for k, v in m.items() if k in optional}
            item["label"] = m["quote"]
            try:
                span = anchored_span(
                    text,
                    item,
                    "label",
                    conditional=True,
                    structure_scopes=structure_scopes,
                    name_boundary=True,
                )
                standalone[m["id"]] = span
                candidates[m["id"]] = [span]
            except ValueError:
                # Only absent context with repeated legal locations may use claim witnesses.
                if m.get("prefix") or m.get("suffix"):
                    raise
                lo, hi = (
                    structure_scopes[m["structure_id"]] if "structure_id" in m else (0, len(text))
                )
                if type(lo) is not int or type(hi) is not int or not 0 <= lo < hi <= len(text):
                    raise ValueError("invalid scope")
                spans = []
                p = text.find(entity.label, lo, hi)
                while p >= 0:
                    try:
                        spans.append(
                            name_span(text, {"label": entity.label}, p, p + len(entity.label))
                        )
                    except ValueError:
                        pass
                    p = text.find(entity.label, p + 1, hi)
                if len(spans) < 2:
                    raise ValueError("missing mention")
                candidates[m["id"]] = spans
            mentions[m["id"]] = (i, m)
        except ValueError, KeyError, TypeError:
            bad("mention", i, "invalid_mention")
    provisional = []
    votes = {k: set() for k in mentions}
    for i, c in enumerate(proposal["claims"]):
        reason = "invalid_claim"
        try:
            required = {"source", "target", "target_mention", "predicate", "quote"}
            if (
                not isinstance(c, dict)
                or not required <= set(c) <= required | {"source_mention"} | optional
            ):
                raise ValueError("invalid claim")
            if not isinstance(c["source"], str) or not isinstance(c["target"], str):
                raise ValueError("invalid endpoint")
            if c["target"] not in entities or (
                c["source"] not in {"asset", "chunk"} and c["source"] not in entities
            ):
                reason = "rejected_endpoint"
                raise ValueError("rejected endpoint")
            target = entities[c["target"]]
            mid = c["target_mention"]
            if isinstance(mid, str) and mid not in mentions:
                reason = "rejected_mention"
                raise ValueError("rejected mention")
            if not isinstance(mid, str) or mentions[mid][1]["entity_id"] != target.id:
                raise ValueError("wrong target mention owner")
            mids = [mid]
            es = [target]
            if c["source"] in {"asset", "chunk"}:
                if "source_mention" in c:
                    raise ValueError("structural source has mention")
                source = c["source"]
            else:
                entity = entities[c["source"]]
                smid = c["source_mention"]
                if isinstance(smid, str) and smid not in mentions:
                    reason = "rejected_mention"
                    raise ValueError("rejected mention")
                if not isinstance(smid, str) or mentions[smid][1]["entity_id"] != entity.id:
                    raise ValueError("wrong source mention owner")
                mids.append(smid)
                es.append(entity)
                source = 1
            a, b = anchored_span(
                text, c, "quote", conditional=True, structure_scopes=structure_scopes
            )
            chosen = {}
            for identity in mids:
                spans = [s for s in candidates[identity] if a <= s[0] and s[1] <= b]
                if len(spans) != 1:
                    raise ValueError("mention not unique inside claim")
                chosen[identity] = spans[0]
            resolved = [
                dict(kind=e.kind, label=e.label, start=chosen[mid][0], end=chosen[mid][1])
                for e, mid in zip(es, mids)
            ]
            validate_extraction(
                text,
                dict(
                    entities=resolved,
                    claims=[
                        dict(
                            source=source,
                            target=0,
                            predicate=c["predicate"],
                            quote=c["quote"],
                            start=a,
                            end=b,
                        )
                    ],
                ),
                mentions_all_kinds=mentions_all_kinds,
            )
            claim = MentionClaim(
                c["source"],
                c["target"],
                c.get("source_mention"),
                c["target_mention"],
                c["predicate"],
                a,
                b,
            )
            provisional.append((i, claim, chosen))
            for mid, span in chosen.items():
                votes[mid].add(span)
        except ValueError, KeyError, TypeError:
            bad("claim", i, reason)
    conflicts = {mid for mid, spans in votes.items() if len(spans) > 1}
    claims = []
    used = dict(standalone)
    for i, c, chosen in provisional:
        if conflicts & chosen.keys():
            bad("claim", i, "conflicting_mention")
            continue
        claims.append(c)
        used.update(chosen)
    for mid, (i, m) in mentions.items():
        if mid not in used:
            bad("mention", i, "conflicting_mention" if mid in conflicts else "unresolved_mention")
    accepted_mentions = [
        Mention(mid, mentions[mid][1]["entity_id"], *span) for mid, span in used.items()
    ]
    owners = {m.entity_id for m in accepted_mentions}
    for i, e in enumerate(proposal["entities"]):
        if (
            isinstance(e, dict)
            and isinstance(e.get("id"), str)
            and e["id"] in entities
            and e["id"] not in owners
        ):
            bad("entity", i, "unsupported_entity")
    accepted_entities = [e for eid, e in entities.items() if eid in owners]
    rejected.sort(key=lambda r: ({"entity": 0, "mention": 1, "claim": 2}[r["kind"]], r["index"]))
    report = dict(
        revision=(
            ALL_KINDS_STRUCTURED_REVISION if structure_scopes is not None else ALL_KINDS_REVISION
        )
        if mentions_all_kinds
        else (STRUCTURED_REVISION if structure_scopes is not None else REVISION),
        status="partial" if rejected else "complete",
        proposed_entities=len(proposal["entities"]),
        proposed_mentions=len(proposal["mentions"]),
        proposed_claims=len(proposal["claims"]),
        accepted_entities=len(accepted_entities),
        accepted_mentions=len(accepted_mentions),
        accepted_claims=len(claims),
        resolved_mentions=[asdict(m) for m in accepted_mentions],
        rejected=rejected,
        proposal=copy.deepcopy(proposal),
    )
    if rejected and not accepted_entities and not claims:
        report["status"] = "failed"
        raise ExtractionRejected(report)
    return MentionExtraction(accepted_entities, accepted_mentions, claims, report)
