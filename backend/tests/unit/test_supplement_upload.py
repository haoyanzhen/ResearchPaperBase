import asyncio

import httpx
import pytest
from starlette import formparsers
from starlette.requests import Request

from rpb.adapters import material_text
from rpb.api import supplement_upload as upload
from rpb.modules.account_config.application.ports import AccountError


def receive(parts, *, truncate=False):
    req = httpx.Request("POST", "http://test/", files=parts)
    body = req.read()
    if truncate:
        body = body[: body.rindex(b"--", 0, -4)]
    chunks = iter(body[i : i + 13] for i in range(0, len(body), 13))

    async def next_message():
        chunk = next(chunks, b"")
        return {"type": "http.request", "body": chunk, "more_body": bool(chunk)}

    request = Request(
        {"type": "http", "headers": [(k.lower(), v) for k, v in req.headers.raw]}, next_message
    )
    return asyncio.run(
        upload.read_supplement_upload(request, material_text.validate_material_upload)
    )


def fields(content=b"abc", *, suffix="txt"):
    return [("kind", (None, "material")), ("file", (f"notes.{suffix}", content, "text/plain"))]


def test_multipart_keeps_original_bytes(monkeypatch):
    monkeypatch.setattr(upload, "FILE_BYTES", 3)
    result = receive(fields() + [("title", (None, "观测"))])
    assert (result.kind, result.filename, result.title, result.content) == (
        "material",
        "notes.txt",
        "观测",
        b"abc",
    )


@pytest.mark.parametrize(
    "extra",
    [
        ("file", ("again.txt", b"x")),
        ("kind", (None, "material")),
        ("other", (None, "x")),
        ("title", (None, "")),
        ("title", (None, "a" * 501)),
    ],
)
def test_multipart_rejects_invalid_fields(extra):
    with pytest.raises(AccountError) as exc:
        receive(fields() + [extra])
    assert exc.value.status == 422


@pytest.mark.parametrize("limit", ["FILE_BYTES", "BODY_BYTES"])
@pytest.mark.parametrize("suffix", ["txt", "rst", "html", "json", "toml", "ipynb", "py"])
def test_limits_count_actual_stream(monkeypatch, limit, suffix):
    monkeypatch.setattr(upload, limit, 2)
    with pytest.raises(AccountError) as exc:
        receive(fields(suffix=suffix))
    assert exc.value.status == 413


def test_reject_truncated_multipart():
    with pytest.raises(AccountError) as exc:
        receive(fields(), truncate=True)
    assert exc.value.status == 422


@pytest.mark.parametrize("case", ["complete", "truncated", "file_limit", "unknown_field"])
def test_parser_closes_owned_temporary_files(monkeypatch, case):
    opened = []
    original = formparsers.SpooledTemporaryFile

    def track(*args, **kwargs):
        stream = original(*args, **kwargs)
        opened.append(stream)
        return stream

    monkeypatch.setattr(formparsers, "SpooledTemporaryFile", track)
    parts = fields()
    if case == "complete":
        receive(parts)
    else:
        if case == "file_limit":
            monkeypatch.setattr(upload, "FILE_BYTES", 2)
        if case == "unknown_field":
            parts.append(("unexpected", (None, "value")))
        with pytest.raises(AccountError):
            receive(parts, truncate=case == "truncated")
    assert opened and all(stream.closed for stream in opened)


@pytest.mark.parametrize(
    ("kind", "filename"),
    [
        ("material", "measurements.csv"),
        ("material", "measurements.tsv"),
        ("material", "notes.txt.xlsx"),
        ("material", "scan.png"),
        ("material", "extensionless"),
        ("paper", "report.TXT"),
        ("paper", "report.RST"),
        ("paper", "report.html"),
        ("paper", "report.json"),
        ("paper", "report.toml"),
        ("paper", "report.ipynb"),
        ("paper", "report.py"),
    ],
)
def test_reject_out_of_scope_declared_format(kind, filename):
    with pytest.raises(AccountError) as exc:
        receive([("kind", (None, kind)), ("file", (filename, b"content"))])
    assert (exc.value.status, exc.value.code) == (415, "VALIDATION_UNSUPPORTED_FORMAT")


def test_declared_material_format_is_case_insensitive():
    assert (
        receive([("kind", (None, "material")), ("file", ("notes.TXT", b"notes"))]).content
        == b"notes"
    )


@pytest.mark.parametrize(
    "text",
    [
        "时间\t温度\n09:00\t18\n10:00\t20\n",
        '\ufeff"one,two",three\r\n\r\n"field with\r\na line","a""b"',
        "A,B\r1,2",
        "a,b,\n1,,",
        "x" * 140000 + ",b\na,c",
    ],
    ids=["tsv", "quoted-csv", "cr-only", "empty-fields", "long-field"],
)
def test_whole_table_as_txt_is_unsupported(text):
    with pytest.raises(AccountError) as exc:
        receive(fields(text.encode()))
    assert (exc.value.status, exc.value.code) == (415, "VALIDATION_UNSUPPORTED_FORMAT")


@pytest.mark.parametrize(
    "text",
    [
        "a,b",
        "a,b\n1,2\n观测结束",
        "摘要\na,b\n1,2",
        "a,b\n1,2,3",
        'a,b\n"unclosed,b',
        "a,b\n1\t2",
        '"a\nb",c',
    ],
)
def test_partial_table_is_preserved_as_txt(text):
    raw = text.encode()
    assert receive(fields(raw)).content == raw


def test_unreadable_txt_returns_validation_error():
    with pytest.raises(AccountError) as exc:
        receive(fields(b"a,b\n1,\xff"))
    assert (exc.value.status, exc.value.code) == (422, "VALIDATION_FILE_UNREADABLE")


@pytest.mark.parametrize("raw", [b",,\n,,", b"x,y\n, ", b"\t\n\t"])
def test_empty_records_do_not_reach_minimum_table_size(raw):
    assert receive(fields(raw)).content == raw


@pytest.mark.parametrize(
    "suffix", ["txt", "md", "rst", "html", "htm", "json", "toml", "ipynb", "py"]
)
def test_material_format_scan_runs_off_event_loop(monkeypatch, suffix):
    import threading

    caller = threading.get_ident()
    original = material_text.validate_material_upload
    checked = []

    def check(kind, filename, content):
        checked.append(threading.get_ident())
        original(kind, filename, content)

    monkeypatch.setattr(material_text, "validate_material_upload", check)
    raw = {
        "html": b"<p>abc</p>",
        "htm": b"<p>abc</p>",
        "json": b'{"i":4}',
        "toml": b"i = 4",
        "ipynb": b'{"nbformat":4,"nbformat_minor":2,"metadata":{},"cells":[]}',
    }.get(suffix, b"abc")
    assert receive(fields(raw, suffix=suffix)).content == raw
    assert len(checked) == 1 and checked[0] != caller


def test_markdown_attachment_keeps_markup_bom_and_line_endings():
    raw = b"\xef\xbb\xbf# Header\r\n\r\n| A | B |\r\n| - | - |\r\n| x | y |\r\n"
    result = receive([("kind", (None, "material")), ("file", ("report.MD", raw, "text/markdown"))])
    assert result.filename == "report.MD"
    assert result.content == raw
