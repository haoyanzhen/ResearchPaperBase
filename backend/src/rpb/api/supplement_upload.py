"""Read the bounded multipart envelope for a single Construction supplement."""

from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request

from rpb.modules.account_config.application.ports import AccountError

FILE_BYTES = 50 * 1024 * 1024
BODY_BYTES = FILE_BYTES + 1024 * 1024
UploadValidator = Callable[[str, str, bytes], None]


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


async def read_supplement_upload(request: Request, validate: UploadValidator) -> SupplementUpload:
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
        content = await file.read()
        await run_in_threadpool(validate, kind, file.filename, content)
        return SupplementUpload(kind, title, file.filename, content)
    finally:
        await form.close()
