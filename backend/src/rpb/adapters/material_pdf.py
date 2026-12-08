"""Prepare non-paper PDFs and verify the fixed text and original page offsets."""

import hashlib
import json
from typing import Any
from uuid import UUID, uuid5

from rpb.adapters.pdf_processing import parse_pdf
from rpb.modules.account_config.application.ports import AccountError

PDF_MATERIAL_FAILURES = {
    "corrupt_content": "PDF 损坏，无法提取正文。",
    "encrypted_content": "PDF 受口令保护，请上传可读取的原件。",
    "no_usable_text": "PDF 没有可提取的文字。",
    "parser_unavailable": "当前环境无法运行 PDF 隔离解析器。",
    "safety_limit": "PDF 解析未能在资源限制内完成。",
}


def extract_pdf_material(raw: bytes) -> dict[str, Any]:
    try:
        result = parse_pdf(raw)
    except ValueError:
        return {"reason": "parser_unavailable", "text": None, "segments": []}
    if result["reason"] is None:
        text = result["text"]
        try:
            text.encode("utf-8")
        except UnicodeError:
            return {"reason": "corrupt_content", "text": None, "segments": []}
        if "\x00" in text:
            return {"reason": "corrupt_content", "text": None, "segments": []}
        if not any(char.isprintable() and not char.isspace() for char in text):
            return {"reason": "no_usable_text", "text": None, "segments": []}
    return result


def pdf_text_revision(
    processing_revision: UUID, document_digest: str, text: str, pages: list[dict[str, int]]
) -> str:
    material = json.dumps([document_digest, text, pages], sort_keys=True, ensure_ascii=False)
    return str(uuid5(processing_revision, material))


def verified_pdf_material(
    prepared: Any, basis: Any, document_digest: str
) -> tuple[str, list[dict[str, int]]]:
    try:
        text, pages = prepared["text"], prepared["pdf_locations"]
        if (
            not pages
            or prepared["text_revision_id"] != basis["text_revision_id"]
            or prepared["sha256"] != hashlib.sha256(text.encode()).hexdigest()
            or pdf_text_revision(UUID(basis["processing_revision"]), document_digest, text, pages)
            != basis["text_revision_id"]
        ):
            raise ValueError("PDF preparation differs from frozen revision")
    except KeyError, TypeError, AttributeError, ValueError:
        raise AccountError("STORAGE_FILE_UNAVAILABLE", 410) from None
    return text, pages
