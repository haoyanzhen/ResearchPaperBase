# ruff: noqa: F811
"""Project-scoped paper decisions survive successive live Construction runs."""

from uuid import UUID, uuid4

import sqlalchemy as sa
from test_append_retrieval import adopt, allow_next_dispatch, read
from test_construction_runs import Papers
from test_incremental_vector_view import (
    EmptyGraph,
    published_baseline_and_second_run,
    second_preview,
)
from test_ingestion_preview import FakePort, accepted_full_text_run  # noqa: F401
from test_mixed_material_retrieval import candidate_list, start
from test_search_terms import post, subject  # noqa: F401

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.knowledge_paper_tables import project_papers
from rpb.adapters.run_worker import RunWorker


def test_cross_run_paper_distinction_and_later_match_use_published_project_ids(
    subject, accepted_full_text_run, tmp_path
):
    c, h, root, app, engine, _ = subject
    prepared, _, _ = accepted_full_text_run
    store = app.state.run_store
    publisher = FirstPublicationWorker(store, tmp_path, FakePort, EmptyGraph())
    _, _, second = published_baseline_and_second_run(subject, prepared, tmp_path, EmptyGraph())
    assert publisher.run_once()
    version_before = read(c, root)["default_knowledge_version_id"]
    (prior,) = second["candidates"]
    title = prior["metadata"]["title"]

    def distinguish(url, items):
        (candidate,) = items
        (matched,) = candidate["deduplication"]["baseline_matches"]
        response = post(
            c,
            h,
            url + "/candidates/" + candidate["id"] + "/deduplication-decision",
            {
                "expected_revision": candidate["revision"],
                "decision": "distinct",
                "reason": "相同标题对应不同研究",
            },
            str(uuid4()),
        )
        assert response.status_code == 200, response.text
        assert response.json()["data"]["deduplication"]["origin"] == "human"
        assert matched["project_paper_id"]

    url, _ = second_preview(
        c, h, root, store, engine, second["request"], before_screening=distinguish
    )
    wait = read(c, url + "/ingestion-preview")["waiting_item"]
    proof = wait["confirmation"]
    response = post(
        c,
        h,
        url + "/waiting-items/" + wait["id"] + "/confirm",
        {
            "expected_revision": wait["revision"],
            "subject_revision": proof["subject_revision"],
            "candidate_revision": proof["candidate_revision"],
            "confirmation_token": proof["confirmation_token"],
            "acknowledged_risk_ids": ["ABSTRACT_ONLY"],
        },
        str(uuid4()),
    )
    assert response.status_code == 200, response.text
    assert publisher.run_once()
    published = read(c, url)["published_knowledge_version_id"]
    assert published and published != version_before
    papers = read(c, root + "/papers?knowledge_version_id=" + published)["items"]
    matching = [item for item in papers if item["title"] == title]
    assert len(matching) == 2
    selected_ids = {item["id"] for item in matching}
    with engine.connect() as conn:
        assert (
            len(
                set(
                    conn.scalars(
                        sa.select(project_papers.c.identity_id).where(
                            project_papers.c.id.in_([UUID(i) for i in selected_ids])
                        )
                    )
                )
            )
            == 2
        )
    old_version_url = root + "/papers?knowledge_version_id=" + version_before
    (original,) = [item for item in read(c, old_version_url)["items"] if item["title"] == title]

    url = start(c, h, root, second["request"])
    allow_next_dispatch(engine)
    assert RunWorker(store, Papers()).run_once()
    adopt(c, h, url)
    (item,) = candidate_list(c, url)
    assert item["deduplication"]["state"] == "needs_existing_resolution"
    assert {
        match["project_paper_id"] for match in item["deduplication"]["baseline_matches"]
    } == selected_ids
    matched = post(
        c,
        h,
        url + "/candidates/" + item["id"] + "/deduplication-decision",
        {
            "expected_revision": item["revision"],
            "decision": "match",
            "matched_project_asset_id": original["id"],
            "reason": "核对原论文身份",
        },
        str(uuid4()),
    )
    assert matched.status_code == 200, matched.text
    decision = matched.json()["data"]["deduplication"]
    assert decision["state"] == "match_existing"
    assert decision["history"][-1]["matched_project_asset_id"] == original["id"]
    assert read(c, root)["default_knowledge_version_id"] == published
    assert original in read(c, old_version_url)["items"]
