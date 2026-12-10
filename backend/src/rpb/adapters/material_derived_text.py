"""Seal derived material text and locators to the uploaded original."""

import hashlib
import json
from typing import Any
from uuid import UUID, uuid5

from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    OFFICE_MATERIAL_TYPES,
    SLIDE_MATERIAL_TYPES,
    WORD_MATERIAL_TYPES,
)

# PDF uploads created before Office support already store this key.
DERIVED_MATERIAL_LOCATIONS = {"pdf": "pdf_locations"} | dict.fromkeys(
    OFFICE_MATERIAL_TYPES, "office_locations"
)
PUBLISHED_PAGE_PROOFS = {"pdf": ("pdf_page_map_digest", "source_pages")} | dict.fromkeys(
    SLIDE_MATERIAL_TYPES, ("slide_map_digest", "source_slides")
)


def derived_text_revision(
    processing_revision: UUID,
    document_digest: str,
    text: str,
    locations: list[dict[str, int | None]],
    word_layout: dict[str, Any] | None = None,
) -> str:
    payload: list[Any] = [document_digest, text, locations]
    if word_layout is not None:
        payload.append(word_layout)
    material = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return str(uuid5(processing_revision, material))


def verified_derived_material(
    prepared: Any, basis: Any, document_digest: str, content_format: str
) -> tuple[str, list[dict[str, int | None]]]:
    try:
        text = prepared["text"]
        locations = prepared[DERIVED_MATERIAL_LOCATIONS[content_format]]
        word_layout = prepared["word_layout"] if content_format in WORD_MATERIAL_TYPES else None
        if (
            not locations
            or (content_format in WORD_MATERIAL_TYPES and not isinstance(word_layout, dict))
            or prepared["text_revision_id"] != basis["text_revision_id"]
            or prepared["sha256"] != hashlib.sha256(text.encode()).hexdigest()
            or derived_text_revision(
                UUID(basis["processing_revision"]), document_digest, text, locations, word_layout
            )
            != basis["text_revision_id"]
        ):
            raise ValueError("derived preparation differs from frozen revision")
    except KeyError, TypeError, AttributeError, ValueError:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
    return text, locations
