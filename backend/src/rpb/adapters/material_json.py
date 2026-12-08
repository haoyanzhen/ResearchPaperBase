"""Check JSON structure while keeping its original text and numeric spelling."""

import json
import re
from typing import Never

MAX_JSON_DEPTH = 256
_STRUCTURAL_OR_ESCAPE = re.compile(r'["\\{}\[\]]')


def _reject_non_json_number(_: str) -> Never:
    raise ValueError("invalid JSON numeric constant")


def validate_json_structure(text: str) -> None:
    depth = 0
    in_string = False
    next_unescaped = 0
    for match in _STRUCTURAL_OR_ESCAPE.finditer(text):
        if match.start() < next_unescaped:
            continue
        token = match.group()
        if token == '"':
            in_string = not in_string
        elif in_string:
            if token == "\\":
                next_unescaped = match.start() + 2
        elif token in "{[":
            depth += 1
            if depth > MAX_JSON_DEPTH:
                raise ValueError("JSON nesting limit exceeded")
        else:
            depth -= 1

    # Use the decoder only to validate syntax. Numeric values and the validated
    # document are stored and analyzed as uploaded, without numeric conversion.
    json.loads(text, parse_int=str, parse_float=str, parse_constant=_reject_non_json_number)
