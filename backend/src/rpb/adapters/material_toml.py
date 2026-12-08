"""Validate TOML without replacing the original source used for evidence."""

import re
import tomllib

MAX_TOML_DEPTH = 256
MAX_TOML_STRUCTURE_TOKENS = 100_000

_SOURCE_TOKEN = re.compile(r"""\#[^\r\n]*|"{3}|"|'{3}|'|[.\[\]{}=,\n]""")
_STRING_END = {
    '"': re.compile(r'\\[^\r\n]|["\r\n]'),
    "'": re.compile(r"['\r\n]"),
    '"""': re.compile(r'\\[\s\S]|"{3,5}'),
    "'''": re.compile(r"'{3,5}"),
}


class TomlBudgetExceeded(ValueError):
    """The TOML structure exceeds the static parser's work budget."""


def _after_string(text: str, start: int, delimiter: str) -> int:
    end_pattern = _STRING_END[delimiter]
    match = end_pattern.search(text, start)
    while match is not None and match[0].startswith("\\"):
        match = end_pattern.search(text, match.end())
    return len(text) if match is None else match.end()


def _check_toml_budget(text: str) -> None:
    # tomllib keeps dotted-key prefixes and builds a tree. Bound its work before parsing.
    pos = depth = dots = tokens = 0
    while match := _SOURCE_TOKEN.search(text, pos):
        pos = match.end()
        token = match[0]
        if token.startswith("#"):
            continue
        if token in _STRING_END:
            pos = _after_string(text, pos, token)
            continue
        if token == "\n":
            dots = 0
            continue
        if token == ".":
            dots += 1
        else:
            dots = 0
        if token in "[{":
            depth += 1
        elif token in "]}":
            depth -= 1
        tokens += 1
        if depth > MAX_TOML_DEPTH or dots >= MAX_TOML_DEPTH or tokens > MAX_TOML_STRUCTURE_TOKENS:
            raise TomlBudgetExceeded("TOML structure exceeds parsing limits")


def validate_toml_structure(text: str) -> None:
    _check_toml_budget(text)
    tomllib.loads(text, parse_float=str)
