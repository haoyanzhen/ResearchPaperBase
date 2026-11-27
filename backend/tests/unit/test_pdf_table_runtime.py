import hashlib

import pytest

from rpb.adapters import pdf_table_runtime as runtime


def binding():
    raw, text = b"%PDF-fake", "Table 1: Example\nA 1"
    pages = [dict(page=1, start=0, end=len(text))]
    report = dict(
        publication_allowed=False,
        status="pending",
        revision=runtime.pdf_table_source.REVISION,
        pdf_digest=hashlib.sha256(raw).hexdigest(),
        text_digest=hashlib.sha256(text.encode()).hexdigest(),
        text_revision="v1",
        source_pages=pages,
        layout_candidates=[dict(status="pending")],
    )
    return raw, text, pages, report


def test_sandbox_result_binding_and_pending_only(monkeypatch):
    raw, text, pages, report = binding()
    calls = []

    def isolate(script, data):
        assert data == raw
        compile(script, "<table-source>", "exec")
        assert "resource.RLIMIT_CPU" in script and "resource.RLIMIT_FSIZE" in script
        calls.append(1)
        return report

    monkeypatch.setattr(runtime, "isolated", isolate)
    assert runtime.inspect_isolated_tables(raw, text, pages, text_revision="v1") == report
    assert calls == [1]


@pytest.mark.parametrize(
    "defect",
    ["verified", "source", "text", "revision", "pages", "parser", "candidate", "malformed"],
)
def test_sandbox_cannot_upgrade_or_rebind_another_source(monkeypatch, defect):
    raw, text, pages, report = binding()
    if defect == "verified":
        report["publication_allowed"] = True
    elif defect == "source":
        report["pdf_digest"] = "stale"
    elif defect == "text":
        report["text_digest"] = "stale"
    elif defect == "revision":
        report["text_revision"] = "stale"
    elif defect == "pages":
        report["source_pages"] = []
    elif defect == "parser":
        report["revision"] = "stale"
    elif defect == "candidate":
        report["layout_candidates"][0]["status"] = "verified"
    else:
        report = None
    monkeypatch.setattr(runtime, "isolated", lambda *a: report)
    result = runtime.inspect_isolated_tables(raw, text, pages, text_revision="v1")
    assert (
        result["publication_allowed"] is False and result["reason"] == "layout_source_unavailable"
    )


def test_command_budget_refuses_instead_of_truncating(monkeypatch):
    monkeypatch.setattr(runtime.base64, "b64encode", lambda b: b"0" * 100_001)
    with pytest.raises(ValueError, match="command budget"):
        runtime.source_script({"text": "abc"})


def test_oversize_input_never_enters_parser(monkeypatch):
    monkeypatch.setattr(runtime, "isolated", lambda *a: pytest.fail("must reject before sandbox"))
    result = runtime.inspect_isolated_tables(b"%PDF-", "x" * 200_001, [], text_revision="v1")
    assert result["reason"] == "layout_source_input_limit"


def test_content_injection_is_only_data_in_script():
    text = "'); __import__('os').system('UNTRUSTED'); #"
    script = runtime.source_script({"text": text})
    compile(script, "<table-source>", "exec")
    assert "UNTRUSTED" not in script
