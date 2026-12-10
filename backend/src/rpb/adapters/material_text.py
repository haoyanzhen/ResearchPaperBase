"""Read the revision-bound text of supported static material files."""

import ast
import re
from codecs import lookup
from collections.abc import Callable
from tokenize import detect_encoding
from uuid import UUID

from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.material_html import extract_html_text
from rpb.adapters.material_json import validate_json_structure
from rpb.adapters.material_notebook import (
    NotebookBudgetExceeded,
    NotebookText,
    extract_notebook_text,
    validate_notebook_structure,
)
from rpb.adapters.material_office import office_signature
from rpb.adapters.material_toml import TomlBudgetExceeded, validate_toml_structure
from rpb.adapters.material_yaml import YamlNoContent, YamlTableDisguise, validate_yaml_structure
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    HTML_MATERIAL_TYPES,
    MATERIAL_MEDIA_TYPES,
    OFFICE_MATERIAL_TYPES,
    STATIC_TEXT_MATERIAL_TYPES,
    YAML_MATERIAL_TYPES,
    material_suffix,
)
from rpb.modules.construction.domain.material_table import is_delimited_table

_BINARY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")
_PYTHON_BINARY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0e-\x1f]")
_PYTHON_LINE = re.compile(rb"[^\r\n]*(?:\r\n?|\n|\Z)")
_PYTHON_ASCII_PROBE = b"# coding=test \\n +?\t\f\r\n"
_PYTHON_TRANSFORM_CODECS = {"idna", "punycode", "raw-unicode-escape", "unicode-escape"}
_PYTHON_DISAMBIGUATION_CHARS = 16_384


_STRUCTURED_TEXT_VALIDATORS: dict[str, Callable[[str], None]] = {
    "ipynb": validate_notebook_structure,
    "json": validate_json_structure,
    "toml": validate_toml_structure,
    **dict.fromkeys(YAML_MATERIAL_TYPES, validate_yaml_structure),
}


class MaterialTextError(ValueError):
    """The pinned file cannot supply usable text."""


def read_material_txt(
    store: ImmutableFileStore, project: UUID, attempt: UUID, document: UUID, digest: str
) -> str:
    raw = store.read(project, attempt, document, digest)
    return prepare_static_text(raw)


def prepare_static_text(raw: bytes) -> str:
    text = decode_material_text(raw)
    return require_readable_text(text)


def _decode_utf8(raw: bytes) -> str:
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise MaterialTextError("invalid text encoding") from None


def decode_material_text(raw: bytes) -> str:
    text = _decode_utf8(raw)
    if _BINARY_CONTROL.search(text):
        raise MaterialTextError("binary text content")
    return text


def _decode_python_source(raw: bytes) -> str:
    header = (match[0] for match in _PYTHON_LINE.finditer(raw))
    try:
        encoding, _ = detect_encoding(lambda: next(header, b""))
        if lookup(encoding).name in _PYTHON_TRANSFORM_CODECS or _PYTHON_ASCII_PROBE.decode(
            encoding
        ) != _PYTHON_ASCII_PROBE.decode("ascii"):
            raise MaterialTextError("invalid Python source encoding")
        text = raw.decode(encoding)
        text.encode("utf-8")
    except UnicodeError, LookupError, SyntaxError:
        raise MaterialTextError("invalid Python source encoding") from None
    if _PYTHON_BINARY_CONTROL.search(text):
        raise MaterialTextError("binary Python source content")
    return text


def _has_python_syntax(text: str) -> bool:
    # Inspect only a bounded, complete-line prefix of text that resembles a table.
    truncated = len(text) > _PYTHON_DISAMBIGUATION_CHARS
    if truncated:
        end = max(
            text.rfind("\n", 0, _PYTHON_DISAMBIGUATION_CHARS),
            text.rfind("\r", 0, _PYTHON_DISAMBIGUATION_CHARS),
        )
        if end < 0:
            return False
        text = text[:end]
    lines = text.splitlines(keepends=True)
    if all(not line.strip() or line.lstrip(" \t\f").startswith("#") for line in lines):
        return True
    try:
        statements = ast.parse(text).body
    except SyntaxError as error:
        if not truncated or error.lineno is None or error.lineno <= 1:
            return False
        try:
            statements = ast.parse("".join(lines[: error.lineno - 1])).body
        except SyntaxError, RecursionError, ValueError:
            return False
    except RecursionError, ValueError:
        return False
    # A typical table of comma-separated names or literals parses as bare tuples.
    return any(
        not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Tuple))
        or any(isinstance(child, ast.Call) for child in ast.walk(node))
        for node in statements
    )


def require_readable_text(text: str) -> str:
    if not any(char.isprintable() and not char.isspace() for char in text):
        raise MaterialTextError("empty text content")
    return text


def prepare_material_text(raw: bytes, content_format: str) -> str:
    if content_format in STATIC_TEXT_MATERIAL_TYPES:
        return prepare_static_text(raw)
    if content_format == "ipynb":
        return prepare_notebook(raw).text
    if content_format == "py":
        return require_readable_text(_decode_python_source(raw))
    if content_format in _STRUCTURED_TEXT_VALIDATORS:
        source = _decode_utf8(raw)
        try:
            _STRUCTURED_TEXT_VALIDATORS[content_format](source)
        except ValueError, RecursionError:
            raise MaterialTextError(f"invalid {content_format.upper()} structure") from None
        return require_readable_text(source)
    if content_format not in HTML_MATERIAL_TYPES:
        raise MaterialTextError("unsupported material format")
    text = extract_html_text(decode_material_text(raw))
    if text is None:
        raise MaterialTextError("unrecognized HTML content")
    return require_readable_text(text)


def prepare_notebook(raw: bytes) -> NotebookText:
    source = _decode_utf8(raw)
    try:
        notebook = extract_notebook_text(source)
    except ValueError, RecursionError:
        raise MaterialTextError("invalid notebook structure") from None
    require_readable_text(notebook.text)
    return notebook


def validate_material_upload(kind: str, filename: str, content: bytes) -> None:
    """Check the received format before the registration transaction."""
    suffix = material_suffix(filename)
    if kind == "paper":
        if suffix != "pdf" or not content.startswith(b"%PDF-"):
            raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
        if b"%%EOF" not in content[-1024:]:
            raise AccountError("VALIDATION_FILE_UNREADABLE", 422)
        return
    if kind != "material" or suffix not in MATERIAL_MEDIA_TYPES:
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
    if suffix == "pdf":
        if not content.startswith(b"%PDF-"):
            raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
        return
    if suffix in OFFICE_MATERIAL_TYPES:
        if not office_signature(content, suffix):
            raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
        return
    validator = _STRUCTURED_TEXT_VALIDATORS.get(suffix)
    try:
        if suffix == "py":
            text = _decode_python_source(content)
        else:
            text = _decode_utf8(content) if validator else decode_material_text(content)
    except MaterialTextError:
        raise AccountError("VALIDATION_FILE_UNREADABLE", 422) from None
    if validator:
        try:
            validator(text)
        except YamlNoContent:
            return
        except YamlTableDisguise:
            raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415) from None
        except NotebookBudgetExceeded, TomlBudgetExceeded:
            raise AccountError("VALIDATION_FILE_UNREADABLE", 422) from None
        except ValueError, RecursionError:
            if suffix in YAML_MATERIAL_TYPES or not is_delimited_table(text):
                raise AccountError("VALIDATION_FILE_UNREADABLE", 422) from None
        else:
            return
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
    if suffix in HTML_MATERIAL_TYPES:
        supported = extract_html_text(text) is not None
    else:
        supported = not is_delimited_table(text) or (suffix == "py" and _has_python_syntax(text))
    if not supported:
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
