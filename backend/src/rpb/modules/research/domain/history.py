"""Select immutable message identities under D-RH-01 B, never truncate for policy."""

from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class HistoricalMessage:
    id: str
    role: Literal["user", "assistant"]
    text: str
    knowledge_version_id: str


@dataclass(frozen=True)
class HistoricalTurn:
    order: int
    user: HistoricalMessage
    accepted_reply: HistoricalMessage | None = None


def select_history(turns: list[HistoricalTurn]) -> tuple[HistoricalMessage, ...]:
    """Input contains prior accepted turns only, including failed/cancelled questions.

    Attempts and diagnostics deliberately have no place in this input. The caller
    must resolve only successful accepted replies, then authorize the complete
    returned dependency set before dispatch. Selection grants no reading rights.
    """
    orders: set[int] = set()
    identities: set[str] = set()
    result: list[HistoricalMessage] = []
    for turn in sorted(turns, key=lambda item: item.order):
        if turn.order < 1 or turn.order in orders:
            raise ValueError("Invalid history order")
        orders.add(turn.order)
        for message, role in ((turn.user, "user"), (turn.accepted_reply, "assistant")):
            if message is None:
                continue
            if message.role != role or message.id in identities or not message.text.strip():
                raise ValueError("Invalid history message")
            if message.knowledge_version_id != turn.user.knowledge_version_id:
                raise ValueError("History reply version mismatch")
            identities.add(message.id)
            result.append(message)
    return tuple(result)
