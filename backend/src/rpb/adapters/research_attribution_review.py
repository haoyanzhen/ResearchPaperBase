"""Resolve narrowly evidenced author antecedents within one retrieved passage."""

import re

from rpb.adapters.research_scientific_review import ANCHOR, cited_claims, resolve_anchor

SURNAME = r"(?:(?:[Vv]an|[Vv]on|[Dd]e|[Dd]el)\s+)?[A-ZÀ-ÖØ-Þ][^\W\d_]*(?:[-’'][^\W\d_]+)*"
PERSON = rf"{SURNAME}(?:\s+et\s+al\.)?"
YEAR = r"\(\s*\d{4}[a-z]?\s*\)"
AUTHOR = rf"{PERSON}(?:\s*{YEAR})?"
ROSTER = rf"{AUTHOR}(?:(?:\s+and\s+|,\s+(?:and\s+)?){AUTHOR})*"
DATED = re.compile(rf"(?<![A-Za-z])(?P<person>{PERSON})\s*(?P<year>{YEAR})")
NAMES = re.compile(SURNAME)
RELATIVE = re.compile(r"who\b", re.I)
POSSESSIVE = re.compile(r"in\s+their\s+(?:formulation|model|study|analysis)\b", re.I)
THEY_STUDY = re.compile(
    r"they\s+(?:derived|proposed|developed|found|reported|showed|demonstrated)\b", re.I
)
ACTIVE_STUDY = re.compile(
    rf"^(?:In parallel,\s+)?(?P<authors>{ROSTER})\s+"
    r"(?:appl|analy[sz]|stud|investigat|introduc|propos|deriv|report|"
    r"explor|develop|model|present|show|demonstrat)\w*\b"
)
RELATIVE_AUTHORS = re.compile(rf"(?:^|\bworks?\s+by\s+)(?P<authors>{ROSTER}),\s*$")
CLAIM_AUTHORS = re.compile(
    rf"(?<![A-Za-z])(?P<authors>{ROSTER})(?=\s*(?:等人|等的|\banaly[sz]|\bstud|\binvestigat|"
    r"\bintroduc|\bpropos|\bderiv|\breport|\bexplor|\bdevelop|\bpresent|\bdemonstrat))"
)
ATTRIBUTION_SUFFIX = re.compile(
    rf"(?:\baccording to|\battributed to|\breported by|\bcredited to)\s+(?P<authors>{ROSTER})",
    re.ASCII,
)
QUESTION_AUTHOR = re.compile(
    rf"\b(?:did|does|do)\s+(?P<authors>{ROSTER})\s+"
    r"(?:find|report|derive|study|show|propose|conclude|observe)\b"
)
NAMED_CITATION = re.compile(rf"(?<![A-Za-z])({SURNAME})(?=\s*(?:et\s+al\.|等人|{YEAR}))")
ERROR = (
    "The author attribution needs a unique continuous quotation in this evidence identifying "
    "the same author(s) and their result. Include the original antecedent of 'who' or 'their'."
)


def _flat(value):
    return " ".join(value.split())


def _people(roster):
    return {_flat(m[0]) for m in NAMES.finditer(roster)}


def _sentence_start(text, end):
    # 'et al.' inside an author citation does not end a sentence.
    for match in reversed(list(re.finditer(r"[.!?]\s+", text[:end]))):
        if not re.search(r"\b(?:al|Fig|Eq|Dr)\.$", text[: match.start() + 1]):
            return match.end()
    return 0


def _names(prose, patterns):
    claim_people = {_flat(m[1]) for m in NAMED_CITATION.finditer(prose)}
    for pattern in patterns:
        for match in pattern.finditer(prose):
            claim_people.update(_people(match["authors"]))
    return claim_people - {"They", "Their", "We", "The", "Who"}


def _expand(claim, question, item, quote):
    claim_people = _names(claim, (CLAIM_AUTHORS, ATTRIBUTION_SUFFIX))
    question_people = _names(question, (QUESTION_AUTHOR, ATTRIBUTION_SUFFIX))

    bounds = resolve_anchor(item, quote)
    if bounds is None:
        return None, False  # Ordinary validation handles missing and ambiguous anchors.
    start, end = bounds
    text = item["excerpt"]
    sentence = _sentence_start(text, start)
    # The selected source substring may begin mid-clause, e.g. "valid for arbitrary PSFs"
    # in "They derived ... valid for arbitrary PSFs". Inspect only its own source sentence.
    relative = RELATIVE.match(text[start:end])
    who_start = start
    if not relative:
        relatives = list(re.finditer(r"\bwho\b", text[sentence:start], re.I))
        if len(relatives) == 1:
            relative = relatives[0]
            who_start = sentence + relative.start()
            # A change of subject ends the relative clause's supported attribution.
            if re.search(r";|\b(?:whereas|but)\b|,\s*(?:and\s+)?[A-Z][a-z]", text[who_start:start]):
                return None, True
        elif relatives:
            return None, True
    if not relative and not (
        POSSESSIVE.match(text[sentence:]) or THEY_STUDY.match(text[sentence:])
    ):
        return None, False
    if item.get("citation_structure") == "table":
        return None, True
    if relative:
        before = _sentence_start(text, start)
        author = RELATIVE_AUTHORS.search(text[before:who_start])
    else:
        boundary = re.search(r"[.!?]\s*$", text[:sentence])
        if not boundary:
            return None, True
        before = _sentence_start(text, boundary.start())
        author = ACTIVE_STUDY.match(text[before : boundary.start()])
        # Adjacent studies or another named party can change the pronoun's antecedent.
        if author and re.search(
            r"\bet\s+al\.|\(\s*\d{4}|\b(?:whereas|unlike|according to)\b|"
            r"\b(?:by|with|and|than|from|of)\s+[A-Z][a-z]",
            text[before + author.end() : boundary.start()],
        ):
            return None, True
    if not author:
        return None, True
    source_people = _people(author["authors"])
    if any(names and names != source_people for names in (claim_people, question_people)):
        return None, True
    roster = _flat(author["authors"])
    # The question may constrain identity but can never supply an author antecedent.
    identity_text = claim + (" " + question if question_people else "")
    claim_years = {m[0].strip("() ") for m in re.finditer(YEAR, identity_text)}
    source_years = set(re.findall(r"\d{4}[a-z]?", roster))
    if claim_years and claim_years != source_years:
        return None, True
    # Bind each supplied author/date pair, including multi-author lists and swapped dates.
    for m in DATED.finditer(identity_text):
        if _flat(m[0]) not in roster:
            return None, True
    for m in DATED.finditer(text):
        competing_year = _flat(m["year"])[1:-1] not in source_years
        if competing_year and _people(m["person"]) & source_people:
            # An explicit date for another author cannot disambiguate this author's surname.
            if not any(
                _people(c["person"]) == _people(m["person"]) for c in DATED.finditer(identity_text)
            ):
                return None, True
    expanded = text[before + author.start("authors") : end]
    if resolve_anchor(item, expanded) != (before + author.start("authors"), end):
        return None, True
    return expanded, False


def prepare_attribution(draft, items, question=""):
    """Expand a unique author antecedent before review; unresolved attribution gets one repair."""
    by_id = {item["evidence"]["id"]: item for item in items}
    replacements = []
    errors = []
    for refs, claim in cited_claims(draft):
        for identity, quote in refs:
            item = by_id.get(identity)
            replacement, ambiguous = (
                _expand(claim, question, item, quote) if item else (None, False)
            )
            replacements.append(replacement)
            if ambiguous:
                errors.append(ERROR)
    replacements = iter(replacements)

    def substitute(match):
        replacement = next(replacements, None)
        return f"[{match[1]}] «{replacement}»" if replacement else match[0]

    return ANCHOR.sub(substitute, draft), list(dict.fromkeys(errors))
