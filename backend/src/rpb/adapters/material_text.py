"""Read the revision-bound text of supported static material files."""

import re
from uuid import UUID

from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.material_html import extract_html_text
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    HTML_MATERIAL_TYPES,
    MATERIAL_MEDIA_TYPES,
    STATIC_TEXT_MATERIAL_TYPES,
    material_suffix,
)
from rpb.modules.construction.domain.material_table import is_delimited_table

_BINARY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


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


def decode_material_text(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise MaterialTextError("invalid text encoding") from None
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
    if content_format not in HTML_MATERIAL_TYPES:
        raise MaterialTextError("unsupported material format")
    text = extract_html_text(decode_material_text(raw))
    if text is None:
        raise MaterialTextError("unrecognized HTML content")
    return require_readable_text(text)


def validate_material_upload(kind: str, filename: str, content: bytes) -> None:
    """Check the received format before the registration transaction."""
    suffix = material_suffix(filename)
    if kind != "material" or suffix not in MATERIAL_MEDIA_TYPES:
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
    try:
        text = decode_material_text(content)
    except MaterialTextError:
        raise AccountError("VALIDATION_FILE_UNREADABLE", 422) from None
    supported = (
        extract_html_text(text) is not None
        if suffix in HTML_MATERIAL_TYPES
        else not is_delimited_table(text)
    )
    if not supported:
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
