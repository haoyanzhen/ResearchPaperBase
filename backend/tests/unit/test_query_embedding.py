"""A09.5 window coverage, hard cap, prefix budget and normalized average."""

import math

import pytest

from rpb.modules.knowledge.domain.query_embedding import embed_query, query_windows


class Tokens:
    def __init__(self, vectors=None):
        self.sent = []
        self.vectors = iter(vectors) if vectors is not None else None

    def offsets(self, text):
        return [(i, i + 1) for i in range(len(text))]

    def query_length(self, text):
        return len(text) + 4  # Controlled tokenizer includes prefix and specials.

    def embed_query_window(self, text):
        assert self.query_length(text) <= 512
        self.sent.append(text)
        return next(self.vectors) if self.vectors else [1.0] + [0.0] * 767


@pytest.mark.parametrize("size,count", [(1, 1), (508, 1), (509, 2), (8128, 16)])
def test_full_contiguous_input_with_prefix_limit(size, count):
    port = Tokens()
    text = ("问 题\n" * size)[:size]
    windows = query_windows(text, port)
    assert len(windows) == count
    assert "".join(windows) == text
    assert all(port.query_length(w) <= 512 for w in windows)
    vector, actual = embed_query(text, port)
    assert actual == count and port.sent == list(windows)
    assert vector == [1.0] + [0.0] * 767


def test_excessive_query_rejects_before_any_embedding_call():
    port = Tokens()
    with pytest.raises(ValueError, match="16"):
        embed_query("字" * 8129, port)
    assert port.sent == []


def test_average_is_renormalized_and_cancellation_rejected():
    first, second = [1.0] + [0.0] * 767, [0.0, 1.0] + [0.0] * 766
    vector, count = embed_query("x" * 509, Tokens([first, second]))
    assert count == 2 and vector[:2] == pytest.approx([1 / math.sqrt(2)] * 2)
    assert math.hypot(*vector) == pytest.approx(1)
    with pytest.raises(ValueError, match="zero"):
        embed_query("x" * 509, Tokens([first, [-x for x in first]]))


@pytest.mark.parametrize("vector", [[0.0] * 768, [1.0], [float("nan")] * 768])
def test_invalid_vectors_fail(vector):
    with pytest.raises(ValueError):
        embed_query("question", Tokens([vector]))
