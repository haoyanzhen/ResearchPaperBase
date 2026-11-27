"""RH-01: failed/cancelled questions remain, only accepted answers enter history."""

import pytest

from rpb.modules.research.domain.history import HistoricalMessage, HistoricalTurn, select_history


def user(identity, text, version="v1"):
    return HistoricalMessage(identity, "user", text, version)


def test_b_interleaves_accepted_history_in_order_without_rebinding():
    successful = HistoricalTurn(
        1, user("u1", "first"), HistoricalMessage("a1", "assistant", "answer", "v1")
    )
    failed = HistoricalTurn(2, user("u2", "failed question"))
    cancelled = HistoricalTurn(3, user("u3", "cancelled question", "v2"))
    actual = select_history([cancelled, successful, failed])
    assert [message.id for message in actual] == ["u1", "a1", "u2", "u3"]
    assert [message.knowledge_version_id for message in actual] == ["v1", "v1", "v1", "v2"]
    assert [message.text for message in actual] == [
        "first",
        "answer",
        "failed question",
        "cancelled question",
    ]
    assert successful.user.text == "first"


def test_no_silent_history_truncation_or_empty_substitution():
    text = "私人历史🙂" * 100000
    assert select_history([HistoricalTurn(1, user("u1", text))])[0].text == text
    assert select_history([]) == ()


@pytest.mark.parametrize(
    "turns",
    [
        [HistoricalTurn(0, user("u1", "a"))],
        [HistoricalTurn(1, user("u1", "a")), HistoricalTurn(1, user("u2", "b"))],
        [HistoricalTurn(1, user("u1", "a")), HistoricalTurn(2, user("u1", "b"))],
        [HistoricalTurn(1, user("u1", " "))],
        [HistoricalTurn(1, HistoricalMessage("a1", "assistant", "a", "v1"))],
        [HistoricalTurn(1, user("u1", "a"), HistoricalMessage("a1", "assistant", "b", "v2"))],
    ],
)
def test_inconsistent_history_is_rejected_not_repaired(turns):
    with pytest.raises(ValueError):
        select_history(turns)
