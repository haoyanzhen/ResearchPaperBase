"""Read HTML body text using a static tree, without rendering or resource access."""

import re
from io import StringIO
from typing import cast
from xml.etree.ElementTree import Element

from tinyhtml5 import parse  # type: ignore[import-untyped]

from rpb.modules.construction.domain.material_table import is_delimited_table

_BLOCKS = frozenset(
    "address article aside blockquote br caption dd details dialog div dl dt fieldset figure "
    "figcaption footer form h1 h2 h3 h4 h5 h6 header hr legend li main menu nav ol p "
    "pre section summary table tr ul".split()
)
_OMIT = frozenset(
    "button canvas form iframe noembed noscript object script select style "
    "template textarea".split()
)
_HTML_TAGS = (
    _BLOCKS
    | _OMIT
    | frozenset(
        "a abbr audio b bdi bdo body cite code del dfn em head html i img input "
        "ins kbd label link mark meta output ruby s samp small span strong sub sup "
        "tbody td th thead time title u var video".split()
    )
)
_MARKUP = re.compile(r"<!doctype\s+html(?=[\s>])|<([a-z][\w-]*)(?=[\s/>])", re.IGNORECASE)
_WHITESPACE = re.compile(r"\s*")
_TEXT_SPACE = re.compile(r"[ \t\r\n\f]+")
_HIDDEN_STYLE = re.compile(
    r"(?:^|;)\s*(?:display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse))"
    r"\s*(?:!\s*important\s*)?(?:;|$)",
    re.IGNORECASE,
)


def _has_html_markup(text: str) -> bool:
    # Use source markup for recognition because the parser inserts html/body
    # elements even when the input is arbitrary plain text.
    position = 0
    while True:
        whitespace = _WHITESPACE.match(text, position)
        assert whitespace is not None
        position = whitespace.end()
        if text.startswith("<!--", position):
            close = text.find("-->", position + 4)
            if close < 0:
                return False
            position = close + 3
        elif text.startswith("<?xml", position):
            close = text.find("?>", position + 5)
            if close < 0:
                return False
            position = close + 2
        else:
            match = _MARKUP.match(text, position)
            return bool(match and (match[1] is None or match[1].lower() in _HTML_TAGS))


def _hidden(element: Element) -> bool:
    tag = element.tag
    return (
        not isinstance(tag, str)
        or tag.startswith("{")  # Foreign SVG/MathML is embedded content.
        or tag in _OMIT
        or "hidden" in element.attrib
        or (tag == "dialog" and "open" not in element.attrib)
        or bool(_HIDDEN_STYLE.search(element.get("style", "")))
    )


def _body_text(body: Element) -> str:
    paragraphs: list[str] = []
    parts: list[str] = []
    preformatted = False

    def finish() -> None:
        value = "".join(parts)
        parts.clear()
        value = value.strip("\n") if preformatted else _TEXT_SPACE.sub(" ", value).strip()
        if value.strip():
            paragraphs.append(value)

    # An explicit enter/leave traversal keeps text order for deep documents.
    stack = [(body, False, False)]
    while stack:
        element, leaving, include_tail = stack.pop()
        tag = element.tag
        if leaving:
            if tag in _BLOCKS:
                finish()
            if tag == "pre":
                preformatted = False
            if tag in {"td", "th"}:
                parts.append(" ")
        elif not _hidden(element):
            if tag in _BLOCKS:
                finish()
            if tag == "pre":
                preformatted = True
            stack.append((element, True, include_tail))
            if tag == "details" and "open" not in element.attrib:
                summary = element.find("summary")
                if summary is not None:
                    stack.append((summary, False, False))
            else:
                if element.text:
                    parts.append(element.text)
                stack.extend((child, False, True) for child in reversed(element))
            continue
        if include_tail and element.tail:
            parts.append(element.tail)
    finish()
    return "\n\n".join(paragraphs)


def extract_html_text(text: str) -> str | None:
    """Return deterministic body text, or None if the bytes do not describe HTML."""
    if not _has_html_markup(text):
        return None
    # A stream forces document input. The parser also supports filenames.
    document = cast(Element, parse(StringIO(text), namespace_html_elements=False))
    body = document.find("body")
    if body is None or _hidden(document):
        return ""
    # A renamed delimited file can begin with an HTML snippet in its first
    # field. Ignore this shape when commas are inside real HTML elements.
    unwrapped = (body.text, *(element.tail for element in body))
    if any(part and part.strip() for part in unwrapped) and is_delimited_table(text):
        return None
    return _body_text(body)
