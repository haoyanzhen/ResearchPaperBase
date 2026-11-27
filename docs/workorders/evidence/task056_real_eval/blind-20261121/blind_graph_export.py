"""Read frozen graph artifacts in the isolated project; distinguish staging from sealed evidence."""
from collections import Counter, defaultdict
import hashlib
import json
from uuid import UUID
import sqlalchemy as sa
from blind_runtime import OUT,LOCAL,environment
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.knowledge_graph_read import verified_graph
from rpb.adapters.knowledge_build_tables import chunks,graph_views,graph_extractions
from rpb.adapters.run_tables import runs


def export(api,root,app,state,http):
    run,project=UUID(state["run_id"]),UUID(state["project_id"])
    version=state.get("knowledge_version_id")
    with app.state.blind_engine.connect() as conn:
        payload=conn.scalar(sa.select(runs.c.payload).where(runs.c.id==run))
        views=conn.execute(sa.select(graph_views).where(graph_views.c.run_id==run)).mappings().all()
        records=list(conn.execute(sa.select(graph_extractions.c.validation_report,chunks.c.text_revision_id,chunks.c.id)
                     .join(chunks,graph_extractions.c.chunk_id==chunks.c.id).where(graph_extractions.c.view_id.in_([v["id"] for v in views]))).mappings())
        info={"project_id":project,"run_id":run,"version":version,"status":payload["status"],"error":payload.get("error"),
              "graph_build":payload.get("graph_build"),"vector_build":payload.get("vector_build"),
              "views":[dict(id=v["id"],sealed=v["sealed"]) for v in views]}
        candidates=api.candidates(root+"/construction-runs/"+str(run))
        by_revision={i["processing"]["basis"]["text_revision_id"]:i["metadata"]["url"] for i in candidates}
        per=defaultdict(Counter)
        for row in records:
            key=by_revision.get(str(row["text_revision_id"]),str(row["text_revision_id"]))
            report=row["validation_report"]
            per[key]["extraction_units"]+=1
            for kind in ("entities","mentions","claims"):
                if "proposed_"+kind in report:
                    total=report["proposed_"+kind];accept=report["accepted_"+kind]
                    per[key]["accepted_"+kind]+=accept
                    per[key]["rejected_"+kind]+=total-accept
        info["validation_reports_by_revision"]=per
        info["isolated_db_counts"]={table:conn.scalar(sa.text("SELECT count(*) FROM "+table)) for table in
                                    ("research_sessions","research_turns","knowledge_versions","knowledge_graph_edges","knowledge_graph_views")}
        info["isolated_db_sealed_graph_views"]=conn.scalar(sa.text("SELECT count(*) FROM knowledge_graph_views WHERE sealed"))
        if version:
            record,nodes,labels,edges,supports,rows,texts=verified_graph(conn,ImmutableFileStore(LOCAL/"knowledge-files"),project,UUID(version))
            names=defaultdict(set)
            for label in labels:names[label["node_id"]].add(label["label"])
            supportmap=defaultdict(list)
            for support in supports:
                evidence=dict(kind=support["kind"],id=support["id"],metadata_field=support["field"])
                if support["kind"]=="text":
                    tid=support["text_revision_id"];lo=support["start_offset"];hi=support["end_offset"]
                    evidence.update(revision=tid,source=by_revision.get(str(tid)),start=lo,end=hi,quote=texts[tid][lo:hi])
                    assert 0<=lo<hi<=len(texts[tid])
                supportmap[support["edge_id"]].append(evidence)
            info["edges"]=[dict(id=e["id"],subject=sorted(names[e["source_id"]]),predicate=e["predicate"],object=sorted(names[e["target_id"]]),
                              scientific_assertion=e.get("scientific_assertion"),supports=supportmap[e["id"]]) for e in edges]
            info["manifest"]=record["manifest"]
        (OUT/("graph-export-"+str(run)+".json")).write_text(json.dumps(info,default=str,ensure_ascii=False,indent=2))
        print("published",version,"views",len(views),"validated chunk records",len(records),"sealed edges",len(info.get("edges",[])),flush=True)


if __name__=="__main__":
    with environment() as args:export(*args)
