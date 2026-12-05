"""Read the bounded multipart envelope for a single Construction supplement."""

import re
from collections.abc import AsyncGenerator
from dataclasses import dataclass

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request

from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.material_identity import (
    P0_MATERIAL_SUFFIXES,
    STATIC_TEXT_MATERIAL_TYPES,
    material_suffix,
)
from rpb.modules.construction.domain.material_table import is_delimited_table

FILE_BYTES = 50 * 1024 * 1024
BODY_BYTES = FILE_BYTES + 1024 * 1024


@dataclass(frozen=True, slots=True)
class SupplementUpload:
    kind: str
    title: str | None
    filename: str
    content: bytes


class _SupplementParser(MultiPartParser):
    complete = False
    file_bytes = 0

    def on_part_data(self, data: bytes, start: int, end: int) -> None:
        if self._current_part.file is not None:
            self.file_bytes += end - start
            if self.file_bytes > FILE_BYTES:
                raise AccountError("VALIDATION_PAYLOAD_TOO_LARGE", 413)
        super().on_part_data(data, start, end)

    def on_end(self) -> None:
        self.complete = True
        super().on_end()


def _check_static_text_format(content: bytes) -> None:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise AccountError("VALIDATION_FILE_UNREADABLE", 422) from None
    if re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", text):
        raise AccountError("VALIDATION_FILE_UNREADABLE", 422)
    if is_delimited_table(text):
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)


async def read_supplement_upload(request: Request) -> SupplementUpload:
    media = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media != "multipart/form-data":
        raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)

    async def bounded_stream() -> AsyncGenerator[bytes]:
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > BODY_BYTES:
                raise AccountError("VALIDATION_PAYLOAD_TOO_LARGE", 413)
            yield chunk
        if not parser.complete:
            raise MultiPartException("Incomplete multipart body")

    parser = _SupplementParser(
        request.headers, bounded_stream(), max_files=1, max_fields=2, max_part_size=2048
    )
    try:
        form = await parser.parse()
    except MultiPartException:
        raise AccountError("VALIDATION_FIELD_INVALID", 422) from None
    try:
        fields = form.multi_items()
        if len(fields) != len(form) or set(form) - {"file", "kind", "title"}:
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        file, kind, title = form.get("file"), form.get("kind"), form.get("title")
        if not isinstance(file, UploadFile) or not file.filename or "\x00" in file.filename:
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        if not isinstance(kind, str) or kind not in {"paper", "material"}:
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        if title is not None and (
            not isinstance(title, str)
            or not title.strip()
            or "\x00" in title
            or not 1 <= len(title) <= 500
        ):
            raise AccountError("VALIDATION_FIELD_INVALID", 422)
        suffix = material_suffix(file.filename)
        allowed = P0_MATERIAL_SUFFIXES if kind == "material" else {"pdf"}
        if suffix not in allowed:
            raise AccountError("VALIDATION_UNSUPPORTED_FORMAT", 415)
        content = await file.read()
        if suffix in STATIC_TEXT_MATERIAL_TYPES:
            await run_in_threadpool(_check_static_text_format, content)
        return SupplementUpload(kind, title, file.filename, content)
    finally:
        await form.close()
