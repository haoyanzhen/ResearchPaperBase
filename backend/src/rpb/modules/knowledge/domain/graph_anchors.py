"""Resolve model quotations within one unchanged, authorized text slice."""

import unicodedata
from typing import Any

from rpb.modules.knowledge.domain.graph_validation import Claim, Entity, validate_extraction


def exact_span(
    text: str, quote: str, prefix: str = "", suffix: str = "", *, conditional: bool = True
) -> tuple[int, int]:
    """Context is adjacent source text, never a hint for fuzzy matching."""
    if not all(isinstance(value, str) for value in (quote, prefix, suffix)) or not quote.strip():
        raise ValueError("invalid quotation")
    first = text.find(quote)
    if conditional and first >= 0 and text.find(quote, first + 1) < 0:
        return first, first + len(quote)
    needle = prefix + quote + suffix
    first = text.find(needle)
    # Advancing one code point also detects overlapping occurrences.
    if first < 0 or text.find(needle, first + 1) >= 0:
        raise ValueError("quotation is missing or ambiguous")
    start = first + len(prefix)
    return start, start + len(quote)


def name_span(text: str, item: dict, start: int, end: int) -> tuple[int, int]:
    """Filter exact entity occurrences by full-source lexical boundaries, then context."""
    quote, prefix, suffix = item["label"], item.get("prefix", ""), item.get("suffix", "")
    if not all(isinstance(x, str) for x in (quote, prefix, suffix)) or not quote.strip():
        raise ValueError("invalid quotation")

    def word(char: str) -> bool:
        return unicodedata.category(char)[0] in "LNM" or unicodedata.category(char) == "Pc"

    def joined(position: int, direction: int) -> bool:
        if not 0 <= position < len(text):
            return False
        char = text[position]
        if word(char):
            return True
        # Hyphens, dots and slashes join model/version names only with a name beyond them.
        if char in "./-‐‑":
            beyond = position + direction
            while 0 <= beyond < len(text) and text[beyond] in "./-‐‑":
                beyond += direction
            return 0 <= beyond < len(text) and word(text[beyond])
        return char in "+#"

    candidates = []
    position = text.find(quote, start, end)
    while position >= 0:
        right = position + len(quote)
        if not joined(position - 1, -1) and not joined(right, 1):
            candidates.append((position, right))
        position = text.find(quote, position + 1, end)
    if len(candidates) == 1:
        return candidates[0]
    candidates = [
        (left, right)
        for left, right in candidates
        if left - len(prefix) >= start
        and right + len(suffix) <= end
        and text[left - len(prefix) : left] == prefix
        and text[right : right + len(suffix)] == suffix
    ]
    if len(candidates) != 1:
        raise ValueError("quotation is missing or ambiguous")
    return candidates[0]


def anchored_span(
    text: str,
    item: dict,
    quote_key: str,
    *,
    conditional: bool,
    structure_scopes: dict | None = None,
    name_boundary: bool = False,
) -> tuple[int, int]:
    start, end = 0, len(text)
    if "structure_id" in item:
        identity = item["structure_id"]
        if (
            not isinstance(identity, str)
            or structure_scopes is None
            or identity not in structure_scopes
        ):
            raise ValueError("unknown structure identity")
        start, end = structure_scopes[identity]
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
            raise ValueError("invalid trusted structure range")
    if name_boundary and quote_key == "label":
        return name_span(text, item, start, end)
    left, right = exact_span(
        text[start:end],
        item[quote_key],
        item.get("prefix", ""),
        item.get("suffix", ""),
        conditional=conditional,
    )
    return start + left, start + right


def resolve_extraction(
    text: str,
    proposal: Any,
    *,
    conditional: bool = True,
    structure_scopes: dict | None = None,
    name_boundary: bool = False,
) -> tuple[list[Entity], list[Claim]]:
    """Resolve every anchor, then apply the existing span/type/support validator."""
    if not isinstance(proposal, dict) or set(proposal) != {"entities", "claims"}:
        raise ValueError("invalid extraction")
    entities, claims = proposal["entities"], proposal["claims"]
    if not isinstance(entities, list) or not isinstance(claims, list):
        raise ValueError("invalid extraction")
    if len(entities) > 100 or len(claims) > 200:
        raise ValueError("extraction limit exceeded")
    resolved: dict[str, list[dict[str, Any]]] = {"entities": [], "claims": []}
    for name, items, required, quote_key in (
        ("entities", entities, {"kind", "label"}, "label"),
        ("claims", claims, {"source", "target", "predicate", "quote"}, "quote"),
    ):
        for item in items:
            if not isinstance(item, dict) or not required <= set(item) <= required | {
                "prefix",
                "suffix",
            } | ({"structure_id"} if structure_scopes is not None else set()):
                raise ValueError("invalid quotation schema")
            start, end = anchored_span(
                text,
                item,
                quote_key,
                conditional=conditional,
                structure_scopes=structure_scopes,
                name_boundary=name_boundary,
            )
            resolved[name].append(
                {**{key: item[key] for key in required}, "start": start, "end": end}
            )
    return validate_extraction(text, resolved)
