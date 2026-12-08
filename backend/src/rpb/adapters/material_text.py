"""Read the revision-bound text of supported static material files."""

import re
from collections.abc import Callable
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
from rpb.adapters.material_toml import TomlBudgetExceeded, validate_toml_structure
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    HTML_MATERIAL_TYPES,
    MATERIAL_MEDIA_TYPES,
    STATIC_TEXT_MATERIAL_TYPES,
    material_suffix,
)
from rpb.modules.construction.domain.material_table import is_delimited_table

_BINARY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


_STRUCTURED_TEXT_VALIDATORS: dict[str, Callable[[str], None]] = {
    "ipynb": validate_notebook_structure,
    "json": validate_json_structure,
    "toml": validate_toml_structure,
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


def require_readable_text(text: str) -> str:
    if not any(char.isprintable() and not char.isspace() for char in text):
        raise MaterialTextError("empty text content")
    return text


def prepare_material_text(raw: bytes, content_format: str) -> str:
    if content_format in STATIC_TEXT_MATERIAL_TYPES:
        return prepare_static_text(raw)
    if content_format == "ipynb":
        return prepare_notebook(raw).text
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
    if kind != "material" or suffix not in MATERIAL_MEDIA_TYPES:
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
    validator = _STRUCTURED_TEXT_VALIDATORS.get(suffix)
    try:
        text = _decode_utf8(content) if validator else decode_material_text(content)
    except MaterialTextError:
        raise AccountError("VALIDATION_FILE_UNREADABLE", 422) from None
    if validator:
        try:
            validator(text)
        except NotebookBudgetExceeded, TomlBudgetExceeded:
            raise AccountError("VALIDATION_FILE_UNREADABLE", 422) from None
        except ValueError, RecursionError:
            if not is_delimited_table(text):
                raise AccountError("VALIDATION_FILE_UNREADABLE", 422) from None
        else:
            return
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
    if suffix in HTML_MATERIAL_TYPES:
        supported = extract_html_text(text) is not None
    else:
        supported = not is_delimited_table(text)
    if not supported:
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
