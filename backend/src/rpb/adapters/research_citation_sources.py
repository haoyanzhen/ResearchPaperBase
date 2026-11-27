"""Turn-local spelling hints derived from authorized, immutable text revisions."""

from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass, field
from functools import cached_property
from itertools import groupby

from rpb.adapters.research_dehyphen import document_breaks
from rpb.adapters.research_pdf_layout import extract_layout_page, page_confirms


@dataclass(frozen=True)
class CitationDocument:
    text: str = field(repr=False)
    page_ranges: tuple[tuple[int, int], ...]

    page_numbers: tuple[int, ...] = ()
    read_pdf: Callable[[], bytes] | None = field(default=None, repr=False, compare=False)
    layouts: dict[int, str] = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_locators(cls, text, locators, read_pdf=None):
        # Cleaned revisions may have multiple contiguous segments per PDF page.
        ranges = []
        numbers = []
        for number, segments in groupby(locators, key=lambda loc: loc["page"]):
            numbers.append(number)
            page = list(segments)
            ranges.append((page[0]["start_offset"], page[-1]["end_offset"]))
        return cls(text, tuple(ranges), tuple(numbers), read_pdf)

    @cached_property
    def joins(self):
        pages = tuple(self.text[start:end] for start, end in self.page_ranges)
        decisions = document_breaks(pages)
        return tuple(
            (start + left, start + right)
            for (start, _), ranges in zip(self.page_ranges, decisions, strict=True)
            for left, right in ranges
        )


class _BoundCitationItem(dict):
    """Only the original packed dictionary is visible to JSON serialization."""

    def __init__(self, item, document, start, permit_pdf):
        super().__init__(item)
        self._document = document
        self._start = start
        self._permit_pdf = permit_pdf

    def confirms_layout(self, start, end, quote):
        doc = self._document
        if doc.read_pdf is None:
            return False
        for number, (left, right) in zip(doc.page_numbers, doc.page_ranges, strict=True):
            if left <= self._start + start < self._start + end <= right:
                if number not in doc.layouts:

                    def authorized_pdf():
                        with self._permit_pdf():
                            return doc.read_pdf()

                    doc.layouts[number] = extract_layout_page(authorized_pdf, number)
                return page_confirms(doc.layouts[number], quote)
        return False

    def citation_join_ranges(self, start, end):
        left_bound, right_bound = self._start + start, self._start + end
        if not any(a <= left_bound < right_bound <= b for a, b in self._document.page_ranges):
            return ()
        return tuple(
            (left - self._start, right - self._start)
            for left, right in self._document.joins
            if left_bound < left < right < right_bound
        )


def bind_citation_documents(items, documents, permit_pdf=nullcontext):
    bound = []
    for item in items:
        ref = item["evidence"]
        document = documents.get(ref["target"]["text_revision_id"])
        if (
            document is None
            or item.get("source_kind") != "full_text"
            or item.get("citation_structure") == "table"
        ):
            bound.append(item)
            continue
        start, end = ref["locator"]["start_offset"], ref["locator"]["end_offset"]
        if (
            not 0 <= start < end <= len(document.text)
            or document.text[start:end] != item["excerpt"]
        ):
            raise ValueError("packed citation differs from its pinned text revision")
        bound.append(_BoundCitationItem(item, document, start, permit_pdf))
    return tuple(bound)
