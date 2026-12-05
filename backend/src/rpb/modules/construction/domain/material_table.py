"""Recognize whole-file delimited tables without materializing their fields."""

import re

NONSPACE = re.compile(r"\S")


def _rectangular(text: str, delimiter: str) -> bool:
    # Inspect syntax only. A field may span lines or exceed csv.reader's field limit.
    syntax = re.compile(f'["{delimiter}\\r\\n]')
    records = 0
    width = 0
    columns = 1
    pos = field_start = 0
    has_content = False
    quoted = False
    while match := syntax.search(text, pos):
        index = match.start()
        has_content = has_content or NONSPACE.search(text, pos, index) is not None
        char = text[index]
        pos = index + 1
        if quoted:
            if char != '"':
                has_content |= char == ","
                continue
            if text.startswith('"', pos):
                has_content = True
                pos += 1
                continue
            quoted = False
            if pos < len(text) and text[pos] not in (delimiter, "\r", "\n"):
                return False
        elif char == '"':
            if index != field_start:
                return False
            quoted = True
        elif char == delimiter:
            columns += 1
            field_start = pos
        else:
            if has_content:
                if columns < 2 or (records and columns != width):
                    return False
                records += 1
                width = columns
            if char == "\r" and text.startswith("\n", pos):
                pos += 1
            has_content = False
            field_start = pos
            columns = 1
    if quoted:
        return False
    if has_content or NONSPACE.search(text, pos):
        if columns < 2 or (records and columns != width):
            return False
        records += 1
    return records >= 2


def is_delimited_table(text: str) -> bool:
    return any(delimiter in text and _rectangular(text, delimiter) for delimiter in (",", "\t"))
