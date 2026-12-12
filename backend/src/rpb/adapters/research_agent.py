"""Bounded synthesis, local proof checking and full-question audit."""

import re

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.research_agent_prompts import AUDIT, PLAN, WRITE
from rpb.adapters.research_provider import visible_answer
from rpb.adapters.research_scientific_review import resolve_anchor
from rpb.modules.research.domain.agent import Memory, decode, difference, exact, plain, require


def _sources(claim, visible):
    sources = claim["sources"]
    require(type(sources) is list and 1 <= len(sources) <= 12)
    refs = []
    quotes = []
    for source in sources:
        if claim["kind"] != "abs_diff_pp":
            exact(source, "span", "quote")
        span = plain(source["span"])
        require(span in visible)
        item = visible[span]
        quote = source["quote"]
        require(isinstance(quote, str) and quote.strip() and "«" not in quote and "»" not in quote)
        bounds = resolve_anchor(item, quote)
        require(bounds is not None)
        start, end = bounds
        original = item["excerpt"][start:end]
        require(original == quote)
        refs.append(f"[{item['evidence']['id']}] «{original}»")
        quotes.append({"span": span, "excerpt": original})
    require(len(set(refs)) == len(refs))
    return refs, quotes


class ResearchAgent:
    def __init__(self, provider, strategy, config, model, secret, history, question):
        self.provider = provider
        self.strategy = strategy
        self.inputs = (config, model, secret, history)
        self.memory = Memory(question)
        self.proofs = []

    def call(self, system, stage, task, sources, authorize, record):
        return self.provider._complete(
            *self.inputs, task, sources, authorize, record, system, stage
        )

    def packet(self, evidence):
        visible = self.memory.observe(evidence)
        packet = [
            {
                "span": span,
                "excerpt": item["excerpt"],
                "source_kind": item.get("source_kind"),
                "graph_paths": item.get("graph_paths", []),
            }
            for span, item in visible.items()
        ]
        task = {"original_question": self.memory.question, **self.memory.context(visible)}
        return visible, task, packet

    def plan(self, evidence, authorize, record):
        visible, task, packet = self.packet(evidence)
        raw = self.call(PLAN, "agent_plan", task, packet, authorize, record)
        query = self.memory.decide(raw, visible)
        require(not query or not self.inputs[2] or self.inputs[2] not in query)
        return query

    def render(self, claims, visible):
        require(type(claims) is list and 1 <= len(claims) <= 8)
        required = {q["id"] for q in self.memory.questions} or {"q1"}
        answered = set()
        gaps = set()
        lines = []
        groups = []
        proofs = []
        missing = set(self.memory.missing(visible))
        for index, claim in enumerate(claims, 1):
            require(type(claim) is dict)
            kind = claim.get("kind")
            if kind == "abs_diff_pp":
                exact(claim, "qid", "kind", "sources")
            else:
                exact(claim, "qid", "kind", "text", "sources")
                text = plain(claim["text"], 1200)
                require(not any(c in text for c in "[]«»"))
            qid = plain(claim["qid"])
            require(qid in required)
            answered.add(qid)
            if kind == "gap":
                require(claim["sources"] == [])
                gaps.add(qid)
                reason = (
                    "必要的反例或限定条件未能纳入最终证据"
                    if qid in missing
                    else "本轮摘录不足以回答"
                )
                label = ""
                need = (
                    self.memory.questions[int(qid[1:]) - 1]["need"] if self.memory.questions else ""
                )
                for phrase in (text, need):
                    if (
                        phrase
                        and len(phrase) <= 256
                        and phrase in self.memory.question
                        and not any(c in phrase for c in "[]«»“”")
                    ):
                        label = f"关于“{phrase}”，"
                        break
                if not label and len(required) > 1:
                    label = f"第{qid[1:]}项，"
                lines.append(f"{label}{reason}。")
                continue
            require(qid not in missing)
            require(kind in ("direct", "interpretation", "abs_diff_pp"))
            refs, quotes = _sources(claim, visible)
            if kind == "abs_diff_pp":
                value, anchors = difference(claim["sources"])
                text = f"两个报告值相差 {value} 个百分点，单凭差值无法判断统计相容性。"
                proofs.append(
                    {
                        "qid": qid,
                        "claim_id": f"c{index}",
                        "operator": kind,
                        "scope": "reported_values",
                        "value": value,
                        "operands": [
                            {
                                "metric": src["metric"],
                                "group": src["group"],
                                "evidence_id": visible[src["span"]]["evidence"]["id"],
                                "range": [
                                    visible[src["span"]]["evidence"]["locator"]["start_offset"]
                                    + visible[src["span"]]["excerpt"].index(src["quote"])
                                    + n
                                    for n in bounds
                                ],
                            }
                            for src, bounds in zip(claim["sources"], anchors, strict=True)
                        ],
                    }
                )
            else:
                if re.search(r"百分点|percentage[ -]points?", text, re.I):
                    require(any(text in q["excerpt"] for q in quotes))
                if kind == "interpretation":
                    text = "推论：" + text
            lines.append(text + " " + " ".join(refs))
            groups.append((claim, quotes))
        require(required == answered and set(self.memory.missing(visible)) <= gaps)
        return "\n".join(lines), groups, proofs

    def generate(
        self,
        config,
        model,
        secret,
        history,
        query,
        evidence,
        authorize,
        publish,
        *,
        record_capacity,
    ):
        visible, task, packet = self.packet(evidence)

        def audit(payload, items):
            result = decode(
                self.call(AUDIT, "agent_review", payload, items, authorize, record_capacity)
            )
            exact(result, "issues")
            require(type(result["issues"]) is list and len(result["issues"]) <= 16)
            return [plain(issue, 1200) for issue in result["issues"]]

        request = task
        protected = []
        for attempt in range(2):
            raw = self.call(
                WRITE,
                "agent_synthesis" if not attempt else "agent_revision",
                request,
                packet,
                authorize,
                record_capacity,
            )
            result = decode(raw)
            exact(result, "claims")
            draft, groups, proofs = self.render(result["claims"], visible)
            require(all(c in result["claims"] for c in protected))
            issues = []
            for claim, quotes in groups:
                findings = audit(
                    {"scope": "claim", "original_question": query, "claim": claim}, quotes
                )
                if not findings:
                    protected.append(claim)
                issues.extend(findings)
            issues.extend(audit({**task, "scope": "answer", "draft": draft}, packet))
            if not issues:
                self.memory.conclude(result["claims"])
                self.proofs = proofs
                answer = visible_answer(draft, evidence)
                publish(answer)
                return answer
            request = {**task, "prior": result, "issues": issues, "preserve_exactly": protected}
        raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
