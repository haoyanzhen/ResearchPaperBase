"""Conservative projection of single-clause, endpoint-anchored scientific statements."""

import re

REVISION = "direct-clause-v1"


def project_assertion(text, start, end, source, target):
    """Offsets are relative to the same frozen chunk. Unsupported syntax stays untyped."""
    left, right = source
    other, last = target
    if not 0 <= start <= left < right < other < last <= end <= len(text):
        return None
    # Require a complete sentence; a short model quote could hide attribution or negation.
    if start and text[:start].rstrip() and not text[:start].rstrip().endswith((".", "!", "?")):
        return None
    clause = text[start:end].rstrip()
    if not clause.endswith(".") or re.search(r"[.!?;]", clause[:-1]):
        return None
    # A model can put a qualifier inside the noun span. Do not discard it by
    # interpreting the remaining verb alone (e.g. "flux only in isolated fields").
    for name in (text[left:right], text[other:last]):
        if not re.fullmatch(r"[\w -]+(?: \([A-Z]+\))?", name) or re.search(
            r"\b(only|not|never|no|if|unless|under|in|when|whether|may|might|can|could|"
            r"outside|during|without|except|despite|after|before|provided|cannot|unlikely|according|"
            r"will|would|that|reports?|and|or|but|possibly|sometimes|always|neither)\b",
            name,
            re.I,
        ):
            return None
    prefix = text[start:left].strip()
    speaker = re.fullmatch(r"([A-Z][a-z]+) reports? that(?: the)?", prefix)
    if prefix not in {"", "The", "Yet,", "Yet, the"} and speaker is None:
        return None
    link = " ".join(text[right:other].lower().split())
    match = re.fullmatch(
        r"(?:(only) )?(achieves?|estimates?|does not estimate|do not estimate|is computed from)"
        r"(?: the)?",
        link,
    )
    if not match:
        return None
    suffix = text[last : start + len(clause) - 1].strip()
    # A nonrestrictive definition of the input can follow a complete derivation.
    # Keep its full span as support. It does not contribute a second asserted edge.
    if (
        match[2] == "is computed from"
        and re.fullmatch(r",\s+which\s+quantifies\s+[\w\s-]+", suffix)
        and not re.search(
            r"\b(if|only|unless|except|although|but|when|whereas|under|assuming|provided)\b",
            suffix,
            re.I,
        )
    ):
        suffix = ""
    condition = re.fullmatch(r"(only )?(under|in) ([\w\s-]+)", suffix) if suffix else None
    if suffix and condition is None or match[1] and condition is None:
        return None
    if condition and re.search(
        r"\b(and|or|but|if|unless|except|which|when|that|not)\b", suffix, re.I
    ):
        return None
    verb = match[2]
    if match[1] and (verb not in {"achieve", "achieves"} or condition[2] != "under"):
        return None
    if "not" in verb and condition and condition[1]:
        return None
    return {
        "revision": REVISION,
        "predicate": "computed_from"
        if verb == "is computed from"
        else "achieves"
        if verb.startswith("achieve")
        else "estimates",
        "assertion_mode": "necessary_only"
        if match[1] or condition and condition[1]
        else "asserted",
        "negative": "not" in verb,
        "attributed_to": speaker[1] if speaker else None,
        "condition": suffix or None,
    }
