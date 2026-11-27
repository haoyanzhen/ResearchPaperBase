"""Conservative candidate gate until verified layout can enter the build pipeline.

Caption detection is not a no-table proof. It never invents table boundaries,
trusts model-supplied structures, or treats failed detection as verified layout.
"""

import re
from typing import Any

CAPTION_REVISION = "caption-candidate-v1"
_CAPTION = re.compile(
    r"^[ \t]*(?:table[ \t]*(?:[A-Z]?\d+(?:\.\d+)*|[IVXLCDM]+)|表[ \t]*\d+(?:\.\d+)*)"
    r"(?=[:：.。 \t]|$)[^\r\n]*",
    re.IGNORECASE | re.MULTILINE,
)


class TableReviewRequired(ValueError):
    code = "STATE_OPERATION_NOT_ALLOWED"

    def __init__(self, assets: list[dict[str, Any]]) -> None:
        super().__init__("table structure requires verification before publication")
        self.table_structure_review = {
            "status": "pending",
            "detector_revision": CAPTION_REVISION,
            "assets": assets,
        }


def table_candidates(text: str) -> list[dict[str, Any]]:
    return [
        {"kind": "caption_candidate", "start": match.start(), "end": match.end()}
        for match in _CAPTION.finditer(text)
    ]


def require_no_unverified_tables(materials: list[dict[str, Any]]) -> None:
    """Check every selected/rebuilt source before any embedding or graph dispatch.

    Current processing only supplies text/page locators. There is deliberately
    no model/metadata flag which can bypass this gate as 'verified'. Future
    layout integration must validate source revisions and full table coverage.
    """
    pending = []
    for material in materials:
        candidates = table_candidates(material["text"])
        if candidates:
            pending.append(
                {
                    "asset_id": material["identity"]["project_paper_id"],
                    "text_revision_id": str(material["object"]["id"]),
                    "source_digest": material["object"]["sha256"],
                    "reason": "structure_not_verified",
                    "candidates": candidates,
                }
            )
    if pending:
        raise TableReviewRequired(pending)


def review_summary(review: Any) -> dict[str, Any] | None:
    """Expose counts only; source text and offsets stay in the protected audit."""
    if not review or review.get("status") != "pending":
        return None
    return {
        "status": "pending",
        "affected_asset_count": len(review["assets"]),
        "candidate_count": sum(len(asset["candidates"]) for asset in review["assets"]),
    }
