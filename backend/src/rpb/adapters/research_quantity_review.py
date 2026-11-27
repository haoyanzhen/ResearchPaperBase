"""Check explicit bounds on deviations from a nominal value in scientific citations."""

import re
import unicodedata

# Math extracted from PDFs may carry indices such as J,j(n) between the symbol
# and the defining verb. Do not search beyond the current mathematical token.
SYMBOL = r"(?P<symbol>[α-ωΑ-Ω]|(?<![A-Za-z])[A-Z](?![A-Za-z]))"
INDEX = r"[ \t]*(?:[A-Za-z][A-Za-z0-9_,^{}()]*)?"
DEFINITION = re.compile(
    SYMBOL + INDEX + r"\s*(?:bounds|limits|is (?:an? )?(?:upper )?bound on)\s+"
    r"(?:the )?(?:absolute )?(?:deviation|departure|difference)\s+from\s+"
    r"(?:this |the |its )?nominal\b"
)
SHORTHAND = re.compile(r"(?i:\bvariance bounds?)\s*" + SYMBOL)
DEVIATION = re.compile(r"deviat|departur|discrepanc|difference|偏差|偏离|偏移|之差|差值", re.I)
NOMINAL = re.compile(r"nominal|reference value|名义|标称|参考值|基准值", re.I)
BOUND = re.compile(r"\bbounds?\b|\blimits?\b|\bbounded\b|界|约束|限制", re.I)
VARIANCE = re.compile(r"\bvariance\b|方差", re.I)
UNDEFINED = re.compile(
    r"(?:does not|doesn't|cannot|not|isn't|unclear|unknown|undefined|unspecified).{0,42}"
    r"(?:defin|specif|bound|meaning|refer)|(?:not defined|未.{0,12}(?:定义|明确|说明)|"
    r"无法.{0,12}(?:确定|判断|确认)|不清楚)",
    re.I,
)


def _mentions(text, symbol):
    if symbol in text and not symbol.isascii():
        return True
    if symbol.isascii():
        return re.search(r"(?<!\w)" + re.escape(symbol) + r"(?!\w)", text) is not None
    name = unicodedata.name(symbol, "").split()[-1].lower()
    return re.search(r"(?<![a-zA-Z])" + name + r"(?![a-zA-Z])", text, re.I) is not None


AMBIGUOUS_BOUND = re.compile(
    r"\b(?:variance bound|bound on (?:the )?variance)\b|方差(?:上|下)?界", re.I
)
DIRECT_BOUND = re.compile(
    r"\b(?:bounds|limits) (?:the )?(?:estimator.s )?variance(?: itself)?\b"
    r"(?!\s+(?:deviation|difference|departure))|(?:约束|限制)(?:估计器)?方差本身",
    re.I,
)
NEGLIGIBLE = re.compile(
    r"negligib|vanish|tends? to zero|趋(?:近|于)零|可忽略|可以忽略|微不足道", re.I
)


VANISHING_VARIANCE = re.compile(
    r"(?<!nominal )\bvariance(?: itself)? (?:becomes negligible|vanishes|tends to zero)"
    r"|(?<!名义)(?<!标称)方差(?:本身)?(?:变得)?(?:可忽略|趋于零|趋近零)",
    re.I,
)


NEGATION = re.compile(r"(?:does not|is not|isn't|doesn't|never|not|不|并非|不是|未)\s*$", re.I)


def _affirmative(pattern, text):
    return any(not NEGATION.search(text[: m.start()]) for m in pattern.finditer(text))


# In "S denotes the nominal variance ..., while B bounds the deviation from
# this nominal value", citing the latter clause alone hides what "this" denotes.
NOMINAL_ANTECEDENT = re.compile(
    r"(?P<term>" + SYMBOL + r"[ \t]*(?:[0-9²³]+)?[ \t]*(?:[A-Za-z][A-Za-z0-9_,^{}()]*)?"
    r")\s*(?:denotes|is) (?:the )?nominal variance\b(?: of the estimator)?"
)


CONCENTRATION = re.compile(r"concentrat|集中", re.I)


def _uses_term(text, term, symbol):
    """Accept PDF/TeX typography while retaining the term’s power and all indices."""

    def compact(value):
        name = unicodedata.name(symbol).split()[-1].lower()
        value = re.sub(rf"\\{name}(?![A-Za-z])", symbol, value)
        return re.sub(r"[\s_^{}]", "", unicodedata.normalize("NFKC", value))

    return bool(re.search(re.escape(compact(term)) + r"(?![0-9(,])", compact(text)))


def _source_definitions(symbol, parents):
    """Yield an antecedent and its continuous source text through the bounded reference."""
    for text in parents:
        for match in DEFINITION.finditer(text):
            if match["symbol"] != symbol or "this nominal" not in match[0]:
                continue
            start = text.rfind(".", 0, match.start()) + 1
            antecedents = list(NOMINAL_ANTECEDENT.finditer(text, start, match.start()))
            if antecedents:
                antecedent = antecedents[-1]
                end = re.match(r"\s+(?:value|variance)\d*\b", text[match.end() :])
                if end is not None:
                    yield antecedent[0], text[antecedent.start() : match.end() + end.end()]


def quantity_issues(cited_claims, items, question):
    """A definition may precede a trend claim, but each stated trend needs its own citation."""
    sources = {i["evidence"]["id"]: " ".join(i["excerpt"].split()) for i in items}
    asks_deviation = bool(DEVIATION.search(question) and VARIANCE.search(question))
    previous = set()
    named_references = set()
    findings = []
    for refs, claim in cited_claims:
        parent_ids = {k for k, _ in refs}
        quotes = [" ".join(q.split()) for _, q in refs]
        defined = {m["symbol"] for k in parent_ids for m in DEFINITION.finditer(sources[k])}
        shorthand = (
            {m["symbol"] for k in parent_ids for m in SHORTHAND.finditer(sources[k])}
            if asks_deviation
            else set()
        )
        candidates = defined | shorthand
        if (
            asks_deviation
            and candidates
            and _affirmative(VANISHING_VARIANCE, claim)
            and not any(VANISHING_VARIANCE.search(q) for q in quotes)
        ):
            findings.append(
                "The source reports a trend for the bound. The cited words do not "
                "establish that estimator variance itself vanishes."
            )
        if asks_deviation and defined and NOMINAL.search(claim):
            for k in parent_ids:
                for m in NOMINAL_ANTECEDENT.finditer(sources[k]):
                    symbol, term = m["symbol"], m["term"]
                    if not _mentions(claim, symbol):
                        continue
                    passages = [" ".join(q.split()) for source_id, q in refs if source_id == k]
                    states_concentration = bool(CONCENTRATION.search(claim))
                    cites_concentration = any(
                        CONCENTRATION.search(q) and _uses_term(q, term, symbol) for q in passages
                    )
                    if states_concentration and not any(
                        CONCENTRATION.search(q) and _uses_term(q, term, symbol) for q in quotes
                    ):
                        findings.append(
                            f"Quote the sentence supporting concentration around {term}, "
                            "not only the sentence defining its nominal value."
                        )
                    if any(m[0] in q for q in passages):
                        if _uses_term(claim, term, symbol):
                            named_references.add((k, term))
                        continue
                    if (
                        (k, term) in named_references
                        and _uses_term(claim, term, symbol)
                        and states_concentration
                        and cites_concentration
                    ):
                        continue
                    findings.append(
                        f"To identify {symbol} as the nominal estimator variance, "
                        f"cite the definition including «{m[0]}» with this claim."
                    )
        symbols = {s for s in candidates if _mentions(claim, s)}
        if (
            not symbols
            and asks_deviation
            and len(candidates) == 1
            and AMBIGUOUS_BOUND.search(claim)
            and not re.search(r"[α-ωΑ-Ω]|\b[A-Z]\b", claim)
        ):
            symbols = candidates
        established = set()
        for symbol in symbols:
            if (
                UNDEFINED.search(claim)
                and symbol not in defined
                and not _affirmative(DIRECT_BOUND, claim)
                and not _affirmative(AMBIGUOUS_BOUND, claim)
            ):
                continue
            describes_bound = bool(BOUND.search(claim) or DEVIATION.search(claim))
            if symbol not in defined:
                if describes_bound:
                    findings.append(
                        f"The excerpt gives the trend for {symbol} but does not define what "
                        "it bounds. State its trend and disclose that the bounded quantity "
                        "is unspecified."
                    )
                continue
            has_definition = DEVIATION.search(claim) and NOMINAL.search(claim)
            cited_definition = any(
                m["symbol"] == symbol for q in quotes for m in DEFINITION.finditer(q)
            )
            previous_definition = any((k, symbol) in previous for k in parent_ids)
            trend_only = (
                previous_definition
                and NEGLIGIBLE.search(claim)
                and not (
                    _affirmative(AMBIGUOUS_BOUND, claim)
                    or _affirmative(DIRECT_BOUND, claim)
                    or NOMINAL.search(claim)
                )
            )
            if not trend_only and (describes_bound or (asks_deviation and not previous_definition)):
                definitions = list(_source_definitions(symbol, (sources[k] for k in parent_ids)))
                hint = ""
                if len(set(definitions)) == 1:
                    hint = (
                        " Name the estimator’s nominal variance as the reference in your answer. "
                        "For this definition cite the complete source span, including its "
                        f"antecedent: «{definitions[0][1]}»."
                    )
                if not has_definition or _affirmative(DIRECT_BOUND, claim):
                    findings.append(
                        f"Identify {symbol} as bounding the deviation from the nominal "
                        "value, not the variance itself. Cite the defining sentence; also "
                        "cite the trend when reporting it." + hint
                    )
                elif not cited_definition:
                    findings.append(
                        f"Quote the clause defining what deviation {symbol} bounds and its "
                        "nominal reference for this conclusion." + hint
                    )
                elif any("this nominal" in q for q in quotes) and any(
                    not any(antecedent in q for q in quotes) for antecedent, _ in definitions
                ):
                    findings.append(
                        "The quoted definition says 'this nominal value'. Include the preceding "
                        "clause naming the nominal estimator variance in the citations for "
                        "this claim, e.g. quote the complete defining sentence." + hint
                    )
                else:
                    established.update(
                        (k, symbol)
                        for k, q in refs
                        if any(
                            m["symbol"] == symbol for m in DEFINITION.finditer(" ".join(q.split()))
                        )
                    )
            if NEGLIGIBLE.search(claim) and not any(
                _mentions(q, symbol) and NEGLIGIBLE.search(q) for q in quotes
            ):
                findings.append(
                    f"Quote the passage reporting that {symbol} becomes negligible, in "
                    "addition to any definition cited for this claim."
                )
        previous = established
    return list(dict.fromkeys(findings))
