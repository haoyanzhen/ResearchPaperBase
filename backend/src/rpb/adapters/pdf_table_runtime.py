"""Run the candidate-only table source in the existing PDF sandbox.

No model proposals or caller-supplied 'verified' flags cross the build gate.
This produces pending diagnostics only; it is not a publication permit.
"""

import base64
import hashlib
import inspect
import json
import zlib
from typing import Any

from rpb.adapters import pdf_table_inventory, pdf_table_source
from rpb.adapters.pdf_processing import isolated
from rpb.modules.knowledge.domain import (
    layout_mapping,
    numeric_table_rows,
    table_header_proposals,
    table_review,
)


def source_script(context: dict[str, Any]) -> str:
    packed = base64.b64encode(zlib.compress(json.dumps(context).encode())).decode()
    source = inspect.getsource(pdf_table_source)
    source = "\n".join(line for line in source.splitlines() if not line.startswith("from rpb."))
    script = (
        "import resource, sys, json, base64, zlib\n"
        "from pathlib import Path\nfrom typing import Any\n"
        "resource.setrlimit(resource.RLIMIT_CPU, (15, 15))\n"
        "resource.setrlimit(resource.RLIMIT_FSIZE, (2_000_000, 2_000_000))\n"
        + inspect.getsource(pdf_table_inventory)
        + "\n"
        + inspect.getsource(layout_mapping)
        + "\n"
        + inspect.getsource(numeric_table_rows)
        + "\n"
        + (
            f"_CAPTION = re.compile({table_review._CAPTION.pattern!r}, "
            f"{int(table_review._CAPTION.flags)})\n"
        )
        + inspect.getsource(table_review.table_candidates)
        + "\n"
        + inspect.getsource(table_header_proposals)
        + "\n"
        + source
        + "\n"
        + f"context = json.loads(zlib.decompress(base64.b64decode({packed!r})))\n"
        + "try:\n"
        + " result = inspect_pdf_tables(Path(sys.argv[1]).read_bytes(), **context)\n"
        + "except Exception as exc:\n"
        + (
            ' result = {"status":"pending", "publication_allowed":False, '
            '"reason":"layout_source_failed", "error_type":type(exc).__name__}\n'
        )
        + (
            "Path(sys.argv[2]).write_text(json.dumps(result, "
            'ensure_ascii=False, separators=(",", ":")))\n'
        )
    )
    # Keep below the per-argument OS limit; reject, never truncate source context.
    if len(script.encode()) > 100_000:
        raise ValueError("layout sandbox input exceeds command budget")
    return script


def inspect_isolated_tables(
    raw: bytes, text: str, pages: list[dict[str, Any]], *, text_revision: str
) -> dict[str, Any]:
    failure = {
        "status": "pending",
        "publication_allowed": False,
        "reason": "layout_source_unavailable",
    }
    if len(raw) > 52_428_800 or len(text) > 200_000 or len(pages) > 2000:
        return {**failure, "reason": "layout_source_input_limit"}
    context = dict(
        text=text,
        pages=pages,
        text_revision=text_revision,
        expected_pdf_digest=hashlib.sha256(raw).hexdigest(),
        expected_text_digest=hashlib.sha256(text.encode()).hexdigest(),
    )
    try:
        script = source_script(context)
        result = isolated(script, raw)
    except OSError, ValueError:
        return failure
    if not isinstance(result, dict) or result.get("publication_allowed") is not False:
        return failure
    if result.get("reason") == "layout_source_failed":
        return {
            "status": "pending",
            "publication_allowed": False,
            "reason": "layout_source_failed",
            "error_type": str(result.get("error_type", "unknown"))[:100],
        }
    if (
        result.get("pdf_digest") != context["expected_pdf_digest"]
        or result.get("text_digest") != context["expected_text_digest"]
        or result.get("text_revision") != text_revision
        or result.get("source_pages") != pages
        or result.get("revision") != pdf_table_source.REVISION
        or result.get("status") not in {"pending", "no_candidate_not_verified"}
        or not isinstance(result.get("layout_candidates"), list)
        or len(result["layout_candidates"]) > 2000
        or any(
            not isinstance(c, dict) or c.get("status") != "pending"
            for c in result["layout_candidates"]
        )
    ):
        return failure
    return result
