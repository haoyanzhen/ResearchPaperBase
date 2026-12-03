"""Deterministic final assembly and confirmed-source selection."""

import json
import re

from markdown_it import MarkdownIt

from rpb.adapters.knowledge_baseline_papers import content_digest

MARKER = re.compile(r"\[([0-9]+)\]")


def confirmed_sources(state):
    outline = state["outline"]
    blockers = []
    if (outline and outline.get("brief_reconfirmation_required")) or any(
        chapter.get("brief_reconfirmation_required") for chapter in state["chapters"].values()
    ):
        blockers.append("BRIEF_RECONFIRMATION_REQUIRED")
    if any(
        chapter.get("outline_reconfirmation_required") for chapter in state["chapters"].values()
    ):
        blockers.append("OUTLINE_RECONFIRMATION_REQUIRED")
    if not outline or outline["confirmed_revision"] != outline["revision"]:
        return [], [], [], [*blockers, "OUTLINE_NOT_CONFIRMED"]
    required, optional, selected = [], [], []
    for entry in sorted(outline["chapters"], key=lambda item: item["order"]):
        chapter = state["chapters"].get(entry["id"])
        revision = (
            chapter["revision"]
            if chapter
            and chapter["content"]
            and chapter["confirmed_revision"] == chapter["revision"]
            else None
        )
        options = required if entry["required"] else optional
        options.append({"chapter_id": entry["id"], "confirmed_revision": revision})
        if revision:
            selected.append(chapter)
        elif entry["required"]:
            blockers.append("REQUIRED_CHAPTER_NOT_CONFIRMED")
    return required, optional, selected, sorted(set(blockers))


def source_revisions(outline, chapters):
    return {
        "outline_revision": outline["confirmed_revision"] if outline else None,
        "chapters": [{"chapter_id": c["id"], "revision": c["revision"]} for c in chapters],
    }


def current_final(state):
    return state.get("finals", {}).get(state.get("current_final_id"))


def preview_revision(state, sources):
    current = current_final(state)
    basis = {"sources": sources, "final": [current["id"], current["revision"]] if current else None}
    if state.get("brief_history"):
        basis["brief_revision"] = state["brief_source_id"]
    return content_digest(basis)


FENCE = re.compile(r"^ {0,3}(\x60{3,}|~{3,})(.*)")
INLINE = re.compile(r"\x60+|\\.|\[([0-9]+)\](?!\()")


def citation_layout(markdown):
    # Ignore code delimiters only when they form a closed inline span.
    quote = re.compile(r"^(?: {0,3}>[ \t]?)+")
    paragraph, tokens, offset = [], [], 0
    fence, fence_prefix, depth = "", "", 0

    def flush():
        closing = {}
        for index in range(len(paragraph) - 1, -1, -1):
            start, end, label, span = paragraph[index]
            if span:
                paragraph[index] = (start, end, label, closing.get(span))
                closing[span] = index
        index = 0
        while index < len(paragraph):
            start, end, label, close = paragraph[index]
            if label:
                tokens.append((start, end, label))
            index = close + 1 if close is not None and not label else index + 1
        paragraph.clear()

    for original in markdown.splitlines(keepends=True):
        prefix = quote.match(original)
        start = prefix.end() if prefix else 0
        line = original[start:]
        level = prefix[0].count(">") if prefix else 0
        if fence and level < depth:
            fence = ""
        boundary = FENCE.match(line)
        if boundary and (
            not fence
            or (
                boundary[1][0] == fence[0]
                and len(boundary[1]) >= len(fence)
                and not boundary[2].strip()
            )
        ):
            flush()
            fence = "" if fence else boundary[1]
            if fence:
                fence_prefix, depth = original[:start], level
        elif not fence:
            if not line.strip() or line.startswith(("    ", "\t")):
                flush()
            else:
                for match in INLINE.finditer(line):
                    if match[1] or match[0][0] == "\x60":
                        span = len(match[0]) if not match[1] else None
                        paragraph.append(
                            (
                                offset + start + match.start(),
                                offset + start + match.end(),
                                match[1],
                                span,
                            )
                        )
        offset += len(original)
    flush()
    return tokens, fence_prefix + fence if fence else ""


def assemble_body(chapters):
    """Only chapter headings and numeric citation markers are formatted."""
    numbered, sources, issues = {}, [], []
    for chapter in chapters:
        markdown = chapter["content"]["content"]
        local = {str(n): ref for n, ref in enumerate(chapter["evidence"], 1)}
        citations, closing_fence = citation_layout(markdown)
        for _, _, label in citations:
            if (ref := local.get(label)) is not None:
                numbered.setdefault(ref["id"], (len(numbered) + 1, ref))
        sources.append((chapter["title"], markdown, local, citations, closing_fence))

    blocks = []
    assigned = {str(number) for number, _ in numbered.values()}
    for title, markdown, local, citations, closing_fence in sources:
        pieces, cursor = [], 0
        for start, end, label in citations:
            pieces.append(markdown[cursor:start])
            if (ref := local.get(label)) is not None:
                pieces.append(f"[{numbered[ref['id']][0]}]")
            else:
                marker = markdown[start:end]
                pieces.append(f"\\{marker}" if label in assigned else marker)
                issues.append(
                    {
                        "description": f"「{title}」的引用 {marker} 缺少已登记证据。",
                        "suggestion": "按原章核对引用后再补入正文。",
                    }
                )
            cursor = end
        pieces.append(markdown[cursor:])
        if closing_fence:
            # A standalone chapter has an implicit EOF fence close.
            pieces.append(("" if markdown.endswith("\n") else "\n") + closing_fence)
        blocks.append(f"## {title}\n\n" + "".join(pieces))
    return "\n\n".join(blocks), [ref for _, ref in numbered.values()], issues


def plain_component(text):
    return (
        not MARKER.search(text)
        and not any(character in text for character in "\n\r\0")
        and not re.match(r"\s*(?:[#><~\x60]|[-+*](?:\s|$)|[-*_]{3,}|[0-9]+[.)]\s)", text)
    )


def bibliography(references, publications, selected=None):
    # Group numbered excerpts only when their original bibliographic records agree.
    groups = {}
    for index, ref in enumerate(references, start=1):
        if selected is not None and str(index) not in selected:
            continue
        key = (ref["knowledge_version_id"], ref["asset_id"])
        title, doi = publications[key]
        title = " ".join(title.split())
        groups.setdefault((ref["asset_id"], title, doi), []).append(index)
    rows = []
    for (_, title, doi), numbers in groups.items():
        labels = "".join(f"[{n}]" for n in numbers)
        rows.append(f"- {labels} {title}" + (f"（DOI {doi}）" if doi else ""))
    return "\n".join(rows) or "本稿无项目证据引用。"


def final_markdown(title, body, meta, references):
    return (
        f"# {title}\n\n## 摘要\n\n{meta['abstract']}\n\n"
        f"## 关键词\n\n{'、'.join(meta['keywords'])}\n\n"
        f"{body}\n\n## 参考文献\n\n{references}\n"
    )


def manuscript_sections(markdown):
    """Map CommonMark headings to offsets in the unmodified manuscript."""
    offsets = [0]
    for match in re.finditer(r"\r\n|\n|\r", markdown):
        offsets.append(match.end())
    offsets.append(len(markdown))
    headings = []
    tokens = MarkdownIt("commonmark").parse(markdown)
    for index, token in enumerate(tokens):
        if token.type == "heading_open" and token.level == 0 and token.tag in {"h1", "h2"}:
            first, last = token.map
            headings.append(
                (int(token.tag[1]), tokens[index + 1].content, offsets[first], offsets[last])
            )
    return [
        (
            level,
            title,
            start,
            headings[index + 1][2] if index + 1 < len(headings) else len(markdown),
        )
        for index, (level, title, _, start) in enumerate(headings)
    ]


def replace_final_components(markdown, replacements):
    """Replace only unambiguous component sections, preserving surrounding bytes."""
    titles = {"abstract": "摘要", "references": "参考文献"}
    if not replacements or replacements.keys() - titles.keys():
        raise ValueError("Invalid final components")
    sections = manuscript_sections(markdown)
    edits = []
    for component, replacement in replacements.items():
        matches = [
            (start, end)
            for level, title, start, end in sections
            if level == 2 and title == titles[component]
        ]
        first_subheading = next((title for level, title, _, _ in sections if level == 2), None)
        if component == "abstract" and first_subheading != titles[component]:
            raise ValueError("Abstract is outside manuscript metadata")
        if len(matches) != 1 or not replacement.strip():
            raise ValueError("Missing or ambiguous final component")
        start, end = matches[0]
        original = markdown[start:end]
        leading = re.match(r"(?:[ \t]*\r?\n)*", original)[0]
        trailing = re.search(r"(?:\r?\n[ \t]*)*\Z", original[len(leading) :])[0]
        # A heading at EOF without a line ending needs a separator before its text.
        separator = "\n" if start and markdown[start - 1] not in "\r\n" else ""
        edits.append(
            (
                start,
                end,
                separator
                + leading
                + replacement
                + (trailing or ("\n\n" if end < len(markdown) else "")),
            )
        )
    for start, end, value in sorted(edits, reverse=True):
        markdown = markdown[:start] + value + markdown[end:]
    return markdown


def components(markdown):
    """Project the leading metadata sections from the canonical manuscript layout."""
    sections = {}
    headings = iter(("摘要", "关键词"))
    for level, title, start, end in manuscript_sections(markdown):
        if level == 1 and not sections:
            continue
        if level != 2 or title != next(headings, None):
            break
        sections[title] = markdown[start:end].strip()
    abstract = sections.get("摘要", "")
    keywords = re.split(r"[、，,；;]\s*", sections.get("关键词", ""))
    return abstract, [word.strip() for word in keywords if word.strip()]


def reference_sections(markdown):
    return [
        (start, end)
        for level, title, start, end in manuscript_sections(markdown)
        if level == 2 and title == "参考文献"
    ]


def manuscript_citation_numbers(markdown):
    spans = reference_sections(markdown)
    if len(spans) != 1:
        raise ValueError("Missing or ambiguous bibliography")
    start, end = spans[0]
    tokens, _ = citation_layout(markdown[:start] + markdown[end:])
    return {number for _, _, number in tokens}


def bibliography_entries(section):
    entries = {}
    parents = []
    for token in MarkdownIt("commonmark").parse(section):
        if token.nesting == 1:
            parents.append(token.type)
        elif token.nesting == -1:
            parents.pop()
        if token.type != "inline" or parents not in (
            ["paragraph_open"],
            ["bullet_list_open", "list_item_open", "paragraph_open"],
            ["ordered_list_open", "list_item_open", "paragraph_open"],
        ):
            continue
        # Inline code/HTML can span lines. They cannot supply a bibliographic label.
        lines = [""]
        for child in token.children or ():
            if child.type in {"softbreak", "hardbreak"}:
                lines.append("")
            elif child.type == "text":
                lines[-1] += child.content
            elif child.type in {"code_inline", "html_inline", "image", "link_open"}:
                # Keep markup identity, without letting inline syntax introduce a label.
                lines[-1] += "\ufffc" + json.dumps(
                    [child.type, child.content, child.attrs], sort_keys=True
                )
        for line in lines:
            row = re.fullmatch(r"\s*((?:\[\d+\][ \t]*)+)(.+)", line)
            if row:
                description = " ".join(row[2].split())
                for number in MARKER.findall(row[1]):
                    entries.setdefault(number, []).append(description)
    return entries


def final_citation_advice(markdown, references, original_bibliography):
    spans = reference_sections(markdown)
    body = markdown
    entries = {}
    if len(spans) == 1:
        start, end = spans[0]
        entries = bibliography_entries(markdown[start:end])
        body = markdown[:start] + markdown[end:]
    expected = bibliography_entries(original_bibliography)
    registered = {str(i) for i in range(1, len(references) + 1)}
    tokens, _ = citation_layout(body)
    issues = []
    for label in sorted({label for _, _, label in tokens} | entries.keys()):
        if label not in registered:
            problem = "缺少已登记的证据"
        elif label not in entries:
            problem = "缺少可配对的参考文献条目"
        elif len(entries[label]) != 1 or entries[label] != expected.get(label):
            problem = "书目条目与原版证据的登记信息无法唯一配对"
        else:
            continue
        issues.append(
            {
                "description": f"引用标记 [{label}] {problem}。",
                "suggestion": "核对该标记、书目与原版证据。",
            }
        )
    return issues


def saved_bibliography(state, final):
    if "original_bibliography" in final:
        return final["original_bibliography"]
    # Pre-existing manuscripts keep their first generated revision in the archive.
    for original in (*state.get("final_archive", ()), final):
        if (
            original["id"] == final["id"]
            and original["content"].get("source_action") == "Review.Finalize"
        ):
            text = original["content"]["content"]
            spans = reference_sections(text)
            if len(spans) == 1:
                start, end = spans[0]
                return text[start:end]
    return ""


def final_view(final):
    view = {
        key: value
        for key, value in final.items()
        if key not in {"input_dependencies", "original_bibliography"}
    }
    if "abstract" not in view or "keywords" not in view:
        view["abstract"], view["keywords"] = components(view["content"]["content"])
    return view
