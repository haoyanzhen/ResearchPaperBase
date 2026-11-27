from copy import deepcopy
from uuid import uuid4

import pytest

from rpb.adapters.review_protection import confirmation, pending_chapter, verify, write_content
from rpb.modules.account_config.application.ports import AccountError


def test_waiting_chapter_retains_identity_until_actual_content_write():
    identity = str(uuid4())
    chapter = pending_chapter({"id": identity, "title": "Observations", "required": True})
    assert chapter["id"] == identity and chapter["revision"]
    assert chapter["trace"] is None and chapter["content"] is None and chapter["evidence"] == []
    waiting_revision = chapter["revision"]
    write_content(chapter, "Initial draft", None, "Review.GenerateChapter", "2026-11-27T00:00:00Z")
    assert chapter["id"] == identity and chapter["revision"] != waiting_revision
    assert (
        chapter["trace"]["content_revision"]
        == chapter["content"]["revision"]
        == chapter["revision"]
    )
    assert (
        chapter["content"]["content_state"] == "agent_draft"
        and chapter["trace"]["actor_id"] is None
    )


def test_human_chapter_replacement_binds_exact_inputs_before_any_write():
    chapter = pending_chapter({"id": str(uuid4()), "title": "Observations", "required": True})
    owner = uuid4()
    version = str(uuid4())
    run = {"id": uuid4(), "project_id": uuid4(), "data": {"secret": "independent-test-key"}}
    write_content(
        chapter, "An author's exact text\n", owner, "Review.EditChapter", "2026-11-27T00:00:00Z"
    )
    before = deepcopy(chapter)
    selection = {"model_selection": {"model_id": "fixture"}}
    args = (run, chapter, owner, "generate", version, selection)
    with pytest.raises(AccountError, match="STATE_CONFIRMATION_REQUIRED"):
        verify(args, {"acknowledged_risk_ids": []})
    preview = confirmation(*args)
    assert preview["affected_items"][0]["object"]["revision"] == before["revision"]
    body = {"confirmation_token": preview["confirmation_token"], "acknowledged_risk_ids": []}
    verify(args, body)
    for changed in (
        (run, chapter, uuid4(), "generate", version, selection),
        (run, dict(chapter, revision="new-revision"), owner, "generate", version, selection),
        (run, chapter, owner, "generate", str(uuid4()), selection),
        (run, chapter, owner, "generate", version, {"model_selection": {"model_id": "different"}}),
    ):
        with pytest.raises(AccountError, match="STATE_CONFIRMATION_STALE"):
            verify(changed, body)
    assert chapter == before
