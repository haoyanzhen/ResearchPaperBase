"""Static TXT preparation from a pinned Construction file."""

import re
from uuid import UUID

from rpb.adapters.immutable_files import ImmutableFileStore

_BINARY_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]")


class MaterialTextError(ValueError):
    """The pinned file cannot supply usable TXT content."""


def read_material_txt(
    store: ImmutableFileStore, project: UUID, attempt: UUID, document: UUID, digest: str
) -> str:
    raw = store.read(project, attempt, document, digest)
    return prepare_txt_bytes(raw)


def prepare_txt_bytes(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise MaterialTextError("invalid TXT encoding") from None
    if not any(char.isprintable() and not char.isspace() for char in text):
        raise MaterialTextError("empty TXT content")
    if _BINARY_CONTROL.search(text):
        raise MaterialTextError("binary TXT content")
    return text
