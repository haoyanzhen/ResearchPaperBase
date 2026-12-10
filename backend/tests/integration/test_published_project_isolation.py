from uuid import UUID, uuid4

import sqlalchemy as sa
from test_construction_runs import setup
from test_incremental_vector_view import EmptyGraph
from test_ingestion_preview import FakePort
from test_material_analysis import setup_txt
from test_mixed_publication_failure import accept_material
from test_paper_supplements import read
from test_project_commands import create
from test_research_worker import QueryPort, Reply, send
from test_search_terms import post
from test_search_terms import subject as subject

from rpb.adapters.first_publication_worker import FirstPublicationWorker
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_paper_tables import objects
from rpb.adapters.research_worker import ResearchWorker


def test_two_published_projects_cannot_exchange_same_hash_sources(subject, tmp_path):
    c, h, first, app, engine, key = subject
    request, _ = setup(subject)
    model = request["model_selection"]
    created = create(c, h, {"name": "第二资料项目"}, key="same-hash-target-12345")
    assert created.status_code == 201, created.text
    second = created.headers["location"]
    app.state.research_store.files = ImmutableFileStore(tmp_path)
    publisher = FirstPublicationWorker(app.state.run_store, tmp_path, FakePort, EmptyGraph())
    original = b"Graph measurements used as local published source in two independent projects."
    published = {}
    evidence = {}

    for root in (first, second):
        url, _, _ = setup_txt(c, h, root, app.state.run_store, engine, model, raw=original)
        accept_material(c, h, url)
        assert publisher.run_once()
        version = read(c, root)["default_knowledge_version_id"]
        (asset,) = read(c, f"{root}/materials?knowledge_version_id={version}")["items"]
        (document,) = asset["document_refs"]
        access = c.get(
            f"{root}/materials/{asset['id']}/file-access",
            params={"knowledge_version_id": version, "document_asset_id": document},
        )
        assert access.status_code == 200, access.text
        download = access.json()["data"]["download_url"]
        assert c.get(download).content == original
        published[root] = (version, asset["id"], document, download)
        session = post(c, h, root + "/research-sessions", {}, str(uuid4())).headers["location"]
        value = send((c, h, root, app, engine, key), session, model).json()["data"]
        assert ResearchWorker(app.state.research_store, tmp_path, QueryPort, Reply()).run_once()
        turn = read(c, session + "/attempts/" + value["attempt_id"])
        assert turn["status"] == "succeeded", turn
        (reference, *_) = turn["evidence"]
        assert reference["asset_id"] == asset["id"]
        evidence[root] = reference["id"]
        verified = c.get(
            f"{root}/evidence/{reference['id']}", params={"knowledge_version_id": version}
        )
        assert verified.status_code == 200, verified.text
        result = verified.json()["data"]
        assert result["resolution"]["integrity"] == "verified"
        assert result["project_id"] == root.rsplit("/", 1)[-1]
        assert result["knowledge_version_id"] == version
        assert result["excerpt"] in original.decode()

    left, right = published[first], published[second]
    with engine.connect() as conn:
        files = conn.execute(
            sa.select(objects.c.project_id, objects.c.sha256).where(objects.c.kind == "file")
        ).all()
    assert {project for project, _ in files} == {UUID(root.split("/")[-1]) for root in published}
    assert len({digest for _, digest in files}) == 1
    for root, local, foreign, foreign_root in (
        (first, left, right, second),
        (second, right, left, first),
    ):
        local_version, local_asset, _, _ = local
        version, asset, document, download = foreign
        path = f"{root}/materials/{local_asset}/file-access"
        assert c.get(
            path, params={"knowledge_version_id": local_version, "document_asset_id": document}
        ).status_code in {404, 409}
        assert (
            c.get(
                f"{root}/materials/{asset}", params={"knowledge_version_id": local_version}
            ).status_code
            == 404
        )
        assert c.get(download.replace(foreign_root, root)).status_code in {404, 409}
        assert c.get(
            f"{root}/evidence/{evidence[foreign_root]}",
            params={"knowledge_version_id": local_version},
        ).status_code in {404, 409}
        assert c.get(
            f"{root}/evidence/{evidence[root]}", params={"knowledge_version_id": version}
        ).status_code in {404, 409}
