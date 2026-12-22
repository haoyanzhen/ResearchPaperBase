"""Deterministic final assembly and confirmed-source selection."""

import json
import re

from markdown_it import MarkdownIt

from rpb.adapters.knowledge_baseline_papers import content_digest
from rpb.adapters.review_citations import (
    PAPER_PASSAGE,
    chapter_reference_map,
    citation_layout,
    paper_passage_labels,
)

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


def assemble_body(chapters):
    """Only chapter headings and numeric citation markers are formatted."""
    numbered, sources, issues = {}, [], []
    for chapter in chapters:
        markdown = chapter["content"]["content"]
        local = chapter_reference_map(chapter)
        citations, closing_fence = citation_layout(markdown)
        for _, _, label in citations:
            if (ref := local.get(label)) is not None:
                numbered.setdefault(ref["id"], ref)
        sources.append((chapter["title"], markdown, local, citations, closing_fence))

    blocks = []
    references = list(numbered.values())
    labels = dict(zip(numbered, paper_passage_labels(references), strict=True))
    assigned = set(labels.values()) | {label.split()[0] for label in labels.values()}
    for title, markdown, local, citations, closing_fence in sources:
        pieces, cursor = [], 0
        for start, end, label in citations:
            pieces.append(markdown[cursor:start])
            if (ref := local.get(label)) is not None:
                pieces.append(f"[{labels[ref['id']]}]")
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
    return "\n\n".join(blocks), references, issues


def plain_component(text):
    return (
        not citation_layout(text)[0]
        and not MARKER.search(text)
        and not any(character in text for character in "\n\r\0")
        and not re.match(r"\s*(?:[#><~\x60]|[-+*](?:\s|$)|[-*_]{3,}|[0-9]+[.)]\s)", text)
    )


def bibliography(references, publications, selected=None, *, paper_passages=False):
    if paper_passages:
        rows = {}
        for ref, label in zip(references, paper_passage_labels(references), strict=True):
            number = label.split()[0]
            if number in rows or (selected is not None and number not in selected):
                continue
            title, doi = publications[
                (ref["knowledge_version_id"], ref["asset_kind"], ref["asset_id"])
            ]
            rows[number] = f"- [{number}] {' '.join(title.split())}" + (
                f"（DOI {doi}）" if doi else ""
            )
        return "\n".join(rows.values()) or "本稿无项目证据引用。"

    # Group numbered excerpts only when their original bibliographic records agree.
    groups = {}
    for index, ref in enumerate(references, start=1):
        if selected is not None and str(index) not in selected:
            continue
        key = (ref["knowledge_version_id"], ref["asset_kind"], ref["asset_id"])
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


def manuscript_citation_numbers(markdown, *, valid_labels=None):
    spans = reference_sections(markdown)
    if len(spans) != 1:
        raise ValueError("Missing or ambiguous bibliography")
    start, end = spans[0]
    tokens, _ = citation_layout(markdown[:start] + markdown[end:])
    if valid_labels is not None:
        return {label.split()[0] for _, _, label in tokens if label in valid_labels}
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


def final_citation_advice(markdown, references, original_bibliography, *, paper_passages=False):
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
    body_labels = {label for _, _, label in tokens}
    if paper_passages:
        allowed = set(paper_passage_labels(references))
        registered = {label.split()[0] for label in allowed}
        for label in sorted(body_labels - allowed):
            issues.append(
                {
                    "description": f"引用标记 [{label}] 缺少已登记的证据。",
                    "suggestion": "核对该标记与原版段落。",
                }
            )
        body_labels = {label.split()[0] for label in body_labels & allowed}
    for label in sorted(body_labels | entries.keys()):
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


def completed_markdown(final, original_bibliography):
    """Collapse only registered draft markers; keep unverifiable legacy bibliography text."""
    text = final["content"]["content"]
    refs = final["references"]
    pairs = paper_passage_labels(refs)
    current = final.get("citation_format") == PAPER_PASSAGE
    lookup = {
        (label if current else str(index)): label.split()[0] for index, label in enumerate(pairs, 1)
    }
    spans = reference_sections(text)
    changes = []
    issues = []
    previous_end = None
    group = {}
    origin_ids = {}
    by_label = dict(zip(lookup, refs, strict=True))
    for start, end, label in citation_layout(text)[0]:
        if any(left <= start < right for left, right in spans) or label not in lookup:
            continue
        paper = lookup[label]
        if previous_end is None or text[previous_end:start].strip(" \t"):
            group.clear()
        if paper in group:
            changes.append((previous_end, end, ""))
        else:
            changes.append((start, end, f"[{paper}]"))
            group[paper] = start
        ids = origin_ids.setdefault(group[paper], [])
        identity = by_label[label]["id"]
        if identity not in ids:
            ids.append(identity)
        previous_end = end
    if not current and refs:
        baseline = bibliography_entries(original_bibliography)
        for left, right in spans:
            section = text[left:right]
            catalog = bibliography_entries(section)
            tokens = {(start, end) for start, end, _ in citation_layout(section)[0]}
            seen_papers = set()
            original_rows = set(original_bibliography.splitlines())
            for row in re.finditer(
                r"(?m)^[ \t]*(?:[-+*]|[0-9]+[.)])?[ \t]*((?:\[[0-9]+\][ \t]*)+)", section
            ):
                labels = list(MARKER.finditer(row[1]))
                first = row.start(1)
                if any((first + hit.start(), first + hit.end()) not in tokens for hit in labels):
                    continue
                marker_text = row[1].strip()
                numbers = [hit[1] for hit in labels]
                if len(spans) != 1 or any(
                    n not in lookup or len(catalog.get(n, [])) != 1 or catalog[n] != baseline.get(n)
                    for n in numbers
                ):
                    issues.append(
                        {
                            "description": f"原稿书目标签 {marker_text} 无法与登记书目唯一配对。",
                            "suggestion": "按原稿修订及已登记来源核对该条目。",
                        }
                    )
                    continue
                papers = list(dict.fromkeys(lookup[n] for n in numbers))
                line_end = section.find("\n", row.end())
                row_end = len(section) if line_end == -1 else line_end + 1
                row_text = section[row.start() : row_end].rstrip("\r\n")
                if len(papers) == 1 and papers[0] in seen_papers:
                    # Multi-version legacy catalogs may have a separate generated row for
                    # the old title. Drop only an intact, single-line generated list item.
                    next_line = section[row_end:].split("\n", 1)[0].strip("\r")
                    if (
                        row_text in original_rows
                        and row_text.startswith("- ")
                        and (not next_line or next_line.startswith("- "))
                    ):
                        changes.append((left + row.start(), left + row_end, ""))
                        continue
                    issues.append(
                        {
                            "description": f"原稿书目标签 {marker_text} 与同一来源的条目重复。",
                            "suggestion": "保留原书目文字并按原修订核对。",
                        }
                    )
                    continue
                seen_papers.update(papers)
                replacement = "".join(f"[{n}]" for n in papers)
                changes.append((left + first, left + first + labels[-1].end(), replacement))
    pieces, occurrences, cursor, utf16 = [], [], 0, 0
    for start, end, replacement in sorted(changes):
        preceding = text[cursor:start]
        utf16 += len(preceding.encode("utf-16-le")) // 2
        if start in origin_ids and replacement:
            occurrences.append(
                {"start": utf16, "end": utf16 + len(replacement), "evidence_ids": origin_ids[start]}
            )
        pieces.extend((preceding, replacement))
        utf16 += len(replacement)
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces), issues, occurrences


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
