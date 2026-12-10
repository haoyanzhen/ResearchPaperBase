"""Resolve explicit paper sources and extract upload metadata without sending the PDF away."""

import os
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit

from rpb.adapters.llm_provider import HTTPProvider, ProviderFailure
from rpb.adapters.paper_retrieval import PaperRetrieval
from rpb.adapters.pdf_processing import PDFProvider, isolated
from rpb.modules.account_config.application.ports import AccountError
from rpb.modules.construction.domain.paper_identity import normalized_paper_title
from rpb.modules.construction.domain.runs import RunInputError

DOI = re.compile(r"10\.\d{4,9}/[^\s<>\"?#]+", re.IGNORECASE)
ARXIV = re.compile(r"(?:\d{4}\.\d{4,5}|[a-z.-]+/\d{7})(?:v[1-9]\d*)?", re.IGNORECASE)
PAPER_FIELDS = ("title", "authors", "year", "abstract", "doi", "arxiv_id", "url")

METADATA_SCRIPT = """
import json, resource, sys
from pathlib import Path
from pypdf import PdfReader

resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
resource.setrlimit(resource.RLIMIT_FSIZE, (2000000, 2000000))
result = {"reason": "corrupt_content"}
try:
    reader = PdfReader(sys.argv[1], strict=True)
    if reader.is_encrypted:
        result = {"reason": "encrypted_content"}
    elif len(reader.pages) > 2000:
        result = {"reason": "safety_limit"}
    else:
        info = reader.metadata
        pages = []
        for page in reader.pages[:3]:
            try:
                pages.append((page.extract_text() or "")[:8000])
            except Exception:
                continue
        result = {"reason": None, "title": str(info.title or "")[:500] if info else "",
                  "author": str(info.author or "")[:500] if info else "",
                  "subject": str(info.subject or "")[:4000] if info else "",
                  "first_pages": "\\n".join(pages)}
except (MemoryError, OverflowError):
    result = {"reason": "safety_limit"}
except Exception:
    pass
Path(sys.argv[2]).write_text(json.dumps(result))
"""


def web_url(value: Any) -> str | None:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 8192
        or any(char.isspace() or ord(char) < 32 or char in "\\\x7f" for char in value)
    ):
        return None
    try:
        url = urlsplit(value)
        if (
            url.scheme in {"http", "https"}
            and url.hostname
            and not (url.username or url.password or "@" in url.netloc or url.fragment)
            and url.port in {None, 80, 443}
        ):
            return value
    except ValueError:
        pass
    return None


def normalize_source(data: Any) -> tuple[str, str]:
    if not isinstance(data, dict) or set(data) != {"type", "value"}:
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
    kind, value = data["type"], data["value"]
    if isinstance(value, str):
        value = value.strip()
        if kind == "doi":
            value = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", value, flags=re.I)
            if len(value) <= 500 and DOI.fullmatch(value):
                return kind, value.lower()
        if kind == "arxiv_id":
            value = re.sub(r"^arxiv:\s*", "", value, flags=re.I)
            if len(value) <= 100 and ARXIV.fullmatch(value):
                return kind, value.lower()
        if kind == "url" and web_url(value):
            return kind, value
    raise AccountError("VALIDATION_FIELD_INVALID", 422)


def clean(value: Any, limit: int) -> str | None:
    if isinstance(value, str):
        return value.replace("\x00", "").strip()[:limit] or None
    return None


def metadata(value: dict[str, Any]) -> dict[str, Any]:
    output: dict[str, Any] = {
        field: clean(value.get(field), 500) for field in ("title", "doi", "arxiv_id")
    }
    output["abstract"] = clean(value.get("abstract"), 20000)
    output["url"] = web_url(value.get("url"))
    year = value.get("year")
    output["year"] = year if type(year) is int and 1 <= year <= 9999 else None
    authors = value.get("authors")
    output["authors"] = (
        [author for name in authors[:100] if (author := clean(name, 500))]
        if isinstance(authors, list)
        else []
    )
    return output


def file_metadata(raw: bytes, filename: str) -> tuple[dict[str, Any], str | None]:
    result = isolated(METADATA_SCRIPT, raw, runner=os.environ.get("RPB_PDF_RUNNER", "auto"))
    if result.get("reason"):
        return metadata({}), result["reason"]
    pages = result.get("first_pages") or ""
    lines = [line.strip() for line in pages.splitlines() if line.strip()]
    title_line = next(
        (line for line in lines[:4] if 12 <= len(line) <= 300 and len(line.split()) >= 3), None
    )
    hints = " ".join((pages, result.get("subject") or "", filename))
    doi = DOI.search(hints)
    arxiv = re.search(r"arxiv:\s*(" + ARXIV.pattern + ")", hints, re.I)
    abstract = re.search(
        r"^abstract[. :—–-]*(?:\n|[ \t]+)(.+?)"
        r"(?=^\s*(?:keywords|index terms|(?:1\.?\s+)?introduction)\b)",
        pages,
        flags=re.I | re.M | re.S,
    )
    return metadata(
        {
            "title": result.get("title") or title_line,
            "abstract": abstract.group(1) if abstract else None,
            "authors": [result.get("author")],
            "doi": doi.group().rstrip(".,;:)").lower() if doi else None,
            "arxiv_id": arxiv.group(1).lower() if arxiv else None,
        }
    ), None


class TextContent(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


class CitationTags(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: dict[str, list[str]] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        name, value = attributes.get("name"), attributes.get("content")
        if tag == "meta" and name and name.lower().startswith("citation_") and value:
            self.tags.setdefault(name.lower(), []).append(value)

    def first(self, name: str) -> str | None:
        return next(iter(self.tags.get("citation_" + name, ())), None)


class PaperSupplementMetadata:
    def __init__(self, http: HTTPProvider | None = None) -> None:
        self.http = http or HTTPProvider()

    def resolve(self, kind: str, value: str, authorize: Any) -> dict[str, Any]:
        if kind == "doi":
            landing_url = "https://doi.org/" + quote(value, safe="/")
            try:
                row = self.http.request(
                    "https://api.crossref.org",
                    "/works/" + quote(value, safe="/"),
                    "",
                    "paper_metadata",
                    "",
                    None,
                    15,
                    authorize,
                )["message"]
                if row["DOI"].lower() != value:
                    return metadata({"doi": value, "url": landing_url})
                date = row.get("published", {}).get("date-parts", [[None]])[0]
                parser = TextContent()
                parser.feed(row.get("abstract") or "")
                pdf = next(
                    (
                        link.get("URL")
                        for link in row.get("link", [])
                        if link.get("content-type") == "application/pdf"
                        and web_url(link.get("URL"))
                    ),
                    None,
                )
                return metadata(
                    {
                        "doi": value,
                        "url": pdf or landing_url,
                        "title": next(iter(row.get("title", [])), None),
                        "authors": [
                            " ".join(
                                part for part in (author.get("given"), author.get("family")) if part
                            )
                            for author in row.get("author", [])
                        ],
                        "year": date[0] if date else None,
                        "abstract": " ".join(parser.parts),
                    }
                )
            except ProviderFailure, KeyError, TypeError, AttributeError, IndexError, ValueError:
                return metadata({"doi": value, "url": landing_url})

        if kind == "arxiv_id":
            landing_url = "https://arxiv.org/abs/" + value
            try:
                response = self.http.request(
                    "https://export.arxiv.org/api",
                    "/query?" + urlencode({"id_list": value, "max_results": 1}),
                    "",
                    "source_arxiv",
                    "",
                    None,
                    15,
                    authorize,
                    response_format="xml",
                )
                candidates, _, _, _ = PaperRetrieval(self.http).normalize("arxiv", response)
                for row in candidates:
                    found = row["arxiv_id"].lower()
                    if found == value or re.sub(r"v\d+$", "", found) == value:
                        return metadata({**row, "url": landing_url})
            except ProviderFailure, KeyError, TypeError, AttributeError, ValueError, SyntaxError:
                pass
            return metadata({"arxiv_id": value, "url": landing_url})

        url = urlsplit(value)
        if url.hostname in {"doi.org", "dx.doi.org"} and DOI.fullmatch(unquote(url.path[1:])):
            return self.resolve("doi", unquote(url.path[1:]).lower(), authorize)
        if url.hostname in {"arxiv.org", "www.arxiv.org"}:
            match = re.fullmatch(r"/(?:abs|pdf)/(.+?)(?:\.pdf)?", url.path)
            if match and ARXIV.fullmatch(match[1]):
                return self.resolve("arxiv_id", match[1].lower(), authorize)

        original = value
        try:
            for _ in range(4):
                if not web_url(value):
                    break
                url = urlsplit(value)
                if url.path.lower().endswith(".pdf"):
                    raw = PDFProvider(self.http).download(value, authorize)
                    if raw.startswith(b"%PDF-"):
                        draft, _ = file_metadata(raw, url.path.rsplit("/", 1)[-1])
                        return {**draft, "url": value}
                    return metadata({"url": original})
                result = self.http.request(
                    url.scheme + "://" + url.netloc,
                    (url.path or "/") + ("?" + url.query if url.query else ""),
                    "",
                    "paper_metadata",
                    "",
                    None,
                    15,
                    authorize,
                    response_format="citation_html",
                )
                if isinstance(result, dict):
                    value = urljoin(value, result["redirect"])
                    continue
                page = CitationTags()
                page.feed(result.decode("utf-8", errors="replace"))
                doi = page.first("doi")
                known = (
                    self.resolve("doi", doi.lower(), authorize)
                    if doi and DOI.fullmatch(doi)
                    else {}
                )
                date = page.first("publication_date") or page.first("date") or ""
                pdf = page.first("pdf_url")
                page_draft = metadata(
                    {
                        "title": page.first("title"),
                        "authors": page.tags.get("citation_author"),
                        "abstract": page.first("abstract"),
                        "year": int(date[:4])
                        if date[:4].isascii() and date[:4].isdigit()
                        else None,
                        "doi": doi if doi and DOI.fullmatch(doi) else None,
                        "url": (web_url(urljoin(value, pdf)) if pdf else None) or original,
                    }
                )
                if not known.get("title"):
                    return page_draft
                doi_url = "https://doi.org/" + quote(known["doi"], safe="/")
                if not page_draft["title"]:
                    return {**known, "_evidence_url": doi_url}
                try:
                    agree = normalized_paper_title(page_draft["title"]) == normalized_paper_title(
                        known["title"]
                    )
                except RunInputError:
                    agree = False
                if not agree:
                    return {
                        **page_draft,
                        "doi": None,
                        "_alternative": {**known, "_evidence_url": doi_url},
                    }
                if not pdf:
                    return {**known, "_evidence_url": doi_url}
                return page_draft
        except ProviderFailure, KeyError, TypeError, ValueError:
            pass
        return metadata({"url": original})
