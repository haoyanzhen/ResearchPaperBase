"""Prepare non-paper PDFs and their original page offsets."""

from typing import Any

from rpb.adapters.pdf_processing import parse_pdf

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
