"""Retain individually supported proposals with dependency-aware rejection records."""

import copy
from dataclasses import asdict, dataclass
from typing import Any

from rpb.modules.knowledge.domain.graph_anchors import anchored_span, resolve_extraction
from rpb.modules.knowledge.domain.graph_validation import Claim, Entity, validate_extraction


@dataclass(frozen=True)
class PartialExtraction:
    entities: list[Entity]
    claims: list[Claim]
    report: dict[str, Any]


class ExtractionRejected(ValueError):
    def __init__(self, report: dict[str, Any]):
        super().__init__("all semantic items rejected")
        self.report = report


LEGACY_REVISION = "partial-items-v1"
CONDITIONAL_REVISION = "partial-items-v2"
STRUCTURED_REVISION = "partial-items-v3"
BOUNDARY_REVISION = "partial-items-v4"
STRUCTURED_BOUNDARY_REVISION = "partial-items-v5"


def resolve_partial(
    text: str,
    proposal: Any,
    *,
    revision: str = CONDITIONAL_REVISION,
    structure_scopes: dict | None = None,
) -> PartialExtraction:
    if revision not in {
        LEGACY_REVISION,
        CONDITIONAL_REVISION,
        STRUCTURED_REVISION,
        BOUNDARY_REVISION,
        STRUCTURED_BOUNDARY_REVISION,
    }:
        raise ValueError("unknown extraction rules revision")
    conditional = revision != LEGACY_REVISION
    name_boundary = revision in {BOUNDARY_REVISION, STRUCTURED_BOUNDARY_REVISION}
    structured = revision in {STRUCTURED_REVISION, STRUCTURED_BOUNDARY_REVISION}
    if not structured and structure_scopes is not None:
        raise ValueError("structure scopes require structured revision")
    if structured and structure_scopes is None:
        raise ValueError("structured revision requires trusted scopes")
    if not isinstance(proposal, dict) or set(proposal) != {"entities", "claims"}:
        raise ValueError("invalid extraction")
    raw_entities, raw_claims = proposal["entities"], proposal["claims"]
    if not isinstance(raw_entities, list) or not isinstance(raw_claims, list):
        raise ValueError("invalid extraction")
    if len(raw_entities) > 100 or len(raw_claims) > 200:
        raise ValueError("extraction limit exceeded")
    entities, claims, rejected = [], [], []
    mapping: dict[int, int] = {}
    for index, entity in enumerate(raw_entities):
        try:
            accepted, _ = resolve_extraction(
                text,
                {"entities": [entity], "claims": []},
                conditional=conditional,
                structure_scopes=structure_scopes,
                name_boundary=name_boundary,
            )
        except ValueError, KeyError, TypeError:
            rejected.append({"kind": "entity", "index": index, "reason": "invalid_entity"})
        else:
            mapping[index] = len(entities)
            entities.extend(accepted)
    entity_spans = [asdict(entity) for entity in entities]
    required = {"source", "target", "predicate", "quote"}
    for index, claim in enumerate(raw_claims):
        reason = "invalid_claim"
        try:
            if not isinstance(claim, dict) or not required <= set(claim) <= required | {
                "prefix",
                "suffix",
            } | ({"structure_id"} if structure_scopes is not None else set()):
                raise ValueError("invalid claim")
            target, source = claim["target"], claim["source"]
            if type(target) is not int or not 0 <= target < len(raw_entities):
                raise ValueError("invalid target")
            if type(source) is int:
                if not 0 <= source < len(raw_entities):
                    raise ValueError("invalid source")
            elif not isinstance(source, str) or source not in {"asset", "chunk"}:
                raise ValueError("invalid source")
            if target not in mapping or (type(source) is int and source not in mapping):
                reason = "rejected_endpoint"
                raise ValueError("rejected endpoint")
            start, end = anchored_span(
                text, claim, "quote", conditional=conditional, structure_scopes=structure_scopes
            )
            resolved = {key: claim[key] for key in required}
            resolved.update(
                start=start,
                end=end,
                target=mapping[target],
                source=mapping[source] if type(source) is int else source,
            )
            _, accepted = validate_extraction(
                text, {"entities": entity_spans, "claims": [resolved]}
            )
        except ValueError, KeyError, TypeError:
            rejected.append({"kind": "claim", "index": index, "reason": reason})
        else:
            claims.extend(accepted)
    status = "partial" if rejected else "complete"
    if rejected and not entities and not claims:
        status = "failed"
    report = {
        "revision": revision,
        "status": status,
        "proposed_entities": len(raw_entities),
        "proposed_claims": len(raw_claims),
        "accepted_entities": len(entities),
        "accepted_claims": len(claims),
        "rejected": rejected,
        "proposal": copy.deepcopy(proposal),
    }
    if status == "failed":
        raise ExtractionRejected(report)
    return PartialExtraction(entities, claims, report)
