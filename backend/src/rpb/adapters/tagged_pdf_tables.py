"""Read a conservative subset of native, explicitly scoped tagged PDF tables."""

import base64
import hashlib
import inspect
import json
import zlib
from typing import Any

from rpb.adapters.pdf_processing import isolated
from rpb.modules.knowledge.domain.table_grid import CellSpan, HeaderScope, TableGrid
from rpb.modules.knowledge.domain.table_manifest import TableManifest, freeze_manifest
from rpb.modules.knowledge.domain.table_review import table_candidates
from rpb.modules.knowledge.domain.table_structure import TableBlock, TableRegion

REVISION = "pdf-tagged-column-tables-v1"


def native_tables(path: str, text: str, pages: list[dict[str, int]]) -> dict[str, Any]:
    """Return ranges only when the native tags and the entire page text agree."""
    from collections import defaultdict

    import pdfplumber

    with pdfplumber.open(path) as pdf:
        if "StructTreeRoot" not in pdf.doc.catalog:
            return {"status": "untagged"}
        stack = [(node, False) for node in pdf.structure_tree]
        table_roles = {"Table", "TR", "TH", "TD", "THead", "TBody", "TFoot"}
        expected_tables = 0
        while stack:
            node, in_table = stack.pop()
            if node["type"] == "Table":
                if in_table:
                    raise ValueError("nested tagged table")
                in_table = True
                expected_tables += 1
            elif node["type"] in table_roles and not in_table:
                raise ValueError("table role without table")
            stack.extend((child, in_table) for child in node.get("children", []))
        if not expected_tables:
            return {"status": "no_native_table"}
        # A partially mapped PDF cannot establish a complete table inventory.
        if len(pdf.pages) != len(pages) or not pages:
            raise ValueError("incomplete page mapping")
        tables: list[dict[str, Any]] = []
        for number, (page, location) in enumerate(zip(pdf.pages, pages, strict=True), start=1):
            if location["page"] != number or page.rotation or page.annots:
                raise ValueError("unsupported page")
            page_text = text[location["start"] : location["end"]]
            offsets = [i for i, char in enumerate(page_text) if not char.isspace()]
            glyphs: dict[int, list[int]] = defaultdict(list)
            characters: list[str] = []
            for char in page.chars:
                literal = "".join(value for value in char["text"] if not value.isspace())
                if literal:
                    if type(char.get("mcid")) is not int:
                        raise ValueError("untagged page content")
                    glyphs[char["mcid"]].extend(
                        range(len(characters), len(characters) + len(literal))
                    )
                    characters.extend(literal)
            if characters != [page_text[i] for i in offsets]:
                raise ValueError("source reading order does not match canonical text")
            if not glyphs:
                continue
            seen: set[int] = set()
            page_tables = len(tables)
            other_content: set[int] = set()

            def span(node: dict[str, Any]) -> tuple[int, int]:
                ids = node.get("mcids", [])
                if (
                    len(ids) != 1
                    or ids[0] not in glyphs
                    or ids[0] in seen
                    or node.get("children")
                    or node.get("actual_text")
                    or node.get("alt_text")
                ):
                    raise ValueError("ambiguous marked content")
                seen.add(ids[0])
                positions = glyphs[ids[0]]
                if positions != list(range(positions[0], positions[-1] + 1)):
                    raise ValueError("non-contiguous marked content")
                return positions[0], positions[-1] + 1

            def source_range(start: int, end: int) -> list[int]:
                return [
                    location["start"] + offsets[start],
                    location["start"] + offsets[end - 1] + 1,
                ]

            def table(node: dict[str, Any]) -> None:
                caption, *rows = node.get("children", [])
                if (
                    node.get("mcids")
                    or node.get("attributes")
                    or caption["type"] != "Caption"
                    or len(rows) < 2
                    or any(r["type"] != "TR" or r.get("mcids") or r.get("attributes") for r in rows)
                ):
                    raise ValueError("unsupported tagged table layout")
                first, last = span(caption)
                caption_range = source_range(first, last)
                counts = {len(row.get("children", [])) for row in rows}
                if len(counts) != 1 or not 2 <= counts.pop() <= 1000:
                    raise ValueError("unverified column alignment")
                grid = []
                for index, row in enumerate(rows):
                    cells = []
                    for cell in row["children"]:
                        attrs = cell.get("attributes", {})
                        if (
                            cell["type"] != ("TH" if index == 0 else "TD")
                            or attrs.get("Scope") != ("Column" if index == 0 else None)
                            or set(attrs) - {"O", "Scope", "RowSpan", "ColSpan"}
                            or attrs.get("RowSpan", 1) != 1
                            or attrs.get("ColSpan", 1) != 1
                        ):
                            raise ValueError("cell role or span unresolved")
                        start, end = span(cell)
                        if start != last:
                            raise ValueError("non-contiguous table source")
                        cells.append(source_range(start, end))
                        last = end
                    grid.append(cells)
                tables.append({"caption": caption_range, "rows": grid})

            def visit(node: dict[str, Any]) -> None:
                kind = node["type"]
                if kind == "Table":
                    table(node)
                elif kind in {"Document", "Part", "Sect", "Div"}:
                    if node.get("mcids"):
                        raise ValueError("unexpected container text")
                    for child in node.get("children", []):
                        visit(child)
                elif kind in {"P", "H", "H1", "H2", "H3", "H4", "H5", "H6"}:
                    span(node)
                    other_content.update(node["mcids"])
                else:
                    raise ValueError("unsupported structure role")

            for node in page.structure_tree:
                visit(node)
            if seen != set(glyphs) or (len(tables) > page_tables and other_content):
                raise ValueError("incomplete native structure")
        if expected_tables != len(tables):
            raise ValueError("unmapped native table")
        return {"status": "complete", "tables": tables}


def inspect_tables(raw: bytes, text: str, pages: list[dict[str, int]]) -> dict[str, Any]:
    payload = base64.b64encode(zlib.compress(json.dumps([text, pages]).encode())).decode()
    script = (
        "import base64, json, resource, sys, zlib\n"
        "from pathlib import Path\n"
        "from typing import Any\n"
        "resource.setrlimit(resource.RLIMIT_CPU, (15, 15))\n"
        "resource.setrlimit(resource.RLIMIT_FSIZE, (2_000_000, 2_000_000))\n"
        + inspect.getsource(native_tables)
        + f"\ntext, pages = json.loads(zlib.decompress(base64.b64decode({payload!r})))\n"
        + "try:\n result = native_tables(sys.argv[1], text, pages)\n"
        + "except (ValueError, KeyError, IndexError, TypeError):\n result = {'status': 'pending'}\n"
        + "Path(sys.argv[2]).write_text(json.dumps(result))\n"
    )
    if len(script.encode()) <= 100_000:
        result = isolated(script, raw)
        if "status" in result:
            return result
    # Keep structural discovery independent of the canonical-text argument limit.
    probe = isolated(
        "import json, sys\n"
        "from pathlib import Path\n"
        "from pypdf import PdfReader\n"
        "reader = PdfReader(sys.argv[1])\n"
        "tagged = '/StructTreeRoot' in reader.trailer['/Root']\n"
        "Path(sys.argv[2]).write_text(json.dumps({'tagged': tagged}))\n",
        raw,
    )
    return {
        "status": "pending"
        if probe.get("tagged") is True or b"/StructTreeRoot" in raw
        else "unavailable",
    }


def resolve(
    raw: bytes, text: str, pages: list[dict[str, int]], revision: str
) -> TableManifest | None:
    return manifest_from_tags(raw, text, revision, inspect_tables(raw, text, pages))


def manifest_from_tags(
    raw: bytes, text: str, revision: str, inspection: dict[str, Any]
) -> TableManifest | None:
    result = inspection.get("tables")
    if not isinstance(result, list) or not 1 <= len(result) <= 2000:
        return None
    digest = hashlib.sha256(text.encode()).hexdigest()
    blocks = []
    for i, table in enumerate(result):
        identity = f"table:{i}"
        start, caption_end = table["caption"]
        regions = [TableRegion(f"{identity}:caption", "caption", start, caption_end, identity)]
        rows, cells, headers = [], [], []
        for index, row in enumerate(table["rows"]):
            row_id = f"{identity}:row:{index}"
            regions.append(
                TableRegion(
                    row_id, "header" if index == 0 else "row", row[0][0], row[-1][1], identity
                )
            )
            if index:
                rows.append(row_id)
            for column, (lower, upper) in enumerate(row):
                cell = f"{row_id}:cell:{column}"
                regions.append(TableRegion(cell, "cell", lower, upper, row_id))
                if index:
                    cells.append(CellSpan(cell, index - 1, column))
                else:
                    headers.append(HeaderScope(cell, 0, len(table["rows"]) - 1, column, column + 1))
        blocks.append(
            TableBlock(
                identity,
                start,
                table["rows"][-1][-1][1],
                digest,
                regions=tuple(regions),
                text_revision=revision,
                grid=TableGrid(tuple(rows), len(headers), tuple(cells), tuple(headers)),
            )
        )
    blocks.sort(key=lambda block: block.start)
    if any(
        not any(
            candidate["start"] <= block.start
            and not text[candidate["start"] : block.start].strip()
            and candidate["end"] <= block.regions[0].end
            for block in blocks
        )
        for candidate in table_candidates(text)
    ):
        return None
    manifest = TableManifest(
        hashlib.sha256(raw).hexdigest(), digest, revision, REVISION, tuple(blocks)
    )
    try:
        freeze_manifest(text, manifest)
    except ValueError:
        return None
    return manifest
