"""CKAN Action API results stay bounded and retain verifiable leads."""

from urllib.parse import parse_qs, urlsplit

import pytest

from rpb.adapters.llm_provider import ProviderFailure
from rpb.adapters.material_retrieval import MaterialRetrieval, resource_lead
from rpb.adapters.source_provider import SourceProvider
from rpb.modules.account_config.domain.sources import SourceError, validate_source
from rpb.modules.construction.domain.material_identity import P0_MATERIAL_SUFFIXES

CONFIG = {
    "name": "Public catalog",
    "provider": "ckan",
    "base_url": "https://catalog.example",
    "access_mode": "anonymous",
}
WINDOW = {"published_from": None, "published_until": None}


def catalog(resources, count=1):
    return {"success": True, "result": {"count": count, "results": [{"resources": resources}]}}


class CatalogHTTP:
    def __init__(self, *pages):
        self.pages = iter(pages)
        self.requests = []

    def request(self, base, path, secret, protocol, version, payload, timeout, authorize, **kw):
        with authorize():
            self.requests.append((base, path, secret, protocol))
        response = next(self.pages)
        if isinstance(response, Exception):
            raise response
        return response


def search(http, limit=5, window=WINDOW, authorize=None):
    from contextlib import nullcontext

    return MaterialRetrieval(http).search(
        CONFIG,
        lambda: "",
        "storm reports + logs",
        window,
        limit,
        authorize or (lambda _: nullcontext()),
    )


@pytest.mark.parametrize("suffix", sorted(P0_MATERIAL_SUFFIXES))
def test_mr02_each_p0_suffix_is_a_file_lead(suffix):
    lead = resource_lead({"name": "Protocol", "url": f"https://site.example/file.{suffix}?v=1"})
    assert lead["content_format"] == suffix
    assert lead["availability"] == "download_hint"


def test_mr02_catalog_pagination_dates_budget_and_missing_evidence():
    page1 = catalog(
        [
            {
                "id": "undated",
                "name": "Undated",
                "url": "https://site.example/report.pdf",
                "created": "2026-12-01T01:00:00Z",
            },
            {
                "id": "no-title",
                "format": "PDF",
                "url": "https://site.example/get/193",
                "issued": "2026-12-01",
            },
            None,
        ],
        2,
    )
    page2 = catalog(
        [
            {
                "id": "edge",
                "name": "Excluded",
                "url": "https://site.example/p.md",
                "issued": "2026-12-02T00:00:00Z",
            },
            {
                "id": "notes",
                "name": "Field notes",
                "url": "https://site.example/notes.md",
                "issued": "2026-12-01T23:59:59Z",
            },
            {
                "id": "over-budget",
                "name": "Third",
                "url": "https://site.example/file.txt",
                "issued": "2026-12-01T23:59:59Z",
            },
        ],
        2,
    )
    http = CatalogHTTP(page1, page2)
    result = search(
        http,
        limit=2,
        window={
            "published_from": "2026-12-01T00:00:00Z",
            "published_until": "2026-12-02T00:00:00Z",
        },
    )
    assert result["items"][0] == {
        "title": None,
        "title_status": "needs_title",
        "content_format": "pdf",
        "external_id": "no-title",
        "url": "https://site.example/get/193",
        "availability": "download_hint",
    }
    assert result["items"][1]["external_id"] == "notes"
    assert result["skipped_date"] == 2 and result["skipped_invalid"] == 1 and result["limited"]
    assert [parse_qs(urlsplit(path).query) for _, path, _, _ in http.requests] == [
        {"q": ["storm reports + logs"], "rows": ["20"], "start": [str(offset)]} for offset in (0, 1)
    ]
    assert all(
        urlsplit(path).path == "/api/3/action/package_search"
        and (base, secret, protocol) == (CONFIG["base_url"], "", "source_ckan")
        for base, path, secret, protocol in http.requests
    )


@pytest.mark.parametrize(
    "value",
    [
        {"success": False},
        {"success": True, "result": {"count": True, "results": []}},
        catalog([], count=0),
        {"success": True, "result": {"count": 1, "results": [{}]}},
        {"success": True, "result": {"count": 1, "results": [{"resources": [], "private": True}]}},
    ],
)
def test_mr01_malformed_catalog_response_cannot_pass(value):
    with pytest.raises(ProviderFailure, match="PROVIDER_RESPONSE_INVALID"):
        search(CatalogHTTP(value))


def test_mr01_connection_sample_and_anonymous_access(monkeypatch):
    resources = [
        {"name": "Guide", "url": "https://site.example/guide.html"},
        {"name": "Website", "url": "https://site.example/home", "format": "HTML"},
        {"name": "Spreadsheet", "url": "https://site.example/data.csv"},
        {"name": "Image", "url": "https://site.example/photo.png"},
        {"name": "Unsafe", "url": "javascript:alert(1)"},
        {"name": "Private URL", "url": "https://user:password@site.example/file.pdf"},
        {},
    ]
    http = CatalogHTTP(catalog(resources))
    monkeypatch.setattr(SourceProvider, "request", http.request)
    assert validate_source(CONFIG)["access_mode"] == "anonymous"
    with pytest.raises(SourceError, match="VALIDATION_FIELD_INVALID"):
        validate_source({**CONFIG, "access_mode": "api_key"})
    assert SourceProvider().execute(CONFIG, "test", None, "stored") == {
        "material_lead_counts": {
            "download_hint": 1,
            "web_link": 1,
            "unsupported_format": 2,
            "missing_link": 2,
            "invalid": 1,
        }
    }
    assert http.requests[0][2] == ""
    rows = search(CatalogHTTP(catalog(resources)), limit=10)["diagnostic_items"]
    assert all(row["url"] is None for row in rows if row["availability"] == "missing_link")


def test_mr03_remote_throttling_is_not_resent():
    error = ProviderFailure("PROVIDER_RATE_LIMITED")
    http = CatalogHTTP(error)
    with pytest.raises(ProviderFailure, match=error.code):
        search(http)
    assert len(http.requests) == 1


@pytest.mark.parametrize("field", ["format", "mimetype"])
def test_mr02_unsupported_and_web_leads_do_not_consume_p0_budget(field):
    result = search(
        CatalogHTTP(
            catalog(
                [
                    {"name": "Data", "url": "https://site.example/r.csv"},
                    {"name": "Video", "url": "https://site.example/r.mp4"},
                    {"name": "Website", "url": "https://site.example/website"},
                    {
                        "name": "Report",
                        "url": "https://site.example/report/17",
                        field: "application/pdf",
                    },
                ]
            )
        ),
        limit=1,
    )
    assert [(item["title"], item["content_format"]) for item in result["items"]] == [
        ("Report", "pdf")
    ]
    assert result["diagnostics"] == {"unsupported_format": 2, "web_link": 1}
    assert len(result["diagnostic_items"]) == 3


def test_mr02_empty_catalog_and_incomplete_empty_page_are_distinct():
    empty = {"success": True, "result": {"count": 0, "results": []}}
    assert search(CatalogHTTP(empty)) == {
        "items": [],
        "limited": False,
        "skipped_date": 0,
        "skipped_invalid": 0,
        "exhausted": True,
        "diagnostics": {},
        "diagnostic_items": [],
    }
    assert search(CatalogHTTP({"success": True, "result": {"count": 3, "results": []}}))["limited"]
