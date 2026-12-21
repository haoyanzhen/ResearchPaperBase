"""Advisory E. Drafts stay in this call. Only final verified markers reach the worker."""

import json
import re
from dataclasses import dataclass
from decimal import Decimal, localcontext

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.local_stream import answer_content
from rpb.adapters.research_agent_prompts import (
    ADVISE,
    AMEND,
    ANSWER,
    PartialText,
    scientific_checks,
)
from rpb.adapters.research_provider import SENTENCE_BREAK, CitedAnswer, visible_answer
from rpb.adapters.research_scientific_review import resolve_anchor
from rpb.modules.research.domain.agent import count_checks, decode, exact, plain, require

_NUMBER = r"(?:[0-9]{1,12}(?:\.[0-9]{1,12})?)"
_SUM = re.compile(
    rf"(?P<lhs>{_NUMBER}(?:\s*[+＋]\s*{_NUMBER}){{1,9}})\s*[=＝]\s*(?P<rhs>{_NUMBER})(?![0-9a-zA-Z%％]|\.[0-9])"
)
_MARK = re.compile(
    r"\[((?:\s*(?:[0-9]+|[sS]\d+[^\[\]\n]*|(?:ref|source|引用|来源)[^\[\]\n]*)\s*))\]"
)
_HANDLE = re.compile(r"s[1-9][0-9]*:[1-9][0-9]*")


def arithmetic(text):
    """Only complete literal decimal sums. No evaluation of model expressions."""
    errors = []
    for m in _SUM.finditer(text):
        before = text[: m.start()].rstrip()
        after = text[m.end() :].lstrip()
        if before and before[-1] not in "，,。:：;；=＝":
            continue
        if after and after[0] not in "，,。;；.[":
            continue
        with localcontext() as ctx:
            ctx.prec = 32
            result = sum(Decimal(n) for n in re.findall(_NUMBER, m["lhs"]))
            if result != Decimal(m["rhs"]):
                errors.append(f"{m['lhs']} = {result}")
    return errors


def catalog(packet, visible):
    sources = []
    refs = {}
    for row in packet:
        span = row["span"]
        item = visible[span]
        excerpt = item["excerpt"]
        parts = (
            [excerpt]
            if item.get("citation_structure") == "table"
            else SENTENCE_BREAK.split(excerpt)
        )
        sentences = {}
        for i, s in enumerate(parts, 1):
            key = f"{span}:{i}"
            quote = s.strip()
            sentences[key] = quote
            if not quote or "«" in quote or "»" in quote or excerpt.count(quote) != 1:
                continue
            bounds = resolve_anchor(item, quote)
            if bounds and excerpt[slice(*bounds)] == quote:
                refs[key] = f"[{item['evidence']['id']}] «{quote}»"
        sources.append(dict(span=span, sentences=sentences))
    return sources, refs


@dataclass(frozen=True)
class Paragraph:
    text: str
    handles: tuple
    unverified: bool
    errors: tuple


def paragraph(raw, refs):
    handles = []
    invalid = False
    for key in _MARK.findall(raw):
        if key in refs and _HANDLE.fullmatch(key):
            if key not in handles:
                handles.append(key)
        else:
            invalid = True
    text = _MARK.sub("", raw).translate(str.maketrans("[]«»", "［］“”")).strip()
    require(any(c.isalnum() for c in text))
    require(len(text) <= 12000)
    return Paragraph(text, tuple(handles), invalid or not handles, tuple(arithmetic(text)))


def recover(raw, refs):
    text = raw.strip()
    if text.startswith(("{", '[{"', "```")):
        obj = decode(text)
        exact(obj, "answer")
        text = obj.get("answer")
        require(type(text) is str)
    require(len(text) <= 30000 and not text.startswith(("{", "```")))
    require(not re.search(r"</?(?:think|analysis|reasoning)\b", text, re.I))
    require(
        not re.search(
            r'```|\{\s*"|\[\s*\{|"(?:reasoning|analysis|thinking|tool_calls)"\s*:', text, re.I
        )
    )
    require(not any(0xD800 <= ord(c) <= 0xDFFF or c == "\0" for c in text))
    rows = []
    for line in text.splitlines():
        if line.strip() and any(c.isalnum() for c in _MARK.sub("", line)):
            rows.append(paragraph(line, refs))
    require(0 < len(rows) <= 100)
    return rows


def objections(raw, rows):
    obj = decode(raw)
    exact(obj, "issues")
    issues = obj["issues"]
    require(type(issues) is list and len(issues) <= 4)
    for issue in issues:
        exact(issue, "line", "reason", "evidence")
        require(type(issue["line"]) is int and 1 <= issue["line"] <= len(rows))
        plain(issue["reason"], 600)
        plain(issue["evidence"], 600)
    return issues


def revise(raw, issues, rows, refs):
    obj = decode(raw)
    exact(obj, "edits")
    edits = obj["edits"]
    targets = {issue["line"] for issue in issues}
    require(type(edits) is list and len(edits) <= len(targets))
    result = rows.copy()
    for edit in edits:
        exact(edit, "line", "text")
        n = edit["line"]
        require(type(n) is int and n in targets)
        targets.remove(n)
        text = plain(edit["text"], 3000)
        (candidate,) = recover(text, refs)
        original = rows[n - 1]
        if (
            candidate.text not in {row.text for row in rows}
            and not re.search(
                r"无法回答|不能回答|拒绝回答|cannot answer|can't answer|unable to answer",
                candidate.text,
                re.I,
            )
            and not candidate.errors
            and not candidate.unverified
            and set(original.handles) <= set(candidate.handles)
            and not re.fullmatch(
                r"(?:好的?|已修改|已更正|同意|ok|done|corrected)[。.!！ ]*", candidate.text, re.I
            )
            and (not re.search(r"\d", original.text) or re.search(r"\d", candidate.text))
        ):
            result[n - 1] = candidate
    return result


def render_lines(rows, refs, disputed, draft):
    lines = []
    for i, row in enumerate(rows, 1):
        tags = []
        if row.unverified:
            tags.append("出处未核实")
        if row.errors:
            tags.append("请核对算式 " + row.errors[0])
        elif i in disputed and row == draft[i - 1]:
            tags.append("存在审读异议，请复核")
        elif i in disputed:
            tags.append("已修订，建议复核")
        note = "（" + "；".join(tags) + "）" if tags else ""
        lines.append(row.text + note + "".join(" " + refs[k] for k in row.handles))
    return lines


def deliver(agent, task, packet, visible, evidence, authorize, publish, record):
    sources, refs = catalog(packet, visible)

    secret = agent.inputs[2]

    def protect(body):
        if secret and json.dumps(secret, ensure_ascii=False)[1:-1] in json.dumps(
            body, ensure_ascii=False
        ):
            raise ProviderFailure("PROVIDER_RESPONSE_INVALID")

    def ask(system, stage, body, evidence_rows):
        protect(body)
        try:
            return agent.call(system, stage, body, evidence_rows, authorize, record)
        except ProviderFailure as exc:
            if (
                stage in ("agent_review", "agent_revision")
                and exc.code == "CONFIG_CONNECTION_FAILED"
            ):
                # Publication still verifies all receipts and current authorization.
                return ""
            if exc.code != "PROVIDER_RESPONSE_INVALID":
                raise
            return ""

    q = task["original_question"]
    language = (
        " 除非用户另有语言要求，否则请用中文作答，即使原文是英文。"
        "只输出最终结论、依据、计算和局限，不输出自我对话。"
        if re.search(r"[一-鿿]", q)
        and not re.search(r"(?:用|以)英[文语]|英[文语](?:回答|作答|回复|输出)|in English", q, re.I)
        else ""
    )
    query = dict(
        original_question=q,
        needs=[x["need"] for x in task["questions"]],
        unavailable_constraints=task["unavailable_constraints"],
    )
    counts = count_checks(q, packet)
    if counts:
        query["count_checks"] = counts
    sent = ""
    pending = ""

    def emit(answer):
        nonlocal sent
        if not answer.startswith(sent) or (secret and secret in answer):
            raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
        if len(answer) > len(sent):
            publish(CitedAnswer(answer[len(sent) :], answer.citations))
            sent = str(answer)

    def on_content(chunk):
        nonlocal pending
        if len(pending) > 30000:
            return
        pending += chunk
        if "\n" not in chunk or pending.lstrip().startswith(("{", "[{", "```")):
            return
        # A newline seals markers and arithmetic warnings for a free-answer paragraph.
        # Never expose unparsed text, reasoning fields, or an editable review draft.
        prefix = pending.rpartition("\n")[0]
        if not prefix.strip() or len(prefix) > 30000 or (secret and secret in pending):
            return
        try:
            ready = recover(prefix, refs)
        except ValueError, RecursionError:
            return
        emit(visible_answer("\n".join(render_lines(ready, refs, (), ready)), evidence))

    for attempt in range(2):
        pending = ""
        sink = on_content if agent.strategy == "B" and agent.constraint == "free" else None
        with answer_content.set(sink):
            raw = ask(
                ANSWER + language + ("" if attempt else scientific_checks(q)),
                "final" if agent.strategy == "B" else "agent_synthesis",
                {"original_question": q} if attempt else query,
                sources,
            )
        try:
            rows = recover(raw, refs)
            break
        except ValueError, RecursionError:
            if sent:
                raise ProviderFailure("PROVIDER_RESPONSE_INVALID") from None
            continue
    else:
        raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
    draft = rows
    targets = {
        i: row
        for i, row in enumerate(rows, 1)
        if agent.constraint == "strict"
        or (agent.constraint == "guided" and (row.unverified or row.errors))
    }
    numbered = {
        str(i): row.text + " " + " ".join(f"[{k}]" for k in row.handles)
        for i, row in targets.items()
    }
    subject = dict(original_question=q, draft=numbered, scope="answer")
    review_sources = sources
    review_refs = refs
    if agent.constraint == "guided":
        subject["scope"] = "flagged paragraphs only, keep original line numbers"
        # Unverified citations need the original evidence pool to locate a source.
        if targets and not any(row.unverified for row in targets.values()):
            spans = {key.split(":")[0] for row in targets.values() for key in row.handles}
            review_sources = [s for s in sources if s["span"] in spans]
            review_refs = {k: v for k, v in refs.items() if k.split(":")[0] in spans}
    issues = []
    incomplete = False
    if targets:
        try:
            advice = ask(ADVISE, "agent_review", subject, review_sources)
            issues = [item for item in objections(advice, rows) if item["line"] in targets]
        except ValueError, RecursionError:
            incomplete = True
    for i, row in targets.items():
        if row.errors:
            issues.append(dict(line=i, reason="Recheck decimal sum", evidence=row.errors[0]))
    if issues:
        try:
            rows = revise(
                ask(
                    AMEND + language, "agent_revision", dict(subject, issues=issues), review_sources
                ),
                issues,
                rows,
                review_refs,
            )
        except ValueError, RecursionError:
            incomplete = True
    disputed = {item["line"] for item in issues}
    lines = render_lines(rows, refs, disputed, draft)
    if incomplete:
        lines.append("本轮科学复核未完成，请结合原文判断。")
    if isinstance(raw, PartialText):
        lines.append("模型输出已截断，以上为可读部分。")
    agent.delivery_summary = dict(
        paragraphs=len(rows),
        disputed=len(disputed),
        revised=sum(a != b for a, b in zip(rows, draft, strict=True)),
        incomplete=incomplete,
        truncated=isinstance(raw, PartialText),
        unverified=sum(r.unverified for r in rows),
    )
    answer = visible_answer("\n".join(lines), evidence)
    emit(answer)
    return answer
