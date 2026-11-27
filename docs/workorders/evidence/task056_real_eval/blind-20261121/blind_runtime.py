"""Local-only isolated database, real E5 and bounded loopback model for the blind run."""
from contextlib import contextmanager, nullcontext
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import threading
import time
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[5]
OUT = Path(__file__).resolve().parent
LOCAL = Path("/private/tmp/rpb-blind-20261121")
DB = LOCAL / "rpb-db-blind-20261121"
GROUP = os.environ.get("RPB_BLIND_DIAGNOSTIC", "joint")
if GROUP not in {"joint","planet","flare","burst"}:
    raise ValueError("Unknown isolated blind project")
STATE = LOCAL / ("state.json" if GROUP == "joint" else "state-"+GROUP+".json")
sys.path.insert(0, str(ROOT / "evaluations/research_rag_v1"))
import prepare_project as pp
import compatibility_probe as cp
import real_runtime
import run_evaluation as r
import vllm_capacity
from psycopg import sql
import psycopg

pp.BIN = LOCAL / "runtime/bin"
pp.DB = r.DB = DB
pp.BASE = r.LOCAL = LOCAL
r.STATE = STATE


def dump(name, value):
    (OUT / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def configure_budget():
    auth = OUT / "authorization.json"
    if not auth.exists():
        start = time.time()
        dump("authorization.json", {"start":start,"deadline":start+3600,"max_concurrency":5})
    data = json.loads(auth.read_text())
    # The evaluator runs one isolated stage at a time. Close a nearly exhausted
    # grant before opening another, without changing the provider timeout or lease.
    now=time.time()
    if data["deadline"]-now < 1200:
        recorded=OUT/("authorization-closed-"+str(int(data["start"]))+".json")
        if recorded.exists():
            raise RuntimeError("Existing close receipt requires inspection")
        recorded.write_text(json.dumps({**data,"closed":min(now,data["deadline"]),"reason":"serial stage renewal"}))
        data={"start":now,"deadline":now+3600,"max_concurrency":5}
        dump("authorization.json",data)
    assert data["deadline"] - data["start"] == 3600 and data["max_concurrency"] == 5
    for mod in (cp, real_runtime, r):
        mod.START, mod.DEADLINE, mod.OUT = data["start"],data["deadline"],OUT
    cp.MAX_CONCURRENCY = real_runtime.MAX_CONCURRENCY = 5
    real_runtime.BudgetHTTP.lock = threading.BoundedSemaphore(5)
    real_runtime.LOCK_PATH = LOCAL / "http.lock"
    vllm_capacity.OUT = OUT
    r.check_time()


def initialize():
    from cryptography.fernet import Fernet
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    if (DB/"target.json").exists(): return
    DB.mkdir(mode=0o700)
    adminpw,password = secrets.token_hex(32),secrets.token_hex(32)
    pw=DB/"admin-password"
    pp.save(pw, adminpw)
    pw.write_text(adminpw)
    pp.pg("initdb","-D",str(DB/"data"),"-U","fixture_admin","-A","scram-sha-256","--pwfile",str(pw),"--no-locale","-E","UTF8")
    pw.unlink()
    pp.pg("pg_ctl","-D",str(DB/"data"),"-l",str(DB/"postgres.log"),"-o",f"-k {DB} -h '' -p 5432 -c timezone=UTC","-w","start")
    try:
        name="rpb_test_"+uuid4().hex
        with psycopg.connect(host=str(DB),dbname="postgres",user="fixture_admin",password=adminpw,autocommit=True) as db:
            db.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE").format(sql.Identifier(name),sql.Literal(password)))
            db.execute(sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(name),sql.Identifier(name)))
            db.execute(sql.SQL("ALTER DATABASE {} SET rpb.test_run_id = {}").format(sql.Identifier(name),sql.Literal(name)))
        with psycopg.connect(host=str(DB),dbname=name,user="fixture_admin",password=adminpw,autocommit=True) as db:
            db.execute("CREATE EXTENSION vector")
            version=db.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()[0]
            assert version.startswith("0.8.")
        pp.save(DB/"target.json",dict(host=str(DB),database=name,username=name,password=password,run_id=name,binary_dir=str(pp.BIN)))
        pp.save(LOCAL/"account.local.json",dict(username="BlindEval1121",email="blind-1121@example.invalid",password="Eval!"+secrets.token_hex(24)))
        pp.save(STATE,{})
        dump("database.json",{"role":name,"unix_socket_only":True,"pgvector":version,"new_database":True})
    finally:
        pp.pg("pg_ctl","-D",str(DB/"data"),"-m","fast","-w","stop")


@contextmanager
def environment():
    configure_budget()
    with r.environment() as (client,csrf,app,engine,key):
        api=r.API(client,csrf)
        if not STATE.exists() and GROUP != "joint":
            primary = json.loads((LOCAL/"state.json").read_text())
            pp.save(STATE, {k:primary[k] for k in ("selection","source")})
        state=json.loads(STATE.read_text())
        if not state.get("project_id"):
            project=api.post("/api/v1/projects",dict(name="Independent Astronomy Blind Evaluation 2026-11-21 "+GROUP,description="Independent observational astronomy papers",research_scope="Observational stellar astrophysics and optical transients."),"blind1121-project-"+GROUP)
            assert project["default_knowledge_version_id"] is None
            state["project_id"]=project["id"]
            pp.save(STATE,state)
        app.state.blind_key=key
        app.state.blind_engine=engine
        yield api,"/api/v1/projects/"+state["project_id"],app,state,real_runtime.BudgetHTTP()


def embedding_factory(permit):
    from rpb.adapters.local_embeddings import LocalEmbeddings
    r.check_time()
    env={k:v for k,v in os.environ.items() if not k.startswith(("RPB_","PG")) and k not in {"DATABASE_URL","DEEPSEEK_API_KEY"}}
    env.update(RPB_EMBEDDING_MODEL_DIR=str(Path.home()/".rpb-eval/models/multilingual-e5-base"),
               RPB_EMBEDDING_WEIGHTS_SHA256="a18a44fad1d0b46ded15928144138cff1135d5cc8233bdd90be5f18822de09a7",
               HF_HUB_OFFLINE="1",TRANSFORMERS_OFFLINE="1")
    return LocalEmbeddings([str(ROOT/"embedding-runtime/.venv/bin/python"),str(ROOT/"embedding-runtime/worker.py")],
                           env,permit,timeout=min(120,max(1,r.DEADLINE-time.time()-5)))


if __name__=="__main__":
    initialize()
    with environment() as (api,root,app,state,http):
        print("Fresh eval project",state["project_id"],"default version:",api.get(root)["default_knowledge_version_id"])
