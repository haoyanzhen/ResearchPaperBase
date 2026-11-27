"""Continuous E5 query windows; never truncate the original generation input."""

import math
from typing import Protocol


class QueryEmbeddingPort(Protocol):
    def offsets(self, text: str) -> list[tuple[int, int]]: ...
    def query_length(self, text: str) -> int: ...
    def embed_query_window(self, text: str) -> list[float]: ...


def query_windows(text: str, port: QueryEmbeddingPort) -> tuple[str, ...]:
    if not text.strip():
        raise ValueError("empty query")
    result: list[str] = []
    start = 0
    while start < len(text):
        if len(result) == 16:
            raise ValueError("query exceeds 16 embedding windows")
        remaining = text[start:]
        if port.query_length(remaining) <= 512:
            result.append(remaining)
            break
        spans = port.offsets(remaining)
        if any(not 0 <= a <= b <= len(remaining) for a, b in spans):
            raise ValueError("invalid tokenizer offsets")
        # Token boundaries can overlap (e.g. byte fallback). Deduplicate ends,
        # keep all characters, and recount each complete prefixed candidate.
        ends = sorted({b for _, b in spans[:512] if b > 0}, reverse=True)
        end = next((b for b in ends if port.query_length(remaining[:b]) <= 512), None)
        if end is None:
            raise ValueError("query token cannot fit embedding window")
        result.append(remaining[:end])
        start += end
    return tuple(result)


def embed_query(text: str, port: QueryEmbeddingPort) -> tuple[list[float], int]:
    windows = query_windows(text, port)  # Reject excessive input before inference.
    total = [0.0] * 768
    for window in windows:
        vector = port.embed_query_window(window)
        if len(vector) != 768 or any(not math.isfinite(x) for x in vector):
            raise ValueError("invalid query embedding")
        norm = math.hypot(*vector)
        if abs(norm - 1) > 0.0001:
            raise ValueError("query embedding is not normalized")
        for index, value in enumerate(vector):
            total[index] += value / len(windows)
    norm = math.hypot(*total)
    if not norm or not math.isfinite(norm):
        raise ValueError("zero query embedding")
    return [value / norm for value in total], len(windows)
