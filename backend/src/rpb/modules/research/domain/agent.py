"""Attempt-local decisions. No I/O, model-supplied paths or global conversation state."""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal


def require(condition):
    if not condition:
        raise ValueError("invalid research proposal")


def exact(obj, *keys):
    require(type(obj) is dict and obj.keys() == set(keys))


def plain(text, limit=256):
    require(type(text) is str and text.strip() and len(text) <= limit and text.isprintable())
    return text


def decode(raw):
    def unique(fields):
        obj = dict(fields)
        require(len(obj) == len(fields))
        return obj

    require(len(raw.encode()) <= 16384)
    return json.loads(raw, object_pairs_hook=unique)


def normalized(query):
    return " ".join(unicodedata.normalize("NFKC", query).casefold().split())


@dataclass
class Memory:
    question: str
    questions: list = field(default_factory=list)
    links: list = field(default_factory=list)
    spans: dict = field(default_factory=dict)
    searched: list = field(default_factory=list)
    steps: int = 0
    stop: str = ""

    def observe(self, evidence):
        visible = {}
        for item in evidence:
            ref = item["evidence"]
            locator = ref["locator"]
            key = (
                ref.get("target", {}).get("text_revision_id", ref["id"]),
                locator["start_offset"],
                item["excerpt"],
            )
            handle = self.spans.setdefault(key, f"s{len(self.spans) + 1}")
            require(handle not in visible)
            visible[handle] = item
        return visible

    def decide(self, raw, visible):
        require(not self.stop and self.steps < 2)
        obj = decode(raw)
        exact(obj, "questions", "links", "action")
        questions, links, action = obj["questions"], obj["links"], obj["action"]
        require(type(questions) is list and max(1, len(self.questions)) <= len(questions) <= 8)
        ids = set()
        for i, q in enumerate(questions):
            exact(q, "id", "need", "gap")
            require(q["id"] == f"q{i + 1}")
            ids.add(q["id"])
            plain(q["need"])
            if q["gap"] != "":
                plain(q["gap"])
            if i < len(self.questions):
                require(q["need"] == self.questions[i]["need"])
        require(type(links) is list and len(links) <= 12)
        for link in links:
            exact(link, "qid", "claim", "span", "role")
            require(plain(link["qid"]) in ids and plain(link["span"]) in visible)
            require(link["role"] in ("supports", "refutes", "qualifies"))
            plain(link["claim"])
        query = None
        stop = "stop"
        if action != {"kind": "finish"}:
            exact(action, "kind", "query")
            require(action["kind"] == "search")
            query = plain(action["query"], 512).strip()
            if normalized(query) in {normalized(q) for q in [self.question, *self.searched]}:
                stop, query = "duplicate", None
            else:
                self.searched.append(query)
                stop = "limit" if self.steps == 1 else ""
        self.steps += 1
        self.stop = stop
        self.questions = questions
        self.links.extend(link for link in links if link not in self.links)
        return query

    def missing(self, visible):
        return sorted(
            {
                link["qid"]
                for link in self.links
                if link["role"] in ("refutes", "qualifies") and link["span"] not in visible
            }
        )

    def context(self, visible):
        return dict(
            questions=self.questions,
            links=self.links,
            previous_queries=self.searched,
            unavailable_constraints=self.missing(visible),
            stop=self.stop,
        )

    def conclude(self, claims):
        """Link the last batch without a third plan. Keep source roles from previous steps."""
        gaps = {c["qid"] for c in claims if c["kind"] == "gap"}
        for q in self.questions:
            q["gap"] = "unresolved" if q["id"] in gaps else ""
        for c in claims:
            for src in c["sources"]:
                self.links.append(
                    dict(
                        qid=c["qid"],
                        span=src["span"],
                        role="supports",
                        claim=c.get("text", c["kind"])[:256],
                    )
                )

    def summary(self, visible):
        return dict(
            steps=self.steps,
            stop=self.stop,
            questions=len(self.questions),
            read_count=len(self.spans),
            links=len(self.links),
            unresolved=sum(bool(q["gap"]) for q in self.questions),
            omitted_constraints=len(self.missing(visible)),
        )


# Only single, unqualified reported percentages. No expression evaluation.
PERCENT = re.compile(
    r"(?<![a-zA-Z0-9_.+−–—~≈<>-])(\d{1,3}(?:\.\d{1,10})?)\s*(?:%|％|percent\b)", re.I
)
AMBIGUOUS = re.compile(
    r"~|≈|±|[<>≤≥]|\b(?:about|roughly|around|approximately|"
    r"between|above|below|over|under|at least|at most|increase|decrease|relative|range|up to|"
    r"more than|less than)\b|约|至少|至多|相对|增长|提高|下降|"
    r"improv|reduc|declin|gain|loss|grew|rose|increas|decreas|nearly|percent(?:age)?\s+points?|"
    r"[+−–—-]\s*\d|百分点|提升|降至|下降|增加|减少|提高|超过|低于|大于|小于|\d\s*(?:至|到|[-–—]|to)\s*\d",
    re.I,
)


def difference(operands):
    """Extract the values, never trust a model-supplied result or numeric offset."""
    require(len(operands) == 2)
    anchors = []
    for op in operands:
        exact(op, "span", "quote", "group", "metric")
        quote = op["quote"]
        group, metric = plain(op["group"], 80), plain(op["metric"], 80)
        require(group in quote and metric in quote and not AMBIGUOUS.search(quote))
        matches = list(PERCENT.finditer(quote))
        require(len(matches) == 1)
        match = matches[0]
        # Require a literal reporting construction. A percentage in an inequality,
        # change, estimate or compound sentence is not an eligible operand.
        prefix = quote[: match.start()].strip()
        require(re.fullmatch(r"[.。]?", quote[match.end() :].strip()) is not None)
        require(
            re.fullmatch(
                re.escape(group)
                + r"(?:\s+(?:measured|reported|recorded)(?:\s+(?:an?|the))?\s+|\s+|的?)"
                + re.escape(metric)
                + r"(?:\s+(?:of|is|was)|为|是|[:：=])?",
                prefix,
            )
            is not None
        )
        rest = quote[: match.start()] + quote[match.end() :]
        require(not re.search(r"(?<![a-zA-Z0-9])\d", rest))
        require(all(word in rest for word in (group, metric)))
        number = Decimal(match[1])
        require(number <= 100)
        anchors.append((number, match.span()))
    a, b = operands
    require(a["metric"] == b["metric"] and normalized(a["group"]) != normalized(b["group"]))
    require(a["quote"] != b["quote"])
    value = abs(anchors[0][0] - anchors[1][0])
    return format(value.normalize(), "f"), [bounds for _, bounds in anchors]
