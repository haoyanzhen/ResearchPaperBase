"""Joint astronomy evaluation on a new disposable socket-only database."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

OUT = Path(__file__).resolve().parent
OLD = OUT.parent / "blind-20261121"
sys.path.insert(0, str(OLD))
import blind_runtime as rt
import blind_construct as construct
import blind_stages as stages
import blind_graph_export as graphs
from rpb.adapters.paper_retrieval import PaperRetrieval
from rpb.adapters.run_worker import RunWorker

local = Path("/private/tmp/rpb-joint-1126")
rt.LOCAL = rt.pp.BASE = rt.r.LOCAL = stages.LOCAL = graphs.LOCAL = local
rt.DB = rt.pp.DB = rt.r.DB = local / "rpb-db-joint"
rt.STATE = rt.r.STATE = local / "state.json"
rt.pp.BIN = local / "runtime/bin"
rt.OUT = construct.OUT = stages.OUT = graphs.OUT = OUT
assert rt.GROUP == "joint"
query = json.loads((OLD / "blind-joint-3-retrieval.json").read_text())["query"]

class PublicSources:
    def request(self, base, path, secret, protocol, api_version, payload, timeout, authorize, response_format="json"):
        assert not secret and not api_version and payload is None
        url = base + path
        with authorize():
            if protocol == "source_openalex":
                assert base == "https://api.openalex.org" and urlsplit(url).path == "/works"
                assert parse_qs(urlsplit(url).query) == dict(search=[query], per_page=["3"], cursor=["*"])
                raw = subprocess.check_output(["curl","-q","-fsS","--max-time",str(timeout),url])
                (OUT/"openalex.json").write_bytes(raw)
                return json.loads(raw)
            assert protocol == "public_document" and response_format == "pdf"
            paper = next(p for p in stages.MANIFEST.values() if p["download_url"] == url)
            raw = (OLD/paper["relative_path"]).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == paper["sha256"]
            return raw

def run():
    rt.initialize()
    rt.configure_budget()
    from refresh_capacity_proof import main as refresh
    refresh()
    with rt.environment() as ctx:
        api, root, app, state, http = ctx
        assert not state.get("run_id") and not api.get(root)["default_knowledge_version_id"]
        construct.setup(*ctx)
        wk = api.get(root+"/construction-workspace")
        construct.classify(api,root,wk["topic_source"]["source_id"])
        termpath = root+"/construction-workspace/search-terms"
        term = api.post(termpath,dict(query=query,source_policy=dict(mode="selected",source_refs=[dict(source="user",config_id=state["source"])]),auto_update_enabled=False))
        api.post(termpath+"/"+term["id"]+"/confirm",dict(expected_revision=term["revision"],confirmation_token=term["confirmations"][0]["confirmation_token"],acknowledged_risk_ids=[]))
        run = api.post(root+"/construction-runs",dict(selected_terms=[dict(term_id=term["id"],confirmed_revision=term["revision"])],retrieval_range=dict(published_from=None,published_until=None),result_limit_per_source=3,model_selection=state["selection"],graph_timeout_seconds=180,graph_extraction_strategy="evidence-first-v2"))["run"]
        state["run_id"] = run["id"]
        rt.pp.save(rt.STATE,state)
        url = root+"/construction-runs/"+run["id"]
        rt.dump("identity.json",dict(project=state["project_id"],run=run["id"]))
        try:
            assert RunWorker(app.state.run_store,PaperRetrieval(PublicSources())).run_once()
            items = api.candidates(url)
            rt.dump("retrieval.json",dict(run=api.get(url),candidates=items))
            assert {stages.identity(i["metadata"])["key"] for i in items} == {"planet","flare","burst"}
            class FrozenPDF(stages.VersionedPDF):
                def __init__(self):
                    super().__init__(http=PublicSources())
            stages.VersionedPDF = FrozenPDF
            stages.process(*ctx)
            stages.analyze(*ctx)
            ok = stages.build(*ctx,assisted=True,paced=True)
        finally:
            rt.dump("terminal.json",dict(run=api.get(url),default_version=api.get(root)["default_knowledge_version_id"]))
        graphs.export(*ctx)
        return ok

def verify():
    from rpb.adapters.knowledge_query_reader import read_published_query
    from rpb.adapters.project import projects
    from rpb.adapters.search_terms import load
    from rpb.adapters.immutable_files import ImmutableFileStore
    import sqlalchemy as sa
    with rt.environment() as (api,root,app,state,http), app.state.blind_engine.connect() as conn:
        run = api.get(root+"/construction-runs/"+state["run_id"])
        version = api.get(root)["default_knowledge_version_id"]
        result = dict(run=run["id"],status=run["status"],version=version,project=state["project_id"])
        result["versions"] = conn.scalar(sa.text("select count(*) from knowledge_versions"))
        if version:
            assert run["published_knowledge_version_id"] == version and run["status"] == "succeeded"
            project=conn.execute(sa.select(projects).where(projects.c.id==UUID(state["project_id"]))).mappings().one()
            q=read_published_query(conn,ImmutableFileStore(local/"knowledge-files"),project,project["owner_id"],load(conn,project),UUID(version))
            assert q.version==UUID(version) and len(q.citation_documents)==3 and q.nodes and q.edges
            result.update(documents=len(q.citation_documents),chunks=len(q.chunks),nodes=len(q.nodes),edges=len(q.edges),vector_view=str(q.vector_view),graph_view=str(q.graph_view))
        else:
            assert result["versions"] == 0
        rt.dump("readback.json",result)
        print(result,flush=True)

if __name__ == "__main__":
    if sys.argv[1:] == ["verify"]:
        verify()
    else:
        ok = run()
        verify()
        sys.exit(0 if ok else 2)
