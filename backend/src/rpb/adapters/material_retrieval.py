"""Search public CKAN catalogs without downloading the resources they describe."""

from collections import Counter
from datetime import date, datetime
from time import sleep
from typing import Any
from urllib.parse import urlencode, urlsplit

from rpb.adapters.llm_provider import HTTPProvider, ProviderFailure
from rpb.adapters.paper_retrieval import text
from rpb.modules.construction.domain.material_identity import (
    MATERIAL_MEDIA_TYPES,
    P0_MATERIAL_SUFFIXES,
    material_suffix,
    normalized_material_title,
)
from rpb.modules.construction.domain.runs import RunInputError, instant

CATALOG_SEARCH = "/api/3/action/package_search"
PAGE_SIZE = 20
MAX_PACKAGES = 200
MAX_DIAGNOSTIC_LEADS = 20
MIME_SUFFIXES = {
    mime: suffix
    for suffix, mime in reversed(tuple(MATERIAL_MEDIA_TYPES.items()))
    if mime != "application/octet-stream"
}


def catalog_page(value: Any, limit: int) -> tuple[int, list[dict[str, Any]]]:
    result = (
        value.get("result") if isinstance(value, dict) and value.get("success") is True else None
    )
    if not isinstance(result, dict):
        raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
    total, packages = result.get("count"), result.get("results")
    if (
        type(total) is not int
        or total < 0
        or not isinstance(packages, list)
        or len(packages) > min(limit, total)
        or any(
            not isinstance(package, dict)
            or not isinstance(package.get("resources"), list)
            or package.get("private") is True
            for package in packages
        )
    ):
        raise ProviderFailure("PROVIDER_RESPONSE_INVALID")
    return total, packages


def resource_url(value: Any) -> str | None:
    url = text(value)
    if not url or len(url) > 2048 or any(ord(char) <= 32 or char == "\\" for char in url):
        return None
    try:
        parsed = urlsplit(url)
        parsed.port
        if parsed.scheme in {"https", "http"} and parsed.hostname and parsed.username is None:
            return url
    except ValueError:
        pass
    return None


def resource_lead(resource: dict[str, Any]) -> dict[str, Any] | None:
    url = resource_url(resource.get("url"))
    identity = text(resource.get("id"))
    title = (text(resource.get("name")) or "")[:1000]
    label = (text(resource.get("format")) or "").lower().lstrip(".")
    suffix = material_suffix(urlsplit(url).path) if url else ""
    if not (url or identity or title or label):
        return None
    # CKAN can return a format label without a filename, or a filename without a label.
    mime = (text(resource.get("mimetype")) or "").partition(";")[0].strip().lower()
    labeled_suffix = MIME_SUFFIXES.get(label.partition(";")[0].strip(), label)
    content_format = labeled_suffix or suffix or MIME_SUFFIXES.get(mime)
    if label in {"html", "htm"} and suffix in P0_MATERIAL_SUFFIXES:
        content_format = suffix
    if label in {"file", "download"} and suffix:
        content_format = suffix
    if not url:
        status = "missing_link"
    elif content_format in P0_MATERIAL_SUFFIXES:
        status = (
            "web_link"
            if content_format in {"html", "htm"}
            and suffix not in {"html", "htm"}
            and resource.get("url_type") != "upload"
            else "download_hint"
        )
    elif content_format in {None, "web", "website", "url", "link"}:
        status = "web_link"
    else:
        status = "unsupported_format"
    return {
        "title": title or None,
        "content_format": content_format[:80] if content_format else None,
        "external_id": identity[:200] if identity else None,
        "url": url,
        "availability": status,
        "title_status": "provided" if normalized_material_title(title) else "needs_title",
    }


def published_at(package: dict[str, Any], resource: dict[str, Any]) -> datetime | None:
    value = text(resource.get("issued")) or text(package.get("issued"))
    if not value:
        extras = package.get("extras")
        if isinstance(extras, list):
            value = next(
                (
                    text(item.get("value"))
                    for item in extras
                    if isinstance(item, dict) and item.get("key") == "issued"
                ),
                None,
            )
    try:
        if value is not None and len(value) == 10:
            value = date.fromisoformat(value).isoformat() + "T00:00:00Z"
        return instant(value)
    except RunInputError, ValueError:
        return None


class MaterialRetrieval:
    def __init__(self, http: HTTPProvider | None = None) -> None:
        self.http = http or HTTPProvider()

    def search(
        self, config: Any, secret: Any, query: str, window: Any, limit: int, authorize: Any
    ) -> dict[str, Any]:
        lower, upper = instant(window["published_from"]), instant(window["published_until"])
        items: list[dict[str, Any]] = []
        diagnostics: Counter[str] = Counter()
        diagnostic_items: list[dict[str, Any]] = []
        offset, skipped_date, skipped_invalid = 0, 0, 0
        total = 0
        complete = True
        while offset < MAX_PACKAGES and len(items) < limit:
            params = {"q": query, "rows": PAGE_SIZE, "start": offset}
            for pacing_attempt in range(21):
                try:
                    current_secret = secret()
                    value = self.http.request(
                        config["base_url"],
                        CATALOG_SEARCH + "?" + urlencode(params),
                        "",
                        "source_ckan",
                        "",
                        None,
                        30,
                        lambda: authorize(current_secret),
                    )
                    break
                except ProviderFailure as exc:
                    if (
                        exc.code != "PROVIDER_RATE_LIMITED"
                        or exc.submitted is not False
                        or pacing_attempt == 20
                    ):
                        raise
                    sleep(3)
            total, packages = catalog_page(value, PAGE_SIZE)
            for package in packages:
                for resource in package["resources"]:
                    lead = resource_lead(resource) if isinstance(resource, dict) else None
                    if lead is None:
                        skipped_invalid += 1
                        continue
                    if lower or upper:
                        at = published_at(package, resource)
                        if at is None or (lower and at < lower) or (upper and at >= upper):
                            skipped_date += 1
                            continue
                    if lead["availability"] == "download_hint":
                        items.append(lead)
                        if len(items) == limit:
                            break
                    else:
                        diagnostics[lead["availability"]] += 1
                        if len(diagnostic_items) < MAX_DIAGNOSTIC_LEADS:
                            diagnostic_items.append(lead)
                if len(items) == limit:
                    break
            offset += len(packages)
            if offset >= total or not packages:
                complete = offset == total
                break
        return {
            "items": items,
            "limited": not complete or offset < total or len(items) == limit,
            "skipped_date": skipped_date,
            "skipped_invalid": skipped_invalid,
            "exhausted": offset == total == 0,
            "diagnostics": dict(diagnostics),
            "diagnostic_items": diagnostic_items,
        }
