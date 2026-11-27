"""Read-only, expiring proof for the existing no-evidence continuation action."""

import hmac
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from rpb.modules.account_config.application.ports import AccountError


def signature(row: Any, expires: str) -> str:
    body = json.dumps(
        [
            "continue_without_evidence",
            str(row["owner_id"]),
            str(row["project_id"]),
            str(row["session_id"]),
            str(row["attempt_id"]),
            str(row["knowledge_version_id"]),
            row["payload"]["revision"],
            row["payload"]["retrieval_status"],
            expires,
        ]
    )
    return hmac.new(
        row["payload"]["confirmation_token"].encode(), body.encode(), "sha256"
    ).hexdigest()


def previews(row: Any) -> list[dict[str, Any]]:
    data = row["payload"]
    if row["status"] != "waiting_user" or data.get("retrieval_status") != "empty":
        return []
    expires = (datetime.now(UTC) + timedelta(minutes=10)).isoformat().replace("+00:00", "Z")
    token = expires + "." + signature(row, expires)
    return [
        {
            "confirmation_id": str(uuid5(NAMESPACE_URL, token)),
            "action": "continue_without_evidence",
            "target": {"type": "research_response_attempt", "id": str(row["attempt_id"])},
            "subject_revision": data["revision"],
            "impact_revision": data["revision"],
            "knowledge_version_id": str(row["knowledge_version_id"]),
            "candidate_revision": None,
            "risks": [
                {"id": "no_project_evidence", "message": "本次将生成不依据项目证据的普通回复。"}
            ],
            "expires_at": expires,
            "confirmation_token": token,
            "affected_items": [],
            "retained_items": [],
            "blocked_reasons": [],
        }
    ]


def verify(row: Any, body: dict[str, Any]) -> None:
    if row["status"] != "waiting_user" or row["payload"].get("retrieval_status") != "empty":
        raise AccountError("STATE_OPERATION_NOT_ALLOWED", 409)
    try:
        token = body["confirmation_token"]
        if not isinstance(token, str) or len(token) > 256:
            raise ValueError()
        expires, supplied = token.rsplit(".", 1)
        if datetime.fromisoformat(expires) <= datetime.now(UTC) or not hmac.compare_digest(
            signature(row, expires), supplied
        ):
            raise ValueError()
    except KeyError, ValueError, TypeError:
        raise AccountError("STATE_CONFIRMATION_STALE", 409) from None
    if body.get("acknowledged_risk_ids") != ["no_project_evidence"]:
        raise AccountError("VALIDATION_FIELD_INVALID", 422)
