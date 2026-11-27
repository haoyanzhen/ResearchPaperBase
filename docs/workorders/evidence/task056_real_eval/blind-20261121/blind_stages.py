"""Strictly bind online OpenAlex identity to real versioned full text and run publication."""
from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import sys
from uuid import UUID

from blind_runtime import GROUP, OUT, LOCAL, STATE, dump, embedding_factory, environment, pp
from blind_construct import classify
from rpb.adapters.paper_processing import ProcessingWorker
from rpb.adapters.pdf_processing import PDFProvider, parse_pdf
from rpb.adapters.paper_analysis_worker import AnalysisWorker
from rpb.adapters.paper_analysis_provider import AnalysisProvider
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
from rpb.adapters.first_publication_worker import FirstPublicationWorker
from text_normalization import prepare_text

MANIFEST={x["openalex_id"]:x for x in json.loads((OUT/"source-manifest.json").read_text())["selection"]}


def identity(metadata):
    paper=MANIFEST[metadata["url"].rsplit("/",1)[-1]]
    assert metadata["doi"].lower()==paper["doi"].lower()
    return paper


class VersionedPDF(PDFProvider):
    def prepare(self,sources,authorize):
        assert len(sources)==1
        source=sources[0];paper=identity(source["metadata"])
        raw=self.download(paper["download_url"],authorize)
        assert hashlib.sha256(raw).hexdigest()==paper["sha256"]
        with authorize(): parsed=parse_pdf(raw,engine=self.engine,runner=self.runner)
        assert parsed["text"] and not parsed["reason"], (paper["key"],parsed["reason"])
        from io import BytesIO
        from pypdf import PdfReader
        assert len(PdfReader(BytesIO(raw)).pages)==paper["pages"]
        assert parsed["segments"][-1]["page"] <= paper["pages"]
        assert hashlib.sha256(parsed["text"].encode()).hexdigest()==paper["full_text_sha256"]
        print("Verified original PDF and parsed revision",paper["key"],paper["sha256"],flush=True)
        return prepare_text(dict(parsed,raw=raw,source_id=source["id"],kind="full_text",diagnostics=[]),LOCAL/"normalized",paper["key"])


def process(api,root,app,state,http):
    url=root+"/construction-runs/"+state["run_id"]
    if api.get(url)["phase"]=="retrieval":
        api.confirm(url)
    if api.get(url)["phase"]=="screening":
        for candidate in api.candidates(url):
            paper=identity(candidate["metadata"])
            classify(api,root,candidate["id"])
            api.call("PATCH",url+"/candidates/"+candidate["id"],dict(expected_revision=candidate["revision"],screening=dict(valid=True,reason="Verified DOI, OpenAlex work ID and public version for the prospectively selected blind corpus")))
        api.confirm(url)
    assert ProcessingWorker(app.state.run_store,VersionedPDF()).run_once()
    run=api.get(url);items=api.candidates(url)
    dump("processed-"+state["run_id"]+".json",dict(run=run,candidates=items))
    for item in items:
        data=item["processing"]
        assert data["status"]=="available" and data["text_source_kind"]=="full_text",data
        classify(api,root,data["basis"]["document_asset_id"])
    api.confirm(url)
    print("Real full text confirmed",len(items),flush=True)


def analyze(api,root,app,state,http):
    url=root+"/construction-runs/"+state["run_id"]
    for item in api.candidates(url):
        if item.get("analysis_current"):continue
        api.post(url+"/candidates/"+item["id"]+"/analysis/generate", dict(expected_revision=item["revision"],acknowledged_risk_ids=[]))
        assert AnalysisWorker(app.state.run_store,AnalysisProvider(http)).run_once()
        latest=next(i for i in api.candidates(url) if i["id"]==item["id"])
        name=identity(item["metadata"])["key"]
        dump("analysis-"+state["run_id"]+"-"+name+".json",latest)
        assert latest["analysis_current"],latest.get("analysis_error")
        print("Analysis ready",name,flush=True)
    api.confirm(url)


def build(api,root,app,state,http,*,assisted=False,paced=False):
    url=root+"/construction-runs/"+state["run_id"]
    run=api.get(url)
    assert not api.get(root)["default_knowledge_version_id"]
    assert run["phase"]=="ingestion_preview"
    tag=("assisted-paced" if paced else "assisted") if assisted else "automatic"
    if GROUP != "joint": tag=GROUP+"-"+tag
    dump(tag+"-preview.json",api.get(url+"/ingestion-preview"))
    stored=LOCAL/"knowledge-files";stored.mkdir(exist_ok=True)
    app.state.run_store.files=ImmutableFileStore(stored)
    source=None
    if assisted:
        from blind_tables import load_table_source
        source=load_table_source()
    if paced:
        import threading
        throttle=threading.BoundedSemaphore(2 if GROUP == "joint" else 1)
        transport=http
        class BoundedTransport:
            def request(self,*args,**kwargs):
                body=args[5] if len(args)>5 else kwargs.get("payload")
                if body is not None:
                    digest=hashlib.sha256(json.dumps(body,sort_keys=True).encode()).hexdigest()
                    with (OUT/("outgoing-graph-"+state["run_id"]+".jsonl")).open("a") as events:
                        events.write(json.dumps({"sha256":digest,"request":body},ensure_ascii=False)+"\n")
                with throttle:
                    return transport.request(*args,**kwargs)
        http=BoundedTransport()
    worker=FirstPublicationWorker(app.state.run_store,stored,embedding_factory,GraphExtractionProvider(http),table_source=source)
    api.confirm(url)
    assert worker.run_once()
    run=api.get(url);project=api.get(root)
    dump(tag+"-publication.json",dict(run=run, project=project))
    print(tag,run["status"],run.get("error"),project["default_knowledge_version_id"],flush=True)
    if run["status"]!="succeeded":
        assert not project["default_knowledge_version_id"]
        return False
    version=run["published_knowledge_version_id"]
    assert version and version==project["default_knowledge_version_id"]
    state["knowledge_version_id"]=version;pp.save(STATE,state)
    return True


if __name__=="__main__":
    with environment() as ctx:
        phase=sys.argv[1]
        if phase=="process":process(*ctx)
        elif phase=="analyze":analyze(*ctx)
        elif phase in {"automatic","assisted","assisted-paced"}:
            if not build(*ctx,assisted=phase.startswith("assisted"),paced=phase.endswith("-paced")): raise SystemExit(2)
        else:raise ValueError(phase)
