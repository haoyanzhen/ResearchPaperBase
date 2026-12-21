"""Lexical hints only. Paraphrases and translations can have zero overlap."""

import logging
import re
from collections.abc import Iterable, Iterator
from typing import Any

from rpb.adapters.research_observation import turn_key

GUIDANCE = (
    " When provided, focus indexes refer to question sentences starting at 1. "
    "Candidate labels are lexical leads only. Verify against the full evidence and consider "
    "other sources, especially for translations. Never cite labels based on overlap alone. "
    "Plan silently around each distinct request, including comparisons and constraints. "
    "Lead with what is new relative to previous answers. Repeat background only if needed. "
    "Explain how the mechanism leads to the result under the stated conditions. Separate "
    "measurements, inferences and proposals. Flag missing units instead of guessing. "
    "Check every requested part against the evidence before finishing. Keep the requested "
    "length by removing repetition before dropping evidence, caveats or comparison terms. "
)
log = logging.getLogger(__name__)


def terms(text: str) -> Iterator[str]:
    for part in re.findall(r"[一-鿿]+|[a-z0-9]+(?:[.-][a-z0-9]+)*", text.casefold()):
        if "一" <= part[0] <= "鿿":
            yield from (part[i : i + 2] for i in range(len(part) - 1))
        elif len(part) > 2 or part.isdecimal():
            yield part


class Focus:
    def __init__(
        self, question: str, history: Iterable[Any], evidence: Iterable[dict[str, Any]]
    ) -> None:
        self.parts = [x.strip() for x in re.split(r"[?？。！!；;\n]+", question) if x.strip()][:12]
        self.keys = [set(terms(x)) for x in self.parts]
        self.previous: set[int] = set()
        self.numbers: set[str] = set()
        self.history = {
            self.normalize(line)
            for item in history
            if getattr(item, "role", None) == "assistant"
            for line in item.text.splitlines()
            if len(line.strip()) >= 12
        }
        self.candidates: dict[str, list[str]] = {}
        self.limit = re.search(
            r"(?:^|[。！？；，,;!?\n]\s*)(?:请)?(?:简洁回答[，,]\s*)?"
            r"(?:全文|回答|回复|答复|正文|总字数|字数)?(?:请)?(?:不超过|至多|控制在|最多)?"
            r"\s*(\d{1,5})\s*字(?:以内)?(?=[。！？；，,;!?\s]|$)",
            question,
        )
        self.observe("selected", "\n".join(item.get("excerpt", "") for item in evidence))

    @staticmethod
    def normalize(text: str) -> str:
        return re.sub(r"\s+|\[\d+\]", "", text).casefold()

    def observe(self, stage: str, text: str) -> None:
        words = set(terms(text))
        # Numbers survive many translations. Changes can also reflect a unit
        # conversion or legitimate pruning, so they never decide acceptance.
        numbers = set(re.findall(r"[0-9]+(?:[.][0-9]+)?", text))
        body_size = len(re.sub(r"\s+", "", text))
        over = max(0, body_size - int(self.limit[1])) if self.limit and stage != "selected" else 0
        hits = {i for i, key in enumerate(self.keys) if key & words}
        repeats = sum(
            self.normalize(line) in self.history for line in text.splitlines() if line.strip()
        )
        log.warning(
            "research_focus turn=%s stage=%s parts=%d lexical_hits=%d "
            "lost=%d gained=%d repeated=%d chars=%d numbers_lost=%d numbers_added=%d over=%d",
            turn_key(),
            stage,
            len(self.parts),
            len(hits),
            len(self.previous - hits),
            len(hits - self.previous),
            repeats,
            body_size,
            len(self.numbers - numbers),
            len(numbers - self.numbers),
            over,
        )
        self.numbers = numbers
        self.over = over
        self.previous = hits
        self.repeats = repeats

    def index(self, passages: Iterable[tuple[str, str]]) -> None:
        # Preserve source order and the full prompt. At most two pointers per part.
        keys = [
            key - {"what", "how", "the", "and", "with", "请用", "哪些", "什么", "如何"}
            for key in self.keys
        ]
        best: list[list[tuple[int, str]]] = [[] for _ in keys]
        for label, text in passages:
            words = set(terms(text))
            for row, key in zip(best, keys, strict=True):
                common = words & key
                if not common or len(common) == 1 and not next(iter(common)).isascii():
                    continue
                row.append((len(common), label))
                row.sort(key=lambda pair: -pair[0])
                del row[2:]
        self.candidates = {
            str(i): [label for _, label in row] for i, row in enumerate(best, 1) if row
        }

    def hints(self) -> dict[str, Any]:
        # Numeric cues and controller labels only. Never duplicate untrusted excerpts.
        hints: dict[str, Any] = {
            "question_parts": len(self.parts),
            "check_for_possible_omissions": [
                i + 1 for i, k in enumerate(self.keys) if k and i not in self.previous
            ],
        }
        if self.candidates:
            hints["candidate_labels_by_part"] = self.candidates
        if self.repeats:
            hints["repeated_lines_to_reconsider"] = self.repeats
        if self.over:
            hints["characters_over_limit"] = self.over
        if self.limit:
            hints["max_body_characters"] = int(self.limit[1])
        return hints
