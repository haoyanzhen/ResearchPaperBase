"""Conservative, source-bound header scopes for two explicit layout grammars.

Matching a grammar is not proof of whole-table completeness or a publish permit.
Unsupported layouts stay unresolved; no model judgement supplies these ranges.
"""

import re
from typing import Any

_HEADER_NUMBER = re.compile(r"(?:\d+(?:\.\d+)?%?|-)\Z")
_HEADER_INDEX_SET = re.compile(r"\d+(?:\s*,\s*\d+)+\Z")


def propose_header_scopes(
    rows: list[list[str | None]],
    mapping: dict[str, Any],
    placements: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    pending = dict(status="unresolved", publication_allowed=False, scopes=[])
    if mapping.get("status") != "mapped" or not rows:
        return pending
    columns = len(rows[0])
    if columns < 2 or any(len(row) != columns for row in rows):
        return pending
    nonempty = [i for i, row in enumerate(rows) if any((v or "").strip() for v in row)]
    if not nonempty:
        return pending
    source = {(c["row"], c["column"]): c for c in mapping["cells"]}
    scopes = []

    def add(r: int, c: int, a: int, b: int, x: int, y: int) -> None:
        cell = source.get((r, c))
        if cell is None:
            raise ValueError("header has no exact source mapping")
        scopes.append(
            dict(
                source_row=r,
                source_column=c,
                start=cell["start"],
                end=cell["end"],
                row_start=a,
                row_end=b,
                column_start=x,
                column_end=y,
            )
        )

    first = nonempty[0]
    top = rows[first]
    grammar = None
    if (top[0] or "").strip() == "Model" and all((v or "").strip() for v in top):
        data = nonempty[1:]
        if not data or any(
            not (rows[r][0] or "").strip()
            or any(not _HEADER_NUMBER.fullmatch((v or "").strip()) for v in rows[r][1:])
            for r in data
        ):
            return pending
        for c in range(columns):
            add(first, c, 0, len(data), c, c + 1)
        for i, r in enumerate(data):
            add(r, 0, i, i + 1, 1, columns)
        grammar = "model-numeric-grid-v1"
    elif columns >= 3 and top[:2] == ["Dataset (Closed-book Score)", "Prompt"] and placements:
        headers = [
            r
            for r in nonempty
            if all(
                not (v or "").strip() or _HEADER_INDEX_SET.fullmatch((v or "").strip())
                for v in rows[r][2:]
            )
            and any((v or "").strip() for v in rows[r][2:])
        ]
        if not headers or headers[0] != first:
            return pending
        data = [r for r in nonempty if r not in headers]
        if not data or any(
            not (rows[r][1] or "").strip()
            or any(not _HEADER_NUMBER.fullmatch((v or "").strip()) for v in rows[r][2:])
            for r in data
        ):
            return pending
        if any((rows[r][1] or "").strip() for r in headers[1:]):
            return pending
        positions = {r: i for i, r in enumerate(data)}
        label_spans = {(c["row"], c["column"]): c["row_span"] for c in placements}
        groups = []
        for i, r in enumerate(headers):
            stop = headers[i + 1] if i + 1 < len(headers) else len(rows)
            group = [d for d in data if r < d < stop]
            # The single row label must be source-backed and span exactly the group.
            if (
                not group
                or group != list(range(r + 1, stop))
                or not (rows[group[0]][0] or "").strip()
                or any((rows[d][0] or "").strip() for d in group[1:])
                or label_spans.get((group[0], 0)) != len(group)
            ):
                return pending
            a, b = positions[group[0]], positions[group[-1]] + 1
            groups.append((r, a, b))
            add(group[0], 0, a, b, 1, columns)
            for c in range(2, columns):
                if (rows[r][c] or "").strip():
                    add(r, c, a, b, c, c + 1)
        add(first, 0, 0, len(data), 0, 1)
        add(first, 1, 0, len(data), 1, 2)
        datasets = [(r, a) for r, a, _ in groups[1:] if (rows[r][0] or "").strip()]
        for i, (r, a) in enumerate(datasets):
            b = datasets[i + 1][1] if i + 1 < len(datasets) else len(data)
            add(r, 0, a, b, 0, columns)
        grammar = "closed-book-prompt-grid-v1"
    if grammar is None:
        return pending
    return dict(
        status="matched_layout_grammar",
        grammar=grammar,
        publication_allowed=False,
        data_source_rows=data,
        scopes=scopes,
        reason="boundary_caption_notes_and_layout_fidelity_still_require_verification",
    )
