"""Decode static UTF-8 material without interpreting markup or following links."""

import re
from uuid import UUID

from rpb.adapters.immutable_files import ImmutableFileStore

_BINARY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class MaterialTextError(ValueError):
    """The pinned file cannot supply usable text."""


def read_material_txt(
    store: ImmutableFileStore, project: UUID, attempt: UUID, document: UUID, digest: str
) -> str:
    raw = store.read(project, attempt, document, digest)
    return prepare_static_text(raw)


def prepare_static_text(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise MaterialTextError("invalid text encoding") from None
    if not any(char.isprintable() and not char.isspace() for char in text):
        raise MaterialTextError("empty text content")
    if _BINARY_CONTROL.search(text):
        raise MaterialTextError("binary text content")
    return text
