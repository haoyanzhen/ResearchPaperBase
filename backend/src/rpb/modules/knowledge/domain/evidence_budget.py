"""Whole-item packing with approved target-model request token accounting."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GenerationCapacity:
    model_id: str
    tokenizer_revision: str
    context_limit: int
    output_reserve: int
    safety_margin: int
    count_request: Callable[[list[dict[str, Any]]], int]
    max_output_tokens: int = 1048576

    def remaining(self, explicit_budget: int) -> tuple[int, int]:
        if (
            not self.model_id
            or not self.tokenizer_revision
            or any(
                type(v) is not int or v < 0
                for v in (
                    self.context_limit,
                    self.output_reserve,
                    self.safety_margin,
                    explicit_budget,
                )
            )
            or self.context_limit == 0
            or self.output_reserve == 0
        ):
            raise ValueError("unproven generation capacity")
        base = self.count_request([])
        if type(base) is not int or base < 0:
            raise ValueError("invalid target tokenizer count")
        remaining = min(
            explicit_budget, self.context_limit - self.output_reserve - self.safety_margin - base
        )
        if remaining <= 0:
            raise ValueError("required history and query exceed generation budget")
        return base, remaining


@dataclass(frozen=True)
class EvidenceCandidate:
    id: str
    item: dict[str, Any]
    # Each proposed path lists ALL support evidence identities. The reader has
    # already checked their exact same-version excerpts and permitted sources.
    paths: tuple[dict[str, Any], ...] = ()
    # Logical table bodies and their separately cited notes travel together.
    required_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class PackedEvidence:
    items: tuple[dict[str, Any], ...]
    budget_limited: bool
    used_tokens: int


def pack_evidence(
    candidates: tuple[EvidenceCandidate, ...],
    capacity: GenerationCapacity,
    explicit_budget: int,
) -> PackedEvidence:
    base, budget = capacity.remaining(explicit_budget)
    by_id = {candidate.id: candidate for candidate in candidates}
    if len(by_id) != len(candidates):
        raise ValueError("duplicate evidence identity")
    for candidate in candidates:
        if any(identity not in by_id for identity in candidate.required_ids):
            raise ValueError("logical evidence context is incomplete")
        for path in candidate.paths:
            supports = path.get("support_evidence_ids")
            if (
                not isinstance(supports, list)
                or not supports
                or any(s not in by_id for s in supports)
            ):
                raise ValueError("graph path lacks complete evidence")
    selected: dict[str, dict[str, Any]] = {}
    limited = False

    def count(items: dict[str, dict[str, Any]]) -> int:
        full = capacity.count_request(list(items.values()))
        if type(full) is not int or full < 0:
            raise ValueError("invalid target tokenizer count")
        return max(0, full - base)

    def plain(candidate: EvidenceCandidate) -> dict[str, Any]:
        return {**candidate.item, "graph_paths": []}

    def include(items: dict[str, dict[str, Any]], identities) -> dict[str, dict[str, Any]]:
        trial = dict(items)
        pending, visited = list(identities), set()
        while pending:
            identity = pending.pop(0)
            if identity in visited:
                continue
            visited.add(identity)
            candidate = by_id[identity]
            trial.setdefault(identity, plain(candidate))
            pending.extend(candidate.required_ids)
        return trial

    for candidate in candidates:
        if candidate.id not in selected:
            trial = include(selected, [candidate.id])
            if len(trial) <= 12 and count(trial) <= budget:
                selected = trial
            else:
                limited = True
                continue
    # Give every ranked original excerpt priority over relationship wrappers.
    # A low-ranked support must not jump ahead by attaching to an early path.
    for candidate in candidates:
        if candidate.id not in selected:
            continue
        for path in candidate.paths:
            supports = path.get("support_evidence_ids")
            assert isinstance(supports, list)
            if any(identity not in selected for identity in supports):
                limited = True
                continue
            trial = dict(selected)
            item = trial[candidate.id]
            trial[candidate.id] = {**item, "graph_paths": [*item["graph_paths"], path]}
            if len(trial) <= 12 and count(trial) <= budget:
                selected = trial
            else:
                limited = True
    if candidates and not selected:
        raise ValueError("budget cannot contain any retrieved evidence")
    return PackedEvidence(tuple(selected.values()), limited, count(selected))
