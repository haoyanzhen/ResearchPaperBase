"""Document-scoped spelling hints, expressed solely as original separator offsets."""

import logging
import re
from functools import lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from dehyphen import FlairScorer, count_words, format_to_paragraph, paragraph_to_format
from dehyphen.dehyphen import HYPHENS

from rpb.adapters.research_dehyphen_models import WEIGHTS, cache_directory, copy_verified
from rpb.adapters.research_scientific_review import possible_hard_compound

logger = logging.getLogger(__name__)
# Only these physical line endings may produce a citation edit.
END = re.compile(r"(?<=[A-Za-z])[-\u00ad][ \t]*(?:\r\n|[\r\n])$")
NEXT = re.compile(r"[ \t]*(?=[A-Za-z])")


@lru_cache(maxsize=1)
def _local_scorer(directory):
    # Give the upstream loader private, already-verified files, so it cannot
    # race a cache replacement or invoke its download-on-missing behavior.
    with TemporaryDirectory(prefix="rpb-dehyphen-") as temp:
        target = Path(temp) / "embeddings"
        target.mkdir()
        for name, digest in WEIGHTS.items():
            with (directory / "embeddings" / name).open("rb") as source:
                copy_verified(source, target / name, digest)
        return FlairScorer(lang="en", fast=True, cache=temp)


def _paragraphs(page):
    """Yield the original lines for each paragraph without crossing a hard boundary."""
    result = []
    lines = []
    start = offset = 0
    for line in page.splitlines(keepends=True):
        if line.strip():
            if not lines:
                start = offset
            lines.append(line)
        if lines and (not line.strip() or line.endswith(("\v", "\f", "\u2028", "\u2029"))):
            result.append((start, lines))
            lines = []
        offset += len(line)
    if lines:
        result.append((start, lines))
    return result


def _removed_ranges(start, raw, rendered, printed_compounds):
    """Align the upstream output. Any change other than spacing and line-end glyphs fails closed."""
    result = []
    offset = start
    pos = 0
    for index, line in enumerate(raw):
        chars = "".join(line.split())
        wrapped = index + 1 < len(raw) and chars[-1] in HYPHENS
        literal = chars[:-1] if wrapped else chars
        if not rendered.startswith(literal, pos):
            return ()
        pos += len(literal)
        if wrapped:
            printed = "-" if chars[-1] == "\u00ad" else chars[-1]
            if rendered.startswith(printed, pos):
                pos += 1
            elif (left := END.search(line)) and (right := NEXT.match(raw[index + 1])):
                lhs = re.search(r"[A-Za-z]+$", line[: left.start()])[0]
                rhs = re.match(r"[A-Za-z]+", raw[index + 1][right.end() :])[0]
                if line[left.start()] != "-" or (
                    (lhs.casefold(), rhs.casefold()) not in printed_compounds
                    and not possible_hard_compound(lhs, rhs)
                ):
                    result.append((offset + left.start(), offset + len(line) + right.end()))
        offset += len(line)
    return tuple(result) if pos == len(rendered) else ()


def document_breaks(pages):
    """Compute possible joins by page; absent weights leave ordinary lookup available."""
    try:
        scorer = _local_scorer(cache_directory())
    except (OSError, ValueError, RuntimeError) as exc:
        logger.warning("dehyphen model unavailable (%s)", type(exc).__name__)
        return tuple(() for _ in pages)
    parsed = [
        [(start, raw, paragraph_to_format(raw)) for start, raw in _paragraphs(page)]
        for page in pages
    ]
    words = count_words(lines for page in parsed for _, _, lines in page)
    # Lookahead includes overlapping components of longer printed compounds.
    printed_compounds = {
        (left.casefold(), right.casefold())
        for page in pages
        for left, right in re.findall(r"([A-Za-z]+)(?=[-‐‑]([A-Za-z]+))", page)
    }
    result = []
    for page in parsed:
        ranges = []
        for start, raw, lines in page:
            if not any(END.search(line) for line in raw[:-1]):
                continue
            try:
                rendered = format_to_paragraph(scorer.dehyphen_paragraph(lines, words=words))
            except ValueError, RuntimeError, ArithmeticError:
                continue
            ranges.extend(_removed_ranges(start, raw, "".join(rendered.split()), printed_compounds))
        result.append(tuple(ranges))
    return tuple(result)
