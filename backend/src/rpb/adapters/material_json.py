"""Check JSON structure while keeping its original text and numeric spelling."""

import json
import re
from collections.abc import Callable
from typing import Any, Never

MAX_JSON_DEPTH = 256
_STRUCTURAL_OR_ESCAPE = re.compile(r'["\\{}\[\]]')
_STRUCTURAL_WITH_SEPARATORS = re.compile(r'["\\{}\[\],:]')


class JsonBudgetExceeded(ValueError):
    """A structured file exceeds the static JSON parsing budget."""


def _reject_non_json_number(_: str) -> Never:
    raise ValueError("invalid JSON numeric constant")


def load_bounded_json(
    text: str,
    *,
    parse_int: Callable[[str], object] = str,
    parse_float: Callable[[str], object] = str,
    max_structure_tokens: int | None = None,
) -> Any:
    depth = 0
    tokens = 0
    in_string = False
    next_unescaped = 0
    pattern = _STRUCTURAL_OR_ESCAPE if max_structure_tokens is None else _STRUCTURAL_WITH_SEPARATORS
    for match in pattern.finditer(text):
        if match.start() < next_unescaped:
            continue
        token = match.group()
        if token == '"':
            in_string = not in_string
        elif in_string:
            if token == "\\":
                next_unescaped = match.start() + 2
        else:
            if token in "{[":
                depth += 1
            elif token in "}]":
                depth -= 1
            tokens += 1
            if depth > MAX_JSON_DEPTH:
                raise JsonBudgetExceeded("JSON nesting limit exceeded")
            if max_structure_tokens is not None and tokens > max_structure_tokens:
                raise JsonBudgetExceeded("JSON structure token limit exceeded")

    return json.loads(
        text, parse_int=parse_int, parse_float=parse_float, parse_constant=_reject_non_json_number
    )


def validate_json_structure(text: str) -> None:
    # Use the decoder only to validate syntax. Numeric values and the validated
    # document are stored and analyzed as uploaded, without numeric conversion.
    load_bounded_json(text)
