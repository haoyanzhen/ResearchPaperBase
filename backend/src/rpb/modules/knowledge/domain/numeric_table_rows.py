"""Alternate logical-row proposals for numeric blocks; never verified structure.

Keep original layout coordinates/text outside this proposal. A single label is
referenced across inferred rows, never duplicated; canonical text is unchanged.
"""

import re

_NUMBER = re.compile(r"(?:\d+(?:\.\d+)?%?|-)\Z")


def propose_numeric_rows(rows: list[list[str | None]]) -> dict | None:
    result = []
    placements = []
    expanded = False
    slot_count = 0
    for source_row, row in enumerate(rows):
        parts = [(value or "").splitlines() for value in row]
        numeric = [
            len(lines)
            for lines in parts
            if len(lines) > 1 and all(_NUMBER.fullmatch(line.strip()) for line in lines)
        ]
        count = numeric[0] if numeric else 1
        if numeric and (
            len(numeric) < max(2, (len(row) + 1) // 2)
            or len(set(numeric)) != 1
            or any(len(lines) not in {0, 1, count} for lines in parts)
        ):
            # Not enough consistent numeric evidence: keep the original block.
            count = 1
        slot_count += count * len(row)
        if slot_count > 100_000:
            raise ValueError("numeric row proposal exceeds logical slot limit")
        base = len(result)
        if count == 1:
            result.append(list(row))
            for col, value in enumerate(row):
                if value and value.strip():
                    placements.append(
                        dict(
                            source_row=source_row,
                            source_column=col,
                            source_line=None,
                            row=base,
                            column=col,
                            row_span=1,
                            column_span=1,
                        )
                    )
            continue
        expanded = True
        result.extend([[None] * len(row) for _ in range(count)])
        for col, lines in enumerate(parts):
            if not lines:
                continue
            if len(lines) == 1:
                result[base][col] = lines[0]
                placements.append(
                    dict(
                        source_row=source_row,
                        source_column=col,
                        source_line=0,
                        row=base,
                        column=col,
                        row_span=count,
                        column_span=1,
                    )
                )
            else:
                for offset, line in enumerate(lines):
                    result[base + offset][col] = line
                    placements.append(
                        dict(
                            source_row=source_row,
                            source_column=col,
                            source_line=offset,
                            row=base + offset,
                            column=col,
                            row_span=1,
                            column_span=1,
                        )
                    )
    if not expanded:
        return None
    return dict(
        rows=result,
        placements=placements,
        status="pending",
        reason="numeric_line_alignment_is_not_structure_verification",
    )
