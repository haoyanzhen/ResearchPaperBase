"""Static Office extraction, document order and failure boundaries."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from rpb.adapters import material_office as office
from rpb.adapters import material_office_legacy as legacy
from rpb.adapters.material_text import validate_material_upload
from rpb.modules.account_config.application.ports import AccountError


def package(content_format, main, extra=None):
    name, media = office.OFFICE_PARTS[content_format]
    content_types = (
        f'<Types xmlns="{office.OPEN_XML}/package/2006/content-types">'
        f'<Override PartName="/{name}" ContentType="{media}"/></Types>'
    )
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr(name, main)
        for key, value in (extra or {}).items():
            archive.writestr(key, value)
    return stream.getvalue()


def docx(body, **kwargs):
    namespace = office.WORD_NAMESPACES[0]
    return package(
        "docx",
        f'<w:document xmlns:w="{namespace}"><w:body>{body}</w:body></w:document>',
        **kwargs,
    )


def pptx(*slides, target=None, extras=None):
    namespace = office.PRESENTATION_NAMESPACES[0]
    relationship = office.RELATIONSHIP_NAMESPACES[0]
    ids, rels, parts = [], [], {}
    for index, text in enumerate(slides, 1):
        ids.append(f'<p:sldId id="{255 + index}" r:id="rId{index}"/>')
        # Display order is deliberately the reverse of the part names.
        part = f"slides/slide{len(slides) + 1 - index}.xml"
        rels.append(
            f'<Relationship Id="rId{index}" Type="{relationship}/slide" '
            f'Target="{target if target and index == 1 else part}"/>'
        )
        parts["ppt/" + part] = (
            f'<p:sld xmlns:p="{namespace}" xmlns:a="{office.DRAWING_NAMESPACES[0]}">'
            "<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r>"
            f"<a:t>{text}</a:t></a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
        )
    parts["ppt/_rels/presentation.xml.rels"] = (
        f'<Relationships xmlns="{office.OPEN_XML}/package/2006/relationships">'
        + "".join(rels)
        + "</Relationships>"
    )
    parts.update(extras or {})
    return package(
        "pptx",
        f'<p:presentation xmlns:p="{namespace}" xmlns:r="{relationship}"><p:sldIdLst>'
        + "".join(ids)
        + "</p:sldIdLst></p:presentation>",
        parts,
    )


def test_word_static_body_and_table_order():
    raw = docx(
        "<w:p><w:r><w:t>Body</w:t></w:r><w:del><w:r><w:t>Old draft</w:t></w:r></w:del>"
        "<w:r><w:tab/><w:t>paragraph</w:t></w:r></w:p>"
        "<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Table cell</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        "<w:p><w:r><w:t>After table</w:t></w:r><w:instrText>INCLUDETEXT secret</w:instrText></w:p>",
        extra={
            "word/embeddings/oleObject1.bin": b"unrelated embedded content",
            "word/vbaProject.bin": b"unrelated macro payload",
            "word/comments.xml": "<comments>Private note</comments>",
        },
    )
    result = office.extract_office_material(raw, "docx")
    text = "Body\tparagraph\nTable cell\nAfter table\n"
    assert result.pop("word_layout") == {"complete": False, "tables": []}
    assert result == {
        "reason": None,
        "text": text,
        "segments": [{"start_offset": 0, "end_offset": len(text), "page": None}],
    }


def test_powerpoint_uses_slide_order_and_keeps_blank_page_gaps():
    result = office.extract_office_material(
        pptx(
            "Slide one",
            "",
            "Slide three",
            extras={
                "ppt/media/image1.png": b"irrelevant media",
                "ppt/notesSlides/notesSlide1.xml": "<notes>Private note</notes>",
            },
        ),
        "pptx",
    )
    assert result == {
        "reason": None,
        "text": "Slide one\nSlide three\n",
        "segments": [
            {"start_offset": 0, "end_offset": 10, "page": 1},
            {"start_offset": 10, "end_offset": 22, "page": 3},
        ],
    }


@pytest.mark.parametrize(
    ("fmt", "raw", "reason"),
    [
        ("docx", b"PK\x03\x04bad", "corrupt_content"),
        ("docx", docx(""), "no_usable_text"),
        ("pptx", pptx(""), "no_usable_text"),
        ("pptx", pptx("one", target="../../outside.xml"), "corrupt_content"),
        ("pptx", pptx("one", "two", target="slides/./slide1.xml"), "corrupt_content"),
        ("docx", docx("", extra={"../outside.xml": "ignored"}), "safety_limit"),
        ("pptx", pptx("sample", extras={"ppt\\media\\image": "ignored"}), "safety_limit"),
        ("pptx", docx("<w:p/>"), "corrupt_content"),
        (
            "docx",
            package(
                "docx",
                (
                    '<!DOCTYPE w:document [<!ENTITY local SYSTEM "file:///etc/hosts">]>'
                    f'<w:document xmlns:w="{office.WORD_NAMESPACES[0]}">&local;</w:document>'
                ).encode("utf-16"),
            ),
            "safety_limit",
        ),
        ("docx", office.CFB_SIGNATURE + "EncryptedPackage".encode("utf-16le"), "corrupt_content"),
    ],
)
def test_office_failure_is_diagnostic_without_partial_text(fmt, raw, reason):
    assert office.extract_office_material(raw, fmt) == dict(reason=reason, text=None, segments=[])


def test_office_compressed_budget_is_applied_to_unreferenced_parts(monkeypatch):
    raw = docx("<w:p/>", extra={"word/media/image1": b"A" * 2000})
    monkeypatch.setattr(office, "MAX_EXPANDED", 800)
    assert office.extract_office_material(raw, "docx")["reason"] == "safety_limit"


def test_native_word_table_seals_exact_rows_cells_and_only_local_captions():
    raw = docx(
        "<w:p><w:r><w:t>Table 1. Recorded values</w:t></w:r></w:p>"
        "<w:tbl><w:tblGrid><w:gridCol/><w:gridCol/></w:tblGrid>"
        "<w:tr><w:tc><w:p><w:r><w:t>Zone A</w:t></w:r></w:p></w:tc>"
        "<w:tc><w:p><w:r><w:t>42</w:t></w:r></w:p></w:tc></w:tr></w:tbl>"
        "<w:p><w:r><w:t>End of record</w:t></w:r></w:p>"
    )
    result = office.extract_office_material(raw, "docx")
    layout = result["word_layout"]
    assert layout["complete"]
    (table,) = layout["tables"]
    assert table["column_count"] == 2
    assert result["text"][table["start"] : table["end"]] == "Table 1. Recorded values\nZone A\n42\n"
    assert [c["column"] for c in table["cells"]] == [0, 1]
    region = [r for r in table["regions"] if r["kind"] == "cell"]
    assert [result["text"][r["start"] : r["end"]] for r in region] == ["Zone A\n", "42\n"]
    ambiguous = office.extract_office_material(
        docx("<w:p><w:r><w:t>Table 2 remains unverified</w:t></w:r></w:p>"),
        "docx",
    )
    assert ambiguous["word_layout"] == {"complete": False, "tables": []}


@pytest.mark.parametrize(
    ("repetitions", "hidden", "linked"),
    [(1, None, True), (2, None, False), (1, "del", False), (1, "moveFrom", False)],
)
def test_word_table_note_requires_a_unique_pair_of_visible_superscript_marks(
    repetitions, hidden, linked
):
    marker = '<w:r><w:rPr><w:vertAlign w:val="superscript"/></w:rPr><w:t>1</w:t></w:r>'
    anchor = marker * repetitions
    if hidden is not None:
        anchor = f"<w:{hidden}>{anchor}</w:{hidden}>"
    raw = docx(
        "<w:p><w:r><w:t>Table 1. Recorded values</w:t></w:r>"
        + anchor
        + "</w:p><w:tbl><w:tblGrid><w:gridCol/></w:tblGrid><w:tr><w:tc>"
        "<w:p><w:r><w:t>42</w:t></w:r></w:p></w:tc></w:tr></w:tbl><w:p>"
        + marker
        + "<w:r><w:t>Recheck on weekdays</w:t></w:r></w:p>"
    )
    result = office.extract_office_material(raw, "docx")
    (table,) = result["word_layout"]["tables"]
    assert any(region["kind"] == "note" for region in table["regions"]) == linked


@pytest.mark.parametrize("fmt", ["doc", "ppt"])
def test_legacy_without_converter_is_rejected(fmt, monkeypatch):
    monkeypatch.setattr(office, "validate_compound_office", lambda *_: None)
    monkeypatch.setattr(legacy.sys, "platform", "linux")
    assert office.extract_office_material(office.CFB_SIGNATURE, fmt) == {
        "reason": "parser_unavailable",
        "text": None,
        "segments": [],
    }


@pytest.mark.parametrize("fmt", ["doc", "docx", "ppt", "pptx"])
def test_office_upload_keeps_signature_and_paper_boundaries(fmt):
    raw = office.CFB_SIGNATURE if fmt in {"doc", "ppt"} else pptx("text")
    validate_material_upload("material", "Source." + fmt.upper(), raw)
    for kind, content in (("paper", raw), ("material", b"pretend text")):
        with pytest.raises(AccountError) as error:
            validate_material_upload(kind, "source." + fmt, content)
        assert error.value.status == 415
