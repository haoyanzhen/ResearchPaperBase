"""Candidate PDF layout source for bound documents; never a publish permit.

The runtime wrapper executes this source in the existing PDF sandbox. It reports
layout proposals plus exact source mappings; boundary/semantic structure review
is required even when every character maps. No model or network is used.
"""

import hashlib
import io
import re

from rpb.adapters.pdf_table_inventory import caption_inventory, internal_note_links, ruling_tail_warnings
from rpb.modules.knowledge.domain.layout_mapping import map_grid
from rpb.modules.knowledge.domain.numeric_table_rows import propose_numeric_rows
from rpb.modules.knowledge.domain.table_header_proposals import propose_header_scopes
from rpb.modules.knowledge.domain.table_review import table_candidates

REVISION = "pdfplumber-proposals-v8"


def ruled_regions(page):
    """Propose aligned rule groups, split by captions; never infer approval."""
    captions = [
        line["top"]
        for line in page.extract_text_lines()
        if re.match(r"^(?:Table\s*\d+|表\s*\d+)[:：.]", line["text"], re.I)
    ]
    groups = {}
    for edge in page.edges:
        if edge["orientation"] == "h" and edge["width"] >= 100:
            key = (round(edge["x0"], 1), round(edge["x1"], 1))
            groups.setdefault(key, set()).add(edge["top"])
    result = []
    for (left, right), points in sorted(groups.items()):
        current = []
        for top in sorted(points):
            if current and any(current[-1] < y < top for y in captions):
                if len(current) >= 2:
                    result.append((left, current[0], right, current[-1]))
                current = []
            current.append(top)
        if len(current) >= 2:
            result.append((left, current[0], right, current[-1]))
    return result


def inspect_pdf_tables(
    raw: bytes,
    text: str,
    pages: list[dict],
    *,
    text_revision: str,
    expected_pdf_digest: str,
    expected_text_digest: str,
) -> dict:
    if (
        hashlib.sha256(raw).hexdigest() != expected_pdf_digest
        or hashlib.sha256(text.encode()).hexdigest() != expected_text_digest
        or not isinstance(text_revision, str)
        or not text_revision
        or not raw.startswith(b"%PDF-")
        or len(raw) > 52_428_800
        or len(text) > 200_000
    ):
        raise ValueError("invalid PDF/text source binding")
    previous_end = 0
    for index, page in enumerate(pages):
        a, b = page["start"], page["end"]
        if (
            type(page["page"]) is not int
            or page["page"] != index + 1
            or type(a) is not int
            or type(b) is not int
            or not previous_end <= a < b <= len(text)
            or text[previous_end:a].strip()
        ):
            raise ValueError("invalid canonical page binding")
        previous_end = b
    if not pages or len(pages) > 2000 or text[previous_end:].strip():
        raise ValueError("incomplete canonical page binding")
    import pdfplumber

    proposals = []
    inventory = []
    ruling_warnings = []
    note_links = internal_note_links(raw)
    total_layout_characters = 0
    captions = table_candidates(text)
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        if len(pdf.pages) != len(pages):
            raise ValueError("PDF/page count mismatch")
        for page, source in zip(pdf.pages, pages, strict=True):
            seen = set()
            regions = ruled_regions(page)
            if len(regions) > 200:
                raise ValueError("layout region limit exceeded")
            inventory.extend(caption_inventory(page, text, source, regions, note_links))
            ruling_warnings.extend(dict(page=source["page"], **item) for item in ruling_tail_warnings(page, regions))
            if len(inventory) > 2000:
                raise ValueError("explicit caption limit exceeded")
            trials = [("lines", page, "lines"), ("text", page, "text")]
            trials.extend(
                (
                    "ruled-region-text",
                    page.crop(
                        (
                            max(page.bbox[0], a - 1),
                            max(page.bbox[1], b - 1),
                            min(page.bbox[2], c + 1),
                            min(page.bbox[3], d + 1),
                        )
                    ),
                    "text",
                )
                for a, b, c, d in regions
            )
            trials.extend(
                ("ruled-region-rows", region, method)
                for strategy, region, method in list(trials)
                if strategy == "ruled-region-text"
            )
            for strategy, region, method in trials:
                settings = (
                    method
                    if isinstance(method, dict)
                    else {"vertical_strategy": method, "horizontal_strategy": method}
                )
                if strategy == "ruled-region-rows":
                    horizontal = sorted(
                        {
                            edge["top"]
                            for edge in region.edges
                            if edge["orientation"] == "h" and edge["width"] >= 0.9 * region.width
                        }
                    )
                    if len(horizontal) < 2:
                        continue
                    settings.update(
                        horizontal_strategy="explicit", explicit_horizontal_lines=horizontal
                    )
                found = region.find_tables(settings)
                if strategy == "ruled-region-rows" and found:
                    completed = complete_rule_settings(region, found, horizontal)
                    if completed is not None:
                        trials.append(("ruled-region-complete", region, completed))
                if len(found) > 200:
                    raise ValueError("layout candidate limit exceeded")
                for table in found:
                    grid = table.extract(x_tolerance=1)
                    grid_characters = sum(len(c or "") for row in grid for c in row)
                    total_layout_characters += grid_characters
                    if grid_characters > 200_000 or total_layout_characters > 2_000_000:
                        raise ValueError("layout text limit exceeded")
                    key = (tuple(table.bbox), repr(grid))
                    if key in seen:
                        continue
                    seen.add(key)
                    mapping = map_grid(text, grid, start=source["start"], end=source["end"])
                    if len(proposals) >= 2000:
                        raise ValueError("document layout candidate limit exceeded")
                    numeric = propose_numeric_rows(grid)
                    if numeric is not None:
                        numeric["mapping"] = map_grid(
                            text, numeric["rows"], start=source["start"], end=source["end"]
                        )
                    header_proposal = propose_header_scopes(grid, mapping)
                    if numeric is not None:
                        numeric["header_scope_proposal"] = propose_header_scopes(
                            numeric["rows"], numeric["mapping"], numeric["placements"]
                        )
                    proposals.append(
                        {
                            "id": f"p{source['page']}-{len(proposals) + 1}",
                            "page": source["page"],
                            "strategy": strategy,
                            "bbox": list(table.bbox),
                            "rows": grid,
                            "cell_bboxes": [list(row.cells) for row in table.rows],
                            "numeric_row_proposal": numeric,
                            "mapping": mapping,
                            "header_scope_proposal": header_proposal,
                            "status": "pending",
                            "reason": "boundaries_and_structure_unverified",
                        }
                    )
    return {
        "revision": REVISION,
        "parser_version": pdfplumber.__version__,
        "pdf_digest": expected_pdf_digest,
        "text_digest": expected_text_digest,
        "text_revision": text_revision,
        "pages_scanned": len(pages),
        "source_pages": [{key: p[key] for key in ("page", "start", "end")} for p in pages],
        "caption_candidates": captions,
        "explicit_table_inventory": inventory,
        "internal_note_links": note_links,
        "ruling_tail_warnings": ruling_warnings,
        "layout_candidates": proposals,
        "status": "pending" if captions or proposals else "no_candidate_not_verified",
        "publication_allowed": False,
    }


def complete_rule_settings(region, found, horizontal):
    """Extend inferred interior columns to outer rules, as an untrusted alternative.

    Text-based vertical edges may stop before a long final row. Retain all
    existing proposals; no completeness or header semantics follow from this.
    """
    if len(found) > 200:
        raise ValueError("layout candidate limit exceeded")
    rules = [
        e for e in region.edges if e["orientation"] == "h" and e["width"] >= 0.9 * region.width
    ]
    left = max(e["x0"] for e in rules)
    right = min(e["x1"] for e in rules)
    interior = set()
    for table in found:
        a, _, b, _ = table.bbox
        for row in table.rows:
            for cell in row.cells:
                if cell is not None:
                    interior.update(x for x in (cell[0], cell[2]) if a < x < b and left < x < right)
    vertical = [left, *sorted(interior), right]
    if left >= right or len(vertical) < 3:
        return None
    if (len(vertical) - 1) * (len(horizontal) - 1) > 100_000:
        raise ValueError("complete rule grid slot limit exceeded")
    return dict(
        vertical_strategy="explicit",
        explicit_vertical_lines=vertical,
        horizontal_strategy="explicit",
        explicit_horizontal_lines=horizontal,
    )
