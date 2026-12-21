"""Attempt-local decisions. No I/O, model-supplied paths or global conversation state."""

import json
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction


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
    withheld: tuple[str, ...] = ()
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
                # A finished plan never forwards search hypotheses to synthesis.
                # Keep the unresolved flag without storing an oversized tentative answer.
                if action == {"kind": "finish"} and len(plain(q["gap"], 1200)) > 256:
                    q["gap"] = "unresolved"
                else:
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


# Two observed success counts and an explicit, hypothetical population mix.
_COUNT_PAIR = re.compile(
    r"(?<![\w.+,−-])([0-9]{1,8}) (?:out of|of) ([1-9][0-9]{0,7})(?!\w|[.,]\d)", re.I
)


def mix_weights(question):
    if not re.search(r"漏检|未检出|漏报|\bmiss(?:es|ed)?\b|false negative", question, re.I):
        return []
    if len(re.findall(r"[%％]", question)) != 2:
        return []
    weights = list(re.finditer(r"(?<![\d.,+−~≈<>-])([1-9][0-9]?)\s*[%％]", question))
    return weights if len(weights) == 2 and sum(int(m[1]) for m in weights) == 100 else []


def weighted_miss(question, quote, groups):
    """Bind each question group to the matching count. Both audits check translation."""
    weights = mix_weights(question)
    matches = list(_COUNT_PAIR.finditer(quote))
    require(weights and len(matches) == 2)
    require(type(groups) is list and len(groups) == 2)
    require(not AMBIGUOUS.search(quote))
    first, second = matches
    prefix = quote[: first.start()]
    between = quote[first.end() : second.start()]
    require(re.search(r"\b(?:detected|recovered|identified|found)\s+$", prefix, re.I))
    require(
        not re.search(
            r"[.!?;。](?!\d)|\b(?:not|no|never|missed|undetected|failed|rejected|excluded)\b",
            quote.rstrip("."),
            re.I,
        )
    )
    require(re.fullmatch(r" [a-zA-Z -]{1,120} and ", between, re.I))
    require(re.fullmatch(r" [a-zA-Z -]{1,120}\.?", quote[second.end() :]))
    parts = [between, quote[second.end() :]]
    values = []
    anchors = []
    for i, group in enumerate(groups):
        exact(group, "source", "question")
        label = plain(group["source"], 64)
        name = plain(group["question"], 64)
        require(label in parts[i] and label not in parts[1 - i])
        require(question.count(name) == 1 and not re.search(r"[\d%％]", name))
        require(re.fullmatch(r"[a-zA-Z一-鿿 -]{1,64}", name))
        index = question.index(name)
        possible = [
            w
            for w in weights
            if not re.search(r"[,，。;；、]", question[min(w.start(), index) : max(w.end(), index)])
        ]
        require(len(possible) == 1)
        weight = possible[0]
        require(not anchors or weight.start() != anchors[0]["question_range"][0])
        values.append(int(weight[1]))
        anchors.append(
            dict(
                question_range=list(weight.span()),
                weight_percent=int(weight[1]),
                group=label,
                question_group=name,
            )
        )
    counts = [(int(m[1]), int(m[2])) for m in matches]
    require(all(k <= n for k, n in counts))
    rates = [Fraction(n - k, n) for k, n in counts]
    mix = sum(r * w for r, w in zip(rates, values, strict=True))
    missed = sum(n - k for k, n in counts)
    total = sum(n for _, n in counts)
    pooled = Fraction(missed * 100, total)
    for op, (k, n) in zip(anchors, counts, strict=True):
        op.update(successes=k, trials=n, misses=n - k)
    delta = abs(mix - pooled)

    def fmt(number):
        return format(Decimal(number.numerator) / number.denominator, ".6f").rstrip("0").rstrip(".")

    require(not delta or fmt(delta) != "0")
    formulas = "，".join(
        f"{group['question']} {w}% × ({n}−{k})/{n}（组内漏检率 {fmt(r * 100)}%）"
        for group, w, (k, n), r in zip(groups, values, counts, rates, strict=True)
    )
    text = (
        f"推论：按题设权重，{formulas}，相加得到加权漏检率约 {fmt(mix)}%。"
        f"合并漏检 {missed}/{total}，漏检率约 {fmt(pooled)}%，"
        f"绝对差约 {fmt(delta)} 个百分点。"
    )
    return text, fmt(delta), [(m.span(), a) for m, a in zip(matches, anchors, strict=True)]


def count_checks(question, sources):
    """Read-only arithmetic aids. No claim about which event a fraction represents."""
    if not re.search(
        r"漏检|未检出|漏报|检出率|回收率|false negative|miss rate|recovery rate", question, re.I
    ):
        return []
    rows = []
    for row in sources:
        for match in _COUNT_PAIR.finditer(row["excerpt"]):
            k, n = int(match[1]), int(match[2])
            if k > n:
                continue
            rows.append(
                dict(
                    span=row["span"],
                    literal=match[0],
                    count=k,
                    total=n,
                    percent=str(round(Decimal(k) * 100 / n, 6)),
                    complement_count=n - k,
                    complement_percent=str(round(Decimal(n - k) * 100 / n, 6)),
                )
            )
            if len(rows) == 12:
                return rows
    return rows
