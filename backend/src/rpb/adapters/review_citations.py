"""Map visible Review citations to their original registered evidence."""

import re
from bisect import bisect_right

from markdown_it import MarkdownIt

PAPER_PASSAGE = "paper_passage"


def paper_passage_labels(references):
    papers = {}
    labels = []
    for ref in references:
        key = (ref.get("asset_kind"), ref["asset_id"])
        if key not in papers:
            papers[key] = (len(papers) + 1, {})
        paper, contents = papers[key]
        passage = contents.setdefault(ref["id"], len(contents) + 1)
        labels.append(f"{paper} p{passage}")
    return labels


def chapter_reference_map(chapter):
    refs = chapter["evidence"]
    if chapter.get("citation_format") == PAPER_PASSAGE:
        return dict(zip(paper_passage_labels(refs), refs, strict=True))
    return {str(index): ref for index, ref in enumerate(refs, 1)}


FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})(.*)")
CITATION = re.compile(r"\[([0-9]+(?: p[0-9]+)?)\]")


LINK_DELIMITER = re.compile(r"\\.|[()\n]")


def _citation_token(state, silent):
    if silent or state.linkLevel:
        return False
    if state.src[state.pos] != "[":
        return False
    # Retain a bracketed Markdown link that is still being edited, e.g. an unescaped
    # space in its destination. Never format part of its label or URL as evidence.
    if (
        state.env["draft_links"]
        and (close := state.md.helpers.parseLinkLabel(state, state.pos)) >= 0
    ):
        if state.src.startswith("(", close + 1):
            depth = 1
            for piece in LINK_DELIMITER.finditer(state.src, close + 2, state.posMax):
                if piece[0] == "\n":
                    break
                if piece[0] == "(":
                    depth += 1
                elif piece[0] == ")":
                    depth -= 1
                    if depth == 0:
                        end = piece.end()
                        state.push("text", "", 0).content = state.src[state.pos : end]
                        state.pos = end
                        return True
    match = CITATION.match(state.src, state.pos, state.posMax)
    if not match:
        return False
    token = state.push("review_citation", "", 0)
    token.content = match[1]
    token.meta["offset"] = state.pos
    state.pos = match.end()
    return True


_MARKDOWN = MarkdownIt("commonmark")
# Let CommonMark recognize complete links and reference definitions before trying a citation.
_MARKDOWN.inline.ruler.after("link", "review_citation", _citation_token)


def _source_markers(markdown, lines):
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))
    markers = []
    for block in _MARKDOWN.parse(markdown, {"draft_links": "](" in markdown}):
        if block.type != "inline" or not block.map:
            continue
        citations = [token for token in block.children or [] if token.type == "review_citation"]
        if not citations:
            continue
        # Inline token offsets exclude blockquote/list prefixes and heading delimiters.
        fragments = block.content.split("\n")
        inline_starts = [0]
        source_starts = []
        for line_no, fragment in enumerate(fragments, block.map[0]):
            inline_starts.append(inline_starts[-1] + len(fragment) + 1)
            prefix = lines[line_no].find(fragment) if line_no < len(lines) else -1
            source_starts.append(starts[line_no] + prefix if prefix >= 0 else None)
        for token in citations:
            offset = token.meta["offset"]
            line_no = bisect_right(inline_starts, offset) - 1
            source_start = source_starts[line_no]
            if source_start is not None:
                start = source_start + offset - inline_starts[line_no]
                end = start + len(token.content) + 2
                markers.append((start, end, token.content))
    return markers


def citation_layout(markdown):
    # Preserve the existing close-at-chapter-boundary treatment of unterminated code fences.
    lines = re.findall(r"[^\r\n]*(?:\r\n|[\r\n])|[^\r\n]+$", markdown)
    quote = re.compile(r"^(?: {0,3}>[ \t]?)+")
    fence, fence_prefix, depth = "", "", 0
    for original in lines:
        prefix = quote.match(original)
        start = prefix.end() if prefix else 0
        level = prefix[0].count(">") if prefix else 0
        if fence and level < depth:
            fence = ""
        boundary = FENCE.match(original[start:])
        if boundary and (
            not fence
            or (
                boundary[1][0] == fence[0]
                and len(boundary[1]) >= len(fence)
                and not boundary[2].strip()
            )
        ):
            fence = "" if fence else boundary[1]
            if fence:
                fence_prefix, depth = original[:start], level
    return _source_markers(markdown, lines), fence_prefix + fence if fence else ""
