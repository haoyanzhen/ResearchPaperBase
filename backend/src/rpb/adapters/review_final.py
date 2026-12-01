"""Deterministic final assembly and confirmed-source selection."""

import re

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


def bibliography(references, publications):
    # Group numbered excerpts only when their original bibliographic records agree.
    groups = {}
    for index, ref in enumerate(references, start=1):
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


def components(markdown):
    """Project the leading metadata sections from the canonical manuscript layout."""
    sections = {}
    headings = iter(("摘要", "关键词"))
    active = None
    fence = None
    for line in markdown.splitlines():
        boundary = FENCE.match(line)
        if boundary and not fence:
            fence = boundary[1]
        elif boundary and boundary[1].startswith(fence) and not boundary[2].strip():
            fence = None
        elif not fence and line.startswith("## "):
            active = line[3:].strip()
            if active != next(headings, None):
                break
            sections[active] = []
            continue
        if active:
            sections[active].append(line)
    abstract = "\n".join(sections.get("摘要", ())).strip()
    keywords = re.split(r"[、，,；;]\s*", "\n".join(sections.get("关键词", ())).strip())
    return abstract, [word.strip() for word in keywords if word.strip()]


def final_view(final):
    view = {key: value for key, value in final.items() if key != "input_dependencies"}
    if "abstract" not in view or "keywords" not in view:
        view["abstract"], view["keywords"] = components(view["content"]["content"])
    return view
