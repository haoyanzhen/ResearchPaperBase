"""Decide on review effects independently of the model's free-form explanation."""

import re
from decimal import Decimal, localcontext

from .agent import exact, plain, require

LABELS = {
    "interpretation": "推论",
    "proposal": "研究建议",
    "assumption": "条件假设",
    "discussion": "可能解释",
}
PROSE = {"direct", *LABELS}
_SOFT = re.compile(r"c([1-8]): (L3 (?:style|optional)|L2 (?:alternative|conditional))")
_HEDGE = re.compile(
    r"可能|建议|若|假设|有待|尚需|或许|\b(?:may|might|if|could|propose|suggest)\b", re.I
)
_STRONG = re.compile(
    r"不可能|成功了|已确认|\d|%|％|证明|证实|确定|必然|一定|肯定|保证|导致|因果|排除|唯一|显著|必定|"
    r"\b(?:prov\w*|certain\w*|caus\w*|will|must|always|"
    r"never|confirmed|guarantee\w*)\b",
    re.I,
)


class IntegrityError(ValueError):
    """A reviewer flagged a non-negotiable evidence or identity problem."""


def adjudicate(issues, claims, local=None):
    """Return blocking issues and positions to qualify. No searching inside an issue."""
    blockers = []
    disputed = set()
    for raw in issues:
        issue = plain(raw, 1200)
        if re.search(r"(?<![a-z0-9])L0(?![a-z0-9])", issue, re.I):
            raise IntegrityError()
        m = _SOFT.fullmatch(issue)
        if m:
            i = int(m[1]) - 1
            if i < len(claims) and (local is None or local == i):
                c = claims[i]
                if m[2].startswith("L3"):
                    continue
                if (
                    c["kind"] in LABELS
                    and c["sources"]
                    and _HEDGE.match(c["text"])
                    and not re.search(r"[。！？.!?;；].", c["text"])
                    and not _STRONG.search(c["text"])
                ):
                    disputed.add(i)
                    continue
        blockers.append(issue)
    return blockers, disputed


_NUMBER = re.compile(r"(?:0|[1-9][0-9]{0,8})(?:\.[0-9]{1,9})?")
_UNIT = re.compile(
    r"\s*(percentage points?|percent|%|mas|mJy|"
    r"ms|nm|mm|cm|km|m|s|Hz|K|rad|degrees?)(?![A-Za-z0-9/^²])"
)
_BASE = re.compile(
    r"(?:^|[，,。:：?？]|假设|假定|若|给定|assuming |given )"
    r"\s*(?:基率|先验概率|患病率|prevalence|base rate)"
    r"\s*(?:为|是|of|is|=)?\s*([0-9]{1,3}(?:\.[0-9]{1,6})?)\s*[%％]",
    re.I,
)
_ROLES = {
    "bounds": ("passed", "observed", "total"),
    "quadrature": ("error_a", "error_b"),
    "ppv": ("sensitivity", "false_positive_rate"),
}


def _operand(source, visible, role, sentence_break):
    exact(source, "span", "quote", "value")
    item = visible[source["span"]]
    text = item["excerpt"]
    sentence = source["quote"]
    require(sentence in [s.strip() for s in sentence_break.split(text)])
    require(text.count(sentence) == 1)
    value = plain(source["value"], 20)
    require(_NUMBER.fullmatch(value) is not None)
    matches = list(
        re.finditer(
            r"(?<![\w.,+−–—/-])" + re.escape(value) + r"(?![\w/]|[.,]\d|[-–—])", sentence, re.ASCII
        )
    )
    require(len(matches) == 1)
    start, end = matches[0].span()
    require(not re.search(r"[-+−–—≈<>~/*×÷^]\s*$", sentence[:start]))
    require(
        not re.search(
            r"(?:[≤≥±≲≳约近至到]|\d\s+|at least|at most|roughly|around|"
            r"about|approximately|less than|more than|between|to\b)\s*$",
            sentence[:start],
            re.I,
        )
    )
    suffix = sentence[end:]
    if role in ("passed", "observed", "total"):
        require(
            re.match(
                r"^(?:[.,;:]|$|\s+(?:of|out|were|are|had|have|"
                r"subjects|objects|stars|samples|cases|systems|patients|trials|"
                r"passed|tested|observed|positive|successes|events|"
                r"injections|detections|and|with|in|from)\b)",
                suffix,
                re.I,
            )
        )
    off = item["evidence"]["locator"]["start_offset"] + text.index(sentence)
    unit = _UNIT.match(sentence, end)
    if unit:
        require(
            re.match(
                r"^(?:[.,;:]|$|\s+(?:at one standard deviation(?=[.,;:]|$)|"
                r"and|or|with|respectively|was|is|for|in)\b)",
                sentence[unit.end() :],
                re.I,
            )
        )
    return dict(
        role=role,
        value=value,
        unit=unit[1] if unit else "",
        evidence_id=item["evidence"]["id"],
        range=[off + start, off + end],
    )


def _display(number):
    return format(number, ".9g") if number else "0"


def calculate(claim, visible, question, sentence_break):
    """Validate anchors and units before evaluating a closed set of formulae."""
    op = plain(claim["operator"])
    require(op in _ROLES and len(claim["sources"]) == len(_ROLES[op]))
    operands = [
        _operand(src, visible, role, sentence_break)
        for src, role in zip(claim["sources"], _ROLES[op], strict=True)
    ]
    require(len({(x["evidence_id"], tuple(x["range"])) for x in operands}) == len(operands))
    with localcontext() as ctx:
        ctx.prec = 36
        units = [x["unit"] for x in operands]
        values = [Decimal(x["value"]) for x in operands]
        if op == "bounds":
            require(all(not u for u in units) and all(x["value"].isdigit() for x in operands))
            k, n, total = map(int, values)
            require(k <= n <= total and total > 0)
            upper = k + total - n
            low, high = [_display(Decimal(100) * x / total) for x in (k, upper)]
            result = [low, high]
            text = (
                f"按已通过 {k}、已观察 {n}、总数 {total} 计算，若其余结局未知，"
                f"通过比例下界为 {k}/{total}（{low}%），"
                f"上界为 ({k}+{total}−{n})/{total} = {upper}/{total}（{high}%）。"
            )
        elif op == "quadrature":
            require(units[0] == units[1] and units[0] and units[0] not in ("percent", "%"))
            a, b = values
            result = _display((a * a + b * b).sqrt())
            text = f"若两项标准误差独立，合并标准误差为 √({a}² + {b}²) ≈ {result} {units[0]}。"
        else:
            require(all(u in ("percent", "%") for u in units))
            rates = list(_BASE.finditer(question))
            require(len(rates) == 1 and len(re.findall(r"[%％]", question)) == 1)
            base = rates[0]
            require(
                re.match(
                    r"^(?:$|[，。；？,;?]|\s+(?:what|calculate|estimate|find)\b)",
                    question[base.end() :].rstrip(),
                    re.I,
                )
            )
            p = Decimal(base[1])
            t, f = values
            require(max(t, f, p) <= 100)
            den = t * p + f * (100 - p)
            require(den > 0)
            result = _display(100 * t * p / den)
            text = (
                f"若题设基率为 {p}%，灵敏度 {t}% 和假阳性率 {f}% 适用，"
                f"阳性预测值为 {t}×{p}/({t}×{p}+{f}×(100−{p})) ≈ {result}%。"
            )
            operands.append(
                dict(role="prevalence", value=base[1], unit="%", question_range=list(base.span(1)))
            )
    return text, dict(operator=op, operands=operands, value=result, scope="conditional")
