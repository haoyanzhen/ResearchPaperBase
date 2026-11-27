"""Use a second, sandboxed rendering to confirm word boundaries on the pinned PDF page."""

import re
from functools import cache

from spellchecker import SpellChecker

from rpb.adapters.pdf_processing import FILE_LIMIT, TEXT_LIMIT, isolated

# Expand only typographic Latin ligatures. General Unicode compatibility folding
# would also rewrite units, exponents, and other scientifically meaningful glyphs.
LIGATURES = str.maketrans({"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"})
SPACE = re.compile(r"[ \t\r\n]+")
HARD_BREAK = re.compile(r"(?>\r\n|[\r\n])[ \t]*(?>\r\n|[\r\n])|[\f\v\u2028\u2029]")
PAGE_SCRIPT = """
import json, resource, sys
from pathlib import Path
import pdfplumber
resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
resource.setrlimit(resource.RLIMIT_FSIZE, (2_000_000, 2_000_000))
with pdfplumber.open(sys.argv[1]) as pdf:
    if len(pdf.pages) > 2000: raise ValueError("page limit")
    page = pdf.pages[PAGE_INDEX]
    text = page.extract_text()
    if len(text) > 200000: raise ValueError("text limit")
Path(sys.argv[2]).write_text(json.dumps({"text": text}, ensure_ascii=False))
"""


def extract_layout_page(read_pdf, number):
    try:
        raw = read_pdf()
        if len(raw) > FILE_LIMIT or not raw.startswith(b"%PDF-"):
            return ""
        value = isolated(PAGE_SCRIPT.replace("PAGE_INDEX", str(number - 1)), raw).get("text")
        return value if isinstance(value, str) and len(value) <= TEXT_LIMIT else ""
    except OSError, ValueError:
        return ""


def compact(text):
    return SPACE.sub("", text.translate(LIGATURES))


def layout_span(text, quote, *, source=False):
    """Find candidate byte-for-byte characters ignoring only spacing/Latin ligatures."""
    needle = compact(quote)
    if not needle:
        return None
    flat = compact(text)
    at = flat.find(needle)
    if at < 0:
        return None
    # More than one possible source location must veto an otherwise literal hit.
    starts = {}
    ends = {}
    cursor = 0
    for index, char in enumerate(text):
        if char in " \t\r\n":
            continue
        starts[cursor] = index
        cursor += len(char.translate(LIGATURES))
        ends[cursor] = index + 1
    result = None
    while at >= 0:
        start, end = starts.get(at), ends.get(at + len(needle))
        if start is not None and end is not None:
            raw = text[start:end]
            if not HARD_BREAK.search(raw) and (not source or permissible_spacing(raw, quote)):
                if result is not None:
                    return False
                result = (start, end)
        at = flat.find(needle, at + 1)
    return result


@cache
def frequent_words():
    return SpellChecker(language="en").word_frequency


def plausible_word_boundary(text, gap):
    left = re.search(r"[a-zA-Z]+$", text[:gap])
    right = re.match(r"[a-zA-Z]+", text[gap + 1 :])
    if not left or not right:
        return False
    # A narrow interword gap can disappear even in a geometric extraction.
    # Refuse common independent words on both sides rather than silently join
    # expressions such as "now here" and "the rapist".
    counts = frequent_words()
    return min(counts[left[0].lower()], counts[right[0].lower()]) >= 1000


def permissible_spacing(raw, quote):
    """Never merge numbers, units or identifiers, or invent a word boundary."""
    raw = SPACE.sub(" ", raw.translate(LIGATURES))
    quote = SPACE.sub(" ", quote.translate(LIGATURES))
    pos = 0
    for index, ch in enumerate(raw):
        if pos < len(quote) and ch == quote[pos]:
            pos += 1
        elif ch == " " and 0 < index < len(raw) - 1:
            before, after = raw[index - 1], raw[index + 1]
            if plausible_word_boundary(raw, index):
                return False
            if not (
                before.isascii()
                and before.isalpha()
                and (after in ".,;:!?" or (after.isascii() and after.islower()))
            ):
                return False
        else:
            return False
    return pos == len(quote)


def page_confirms(page, quote):
    # Keep word boundaries, digits, scientific symbols, and punctuation exactly
    # as rendered. A different paragraph or a repeated sentence cannot certify.
    needle = SPACE.sub(" ", quote.translate(LIGATURES)).strip()
    if not needle:
        return False
    rendered = SPACE.sub(" ", page.translate(LIGATURES))
    if not layout_span(page, quote):
        return False
    first = rendered.find(needle)
    if first < 0 or rendered.find(needle, first + 1) >= 0:
        return False
    # A substring of a longer identifier is not independent layout evidence.
    end = first + len(needle)
    return not (
        (first and rendered[first - 1].isalnum() and needle[0].isalnum())
        or (end < len(rendered) and rendered[end].isalnum() and needle[-1].isalnum())
    )
