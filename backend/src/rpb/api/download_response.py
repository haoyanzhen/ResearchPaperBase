"""Private original-file downloads."""

from fastapi import Response


def private_attachment(content: bytes, media_type: str, filename: str) -> Response:
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }
    if media_type.partition(";")[0] == "text/html":
        headers["Content-Security-Policy"] = "sandbox; default-src 'none'"
    return Response(content, media_type=media_type, headers=headers)
