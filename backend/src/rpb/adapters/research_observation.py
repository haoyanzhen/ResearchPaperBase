"""Turn-local accounting. Never persist source text, question terms or drafts."""

import hashlib
import json
import logging
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from functools import wraps
from time import monotonic
from typing import Any
from uuid import uuid4

from rpb.modules.knowledge.domain.evidence_budget import GenerationCapacity

log = logging.getLogger(__name__)
_current: ContextVar[tuple[str, defaultdict[str, float], Counter[str]] | None] = ContextVar(
    "research_metrics", default=None
)


def observed_turn[**P, R](fn: Callable[P, R]) -> Callable[P, R]:
    @wraps(fn)
    def execute(*args: P.args, **kwargs: P.kwargs) -> R:
        key = uuid4().hex[:12]
        durations: defaultdict[str, float] = defaultdict(float)
        counts: Counter[str] = Counter()
        token = _current.set((key, durations, counts))
        start = monotonic()
        try:
            return fn(*args, **kwargs)
        finally:
            _current.reset(token)
            log.warning(
                "research_timing turn=%s total_ms=%d inclusive_ms=%s calls=%s",
                key,
                (monotonic() - start) * 1000,
                {k: round(v * 1000) for k, v in durations.items()},
                dict(counts),
            )

    return execute


@contextmanager
def measure(stage: str) -> Iterator[None]:
    state = _current.get()
    if state is None:
        yield
        return
    _, durations, counts = state
    start = monotonic()
    try:
        yield
    finally:
        durations[stage] += monotonic() - start
        counts[stage] += 1


def for_packing(capacity: GenerationCapacity) -> GenerationCapacity:
    """One immutable local tokenizer proof only. Outbound calls get a fresh proof."""
    counts: dict[bytes, int] = {}

    def count(items: list[dict[str, Any]]) -> int:
        # Keep order, including object key order, exactly as sent to the tokenizer.
        key = hashlib.sha256(json.dumps(items, ensure_ascii=False).encode()).digest()
        if key in counts:
            with measure("count_reused"):
                return counts[key]
        result = capacity.count_request(items)
        if type(result) is int and result > 0 and len(counts) < 512:
            counts[key] = result
        return result

    return replace(capacity, count_request=count, ranked_path_prefix=True)


def turn_key() -> str:
    state = _current.get()
    return state[0] if state else "standalone"
