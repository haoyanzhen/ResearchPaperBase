"""Frozen online search, verified public PDF acquisition and normal Construction Run workers."""
import hashlib
import json
import sys
from contextlib import nullcontext
from pathlib import Path

from blind_runtime import DB, OUT, LOCAL, STATE, configure_budget, dump, embedding_factory, environment, pp, r
from rpb.adapters.llm import LLMStore
from rpb.adapters.llm_worker import LLMWorker
from rpb.adapters.run_worker import RunWorker
from rpb.adapters.paper_retrieval import PaperRetrieval

PAPERS = [
    ("W2151864661","Detection of Planetary Transits Across a Sun-like Star","10.1086/312457","planet","51f031311fa386d681923a37ad675b482713deb3db48990e32179e0c2c8e8fe4"),
    ("W2795740739","The First Naked-eye Superflare Detected from Proxima Centauri","10.3847/2041-8213/aacaf3","flare","a85c3a560d423c705df56a6a5d98dcb2d46b540208ac45d1000d362987fce63f"),
    ("W1650134695","Observation of contemporaneous optical radiation from a gamma-ray burst","10.1038/18837","burst","52879b23e26900c7edff71fb4a7a587cb4e960b839fb96508b0afcea0d5e5bdf"),
]


def setup(api,root,app,state,http):
    if "selection" not in state:
        cfg = api.post("/api/v1/me/llm-configs",dict(name="Blind Qwen",provider="custom",protocol="openai_chat",base_url="http://127.0.0.1:18000/v1",secret={"operation":"set","value":"local-eval-no-auth"},parameters={"temperature":0,"max_output_tokens":8192,"custom_params":{"reasoning_effort":"none"}},timeout_seconds=120,model_context_windows={r.MODEL:262144}),"blind-qwen")
        path="/api/v1/me/llm-configs/"+cfg["id"]
        api.post(path+"/test",{"model_id":r.MODEL},"blind-qwen-test")
        assert LLMWorker(LLMStore(app.state.term_store.account,app.state.blind_key),http).run_once()
        tested=api.get(path)
        dump("tested-config.json",tested)
        assert tested["connection_status"]=="available"
        state["selection"]=dict(source="user",config_id=cfg["id"],model_id=r.MODEL)
        pp.save(STATE,state)
    if "source" not in state:
        src=api.post("/api/v1/me/data-source-configs",dict(name="Blind OpenAlex",provider="openalex",base_url="https://api.openalex.org",access_mode="anonymous",enabled=True,rate_limit_per_minute=20),"blind-openalex")
        state["source"]=src["id"]
        pp.save(STATE,state)


def classify(api,root,source):
    path=root+"/material-sources/"+source+"/classification"
    detail=api.get(path)
    return api.post(path+"/confirm",dict(expected_revision=detail["revision"],content_revision=detail["source"]["content_revision"],classification="public",basis="Published public astronomical article or explicitly public evaluation topic",explicit_confirmation=True))


def retrieve(api,root,app,state,http,group):
    selected=[paper for paper in PAPERS if group=="joint" or paper[3]==group]
    attempt=sys.argv[3] if len(sys.argv)>3 else "1"
    wk=api.get(root+"/construction-workspace")
    if not state.get("run_id"):
        classify(api,root,wk["topic_source"]["source_id"])
    key="blind-"+group+"-"+attempt
    query=" OR ".join('"'+p[1]+'"' for p in selected)
    if attempt != "1" or group == "burst":
        query=query.replace("gamma-ray burst","γ-ray burst")
    if attempt != "1" and state.get("run_id"):
        previous=api.get(root+"/construction-runs/"+state["run_id"])
        if previous["status"]=="waiting_user":
            api.post(root+"/construction-runs/"+state["run_id"]+"/cancel",dict(expected_revision=previous["revision"],attempt_id=previous["task"]["attempt_id"]))
        state.setdefault("previous_runs",[]).append(state["run_id"])
    term=api.post(root+"/construction-workspace/search-terms",dict(query=query,source_policy={"mode":"selected","source_refs":[{"source":"user","config_id":state["source"]}]},auto_update_enabled=False),key+"-term")
    api.post(root+"/construction-workspace/search-terms/"+term["id"]+"/confirm",dict(expected_revision=term["revision"],confirmation_token=term["confirmations"][0]["confirmation_token"],acknowledged_risk_ids=[]),key+"-term-confirm")
    body=dict(selected_terms=[dict(term_id=term["id"],confirmed_revision=term["revision"])],retrieval_range=dict(published_from=None,published_until=None),result_limit_per_source=len(selected),model_selection=state["selection"])
    run=api.post(root+"/construction-runs",body,key+"-run")["run"]
    state["run_id"]=run["id"];pp.save(STATE,state)
    url=root+"/construction-runs/"+run["id"]
    assert RunWorker(app.state.run_store,PaperRetrieval()).run_once()
    completed=api.get(url)
    items=api.candidates(url)
    dump(key+"-retrieval.json",dict(query=query,run=completed,candidates=items))
    print("retrieval",completed["status"],completed.get("phase"),[i["metadata"].get("url") for i in items],flush=True)
    assert completed["status"]=="waiting_user" and {i["metadata"]["url"].rsplit("/",1)[-1] for i in items}=={p[0] for p in selected}


def main():
    mode=sys.argv[1]
    if mode=="preflight":
        configure_budget()
        from refresh_capacity_proof import main as refresh
        refresh()
        with embedding_factory(nullcontext) as encoder:
            vec=encoder.embed("Public astronomical measurements")
            assert len(vec)==768
            dump("e5-profile.json",dict(dimension=len(vec),profile=encoder.profile))
        return
    with environment() as context:
        if mode=="setup": setup(*context)
        elif mode=="retrieve": retrieve(*context,sys.argv[2])
        else: raise ValueError(mode)


if __name__=="__main__":
    main()
