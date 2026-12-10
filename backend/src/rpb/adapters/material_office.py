"""Bounded, static text extraction from Word and PowerPoint material files."""

import io
import posixpath
import stat
from collections.abc import Iterator
from pathlib import PurePosixPath
from struct import unpack_from
from typing import Any
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

from rpb.adapters.material_office_legacy import (
    OfficeError,
    convert_legacy_office,
    validate_compound_office,
)
from rpb.adapters.material_office_word import extract_word, visible_office_nodes
from rpb.modules.construction.domain.material_identity import LEGACY_OFFICE_TYPES

CFB_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06")
OFFICE_FAILURES = {
    "corrupt_content": "Office 文件损坏或格式不符，无法提取正文。",
    "encrypted_content": "Office 文件受口令保护，请上传可读取的原件。",
    "no_usable_text": "Office 文件没有可提取的正文。",
    "parser_unavailable": "当前环境无法运行旧版 Office 隔离转换器。",
    "safety_limit": "Office 文件超出静态解析资源限制或含有不安全的结构。",
}
MAX_PARTS = 2_000
MAX_EXPANDED = 128 * 1024 * 1024
MAX_XML = 4 * 1024 * 1024
MAX_TEXT = 200_000
MAX_CENTRAL_DIRECTORY = 1024 * 1024
OPEN_XML = "http://schemas.openxmlformats.org"
STRICT_XML = "http://purl.oclc.org/ooxml"
WORD_NAMESPACES = (OPEN_XML + "/wordprocessingml/2006/main", STRICT_XML + "/wordprocessingml/main")
PRESENTATION_NAMESPACES = (
    OPEN_XML + "/presentationml/2006/main",
    STRICT_XML + "/presentationml/main",
)
DRAWING_NAMESPACES = (OPEN_XML + "/drawingml/2006/main", STRICT_XML + "/drawingml/main")
RELATIONSHIP_NAMESPACES = (
    OPEN_XML + "/officeDocument/2006/relationships",
    STRICT_XML + "/officeDocument/relationships",
)
PACKAGE_RELATIONSHIPS = "{" + OPEN_XML + "/package/2006/relationships}"
PACKAGE_CONTENT_TYPES = "{" + OPEN_XML + "/package/2006/content-types}"
OFFICE_PARTS = {
    "docx": (
        "word/document.xml",
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml",
    ),
    "pptx": (
        "ppt/presentation.xml",
        "application/vnd.openxmlformats-officedocument.presentationml.presentation.main+xml",
    ),
}


def office_signature(raw: bytes, content_format: str) -> bool:
    if content_format in LEGACY_OFFICE_TYPES:
        return raw.startswith(CFB_SIGNATURE)
    return raw.startswith(ZIP_SIGNATURES) or (
        raw.startswith(CFB_SIGNATURE) and "EncryptedPackage".encode("utf-16le") in raw
    )


class _NoDoctype(ET.TreeBuilder):
    def __init__(self) -> None:
        super().__init__()
        self.depth = 0
        self.elements = 0

    def start(self, tag: str, attrs: dict[str, str]) -> ET.Element:
        self.depth += 1
        self.elements += 1
        if self.depth > 128 or self.elements > 100_000:
            raise OfficeError("safety_limit")
        return super().start(tag, attrs)

    def end(self, tag: str) -> ET.Element:
        self.depth -= 1
        return super().end(tag)

    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise OfficeError("safety_limit")


def _validate_zip_footer(raw: bytes) -> None:
    # Bound the directory before ZipFile constructs an object for each entry.
    footer = raw.rfind(b"PK\x05\x06", max(0, len(raw) - 65_557))
    if footer < 0 or len(raw) - footer < 22:
        raise OfficeError("corrupt_content")
    if footer >= 20 and raw[footer - 20 : footer - 16] == b"PK\x06\x07":
        raise OfficeError("safety_limit")
    disk, central_disk, disk_count, count, size = unpack_from("<HHHHI", raw, footer + 4)
    if disk or central_disk or disk_count != count:
        raise OfficeError("corrupt_content")
    if count > MAX_PARTS or size > MAX_CENTRAL_DIRECTORY:
        raise OfficeError("safety_limit")


def _validated_package(package: ZipFile) -> None:
    entries = package.infolist()
    if len(entries) > MAX_PARTS or sum(entry.file_size for entry in entries) > MAX_EXPANDED:
        raise OfficeError("safety_limit")
    names: set[str] = set()
    for entry in entries:
        path = PurePosixPath(entry.filename)
        name = entry.filename.casefold().rstrip("/")
        if (
            entry.orig_filename != entry.filename
            or not name
            or name in names
            or path.is_absolute()
            or ".." in path.parts
            or "\\" in entry.filename
            or ":" in entry.filename
            or stat.S_ISLNK(entry.external_attr >> 16)
        ):
            raise OfficeError("safety_limit")
        if entry.flag_bits & 1:
            raise OfficeError("encrypted_content")
        names.add(name)


def _xml(package: ZipFile, name: str) -> ET.Element:
    info = package.getinfo(name)
    if info.file_size > MAX_XML:
        raise OfficeError("safety_limit")
    with package.open(info) as stream:
        root = ET.fromstring(stream.read(MAX_XML + 1), parser=ET.XMLParser(target=_NoDoctype()))
    return root


def _namespace(element: ET.Element, allowed: tuple[str, ...], kind: str) -> str:
    namespace, separator, local = element.tag.removeprefix("{").partition("}")
    if not separator or namespace not in allowed or local != kind:
        raise OfficeError("corrupt_content")
    return "{" + namespace + "}"


def _paragraph_text(paragraph: ET.Element, namespace: str, *, word: bool) -> str:
    text = namespace + "t"
    controls = {namespace + "br": "\n"}
    if word:
        controls[namespace + "tab"] = "\t"
    # Nested text boxes have their own paragraphs. Do not copy them twice.
    parts = []
    for node in visible_office_nodes(paragraph, namespace, inside_paragraph=True):
        if node.tag == text:
            parts.append(node.text or "")
        elif node.tag in controls:
            parts.append(controls[node.tag])
    return "".join(parts)


def _slide_parts(package: ZipFile, presentation: ET.Element) -> Iterator[tuple[int, ET.Element]]:
    namespace = _namespace(presentation, PRESENTATION_NAMESPACES, "presentation")
    ids = presentation.find(namespace + "sldIdLst")
    if ids is None:
        return
    rels = _xml(package, "ppt/_rels/presentation.xml.rels")
    targets = {}
    slide_types = {prefix + "/slide" for prefix in RELATIONSHIP_NAMESPACES}
    for rel in rels.findall(PACKAGE_RELATIONSHIPS + "Relationship"):
        if rel.get("TargetMode", "Internal") != "Internal" or rel.get("Type") not in slide_types:
            continue
        relation_id = rel.attrib["Id"]
        if relation_id in targets:
            raise OfficeError("corrupt_content")
        targets[relation_id] = rel.attrib["Target"]
    if len(ids) > MAX_PARTS:
        raise OfficeError("safety_limit")
    seen_parts: set[str] = set()
    for number, slide in enumerate(ids.findall(namespace + "sldId"), 1):
        identity = next(
            (
                v
                for k, v in slide.attrib.items()
                if k in {"{" + ns + "}id" for ns in RELATIONSHIP_NAMESPACES}
            ),
            None,
        )
        if identity is None:
            raise OfficeError("corrupt_content")
        target = targets[identity]
        path = target[1:] if target.startswith("/") else posixpath.join("ppt", target)
        part = posixpath.normpath(path)
        if not part.startswith("ppt/slides/") or "\\" in path or part in seen_parts:
            raise OfficeError("corrupt_content")
        seen_parts.add(part)
        yield number, _xml(package, part)


def _slides(
    package: ZipFile, presentation: ET.Element
) -> Iterator[tuple[int | None, Iterator[str]]]:
    for number, root in _slide_parts(package, presentation):
        namespace = _namespace(root, PRESENTATION_NAMESPACES, "sld")
        shapes = root.find(f"{namespace}cSld/{namespace}spTree")
        if shapes is None:
            raise OfficeError("corrupt_content")
        drawing = "{" + DRAWING_NAMESPACES[PRESENTATION_NAMESPACES.index(namespace[1:-1])] + "}"
        yield (
            number,
            (
                value
                for p in shapes.iter(drawing + "p")
                if (value := _paragraph_text(p, drawing, word=False)).strip()
            ),
        )


def _join_text(
    sections: Iterator[tuple[int | None, Iterator[str]]],
) -> tuple[str, list[dict[str, int | None]]]:
    text: list[str] = []
    segments = []
    offset = 0
    for number, lines in sections:
        start = offset
        for line in lines:
            offset += len(line) + 1
            if offset > MAX_TEXT:
                raise OfficeError("safety_limit")
            text.extend((line, "\n"))
        if start < offset:
            segments.append({"start_offset": start, "end_offset": offset, "page": number})
    if not segments:
        raise OfficeError("no_usable_text")
    return "".join(text), segments


def _extract_package(raw: bytes, content_format: str) -> dict[str, Any]:
    name, expected_type = OFFICE_PARTS[content_format]
    _validate_zip_footer(raw)
    with ZipFile(io.BytesIO(raw)) as package:
        _validated_package(package)
        types = _xml(package, "[Content_Types].xml")
        if not any(
            part.get("PartName") == "/" + name and part.get("ContentType") == expected_type
            for part in types.findall(PACKAGE_CONTENT_TYPES + "Override")
        ):
            raise OfficeError("corrupt_content")
        main = _xml(package, name)
        if content_format == "pptx":
            text, segments = _join_text(_slides(package, main))
            return dict(reason=None, text=text, segments=segments)
        namespace = _namespace(main, WORD_NAMESPACES, "document")
        body = main.find(namespace + "body")
        if body is None:
            raise OfficeError("corrupt_content")
        text, layout = extract_word(
            body, namespace, lambda p: _paragraph_text(p, namespace, word=True)
        )
        return dict(
            reason=None,
            text=text,
            segments=[dict(start_offset=0, end_offset=len(text), page=None)],
            word_layout=layout,
        )


def extract_office_material(raw: bytes, content_format: str) -> dict[str, Any]:
    try:
        if raw.startswith(CFB_SIGNATURE):
            validate_compound_office(raw, content_format)
        if content_format in LEGACY_OFFICE_TYPES:
            raw = convert_legacy_office(raw, content_format)
            content_format += "x"
        return _extract_package(raw, content_format)
    except OfficeError as error:
        return dict(reason=str(error), text=None, segments=[])
    except (
        BadZipFile,
        ET.ParseError,
        KeyError,
        OSError,
        RuntimeError,
        ValueError,
        NotImplementedError,
    ):
        return dict(reason="corrupt_content", text=None, segments=[])
