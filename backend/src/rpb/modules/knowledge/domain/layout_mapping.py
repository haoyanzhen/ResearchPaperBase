"""Exact character alignment of layout proposals to immutable canonical text.

Only whitespace is omitted from comparison; returned evidence always uses the
original source. This is a mapping proof, NOT a table-boundary approval.
"""


def map_grid(text: str, rows: list[list[str | None]], *, start: int, end: int) -> dict:
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
        raise ValueError("invalid canonical page range")
    cells = []
    needle = ""
    for row_index, row in enumerate(rows):
        for column_index, value in enumerate(row):
            if value is not None and not isinstance(value, str):
                raise ValueError("invalid layout cell")
            compact = "".join(c for c in (value or "") if not c.isspace())
            if compact:
                cells.append((row_index, column_index, len(needle), len(needle) + len(compact)))
                needle += compact
    if not needle:
        return {"status": "unmapped", "reason": "empty_grid", "cells": []}
    positions = [i for i in range(start, end) if not text[i].isspace()]
    haystack = "".join(text[i] for i in positions)
    first = haystack.find(needle)
    if first < 0:
        return {"status": "unmapped", "reason": "character_or_reading_order_mismatch", "cells": []}
    if haystack.find(needle, first + 1) >= 0:
        return {"status": "unmapped", "reason": "ambiguous_canonical_range", "cells": []}
    mapped = [
        {
            "row": row,
            "column": column,
            "start": positions[first + a],
            "end": positions[first + b - 1] + 1,
        }
        for row, column, a, b in cells
    ]
    return {
        "status": "mapped",
        "reason": None,
        "start": positions[first],
        "end": positions[first + len(needle) - 1] + 1,
        "cells": mapped,
    }
