"""Local evaluation Project preparation. No workers; deny TCP connections."""
import json, os, secrets, socket, subprocess, sys, uuid
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import psycopg
from psycopg import sql
from fastapi.testclient import TestClient
from run_business_demo import create_demo

BASE = Path.home() / '.rpb-eval/research-2026-11-06'
DB = BASE.parent / 'rpb-db-research-1106'
BIN = Path(sys.argv[1] if len(sys.argv)>1 else '/tmp/rpb50-pg17.fyE9zL/bin').resolve()
ENV = {k:v for k,v in os.environ.items() if not k.startswith(('PG','RPB_')) and k != 'DATABASE_URL'}
def pg(*args):
    subprocess.run([str(BIN / args[0]), *args[1:]], env=ENV, check=True, stdout=subprocess.DEVNULL, timeout=60)
def save(path, data):
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w') as f: json.dump(data, f, indent=2)
def ensure_account(c, csrf, account):
    body=dict(identifier=account['username'],password=account['password'])
    r=c.post('/api/v1/auth/login',headers=csrf(),json=body)
    if r.status_code == 401:
        r=c.post('/api/v1/auth/register',headers=csrf(),json=account)
        r.raise_for_status()
        r=c.post('/api/v1/auth/login',headers=csrf(),json=body)
    r.raise_for_status()

def main():
    version=subprocess.check_output([str(BIN/'postgres'),'--version'],env=ENV,text=True)
    if not version.startswith('postgres (PostgreSQL) 17.'): raise RuntimeError('PostgreSQL 17 required')
    BASE.mkdir(parents=True, exist_ok=True)
    target = DB / 'target.json'
    fresh = not DB.exists()
    if fresh: DB.mkdir(mode=0o700)
    elif not target.exists(): raise RuntimeError('Incomplete initialization; inspect retained database before recovery')
    if (DB/'data/postmaster.pid').exists(): raise RuntimeError('Database already running; refusing to manage another process')
    started = False
    try:
        if fresh:
            adminpw, password = secrets.token_hex(32), secrets.token_hex(32)
            pw = DB/'init-password'; pw.write_text(adminpw); pw.chmod(0o600)
            pg('initdb','-D',str(DB/'data'),'-U','fixture_admin','-A','scram-sha-256','--pwfile',str(pw),'--no-locale','-E','UTF8')
            pw.unlink()
        pg('pg_ctl','-D',str(DB/'data'),'-l',str(DB/'postgres.log'),'-o',f"-k {DB} -h '' -p 5432 -c timezone=UTC",'-w','start')
        started = True
        if fresh:
            run_id = 'rpb_test_' + uuid.uuid4().hex
            with psycopg.connect(host=str(DB),dbname='postgres',user='fixture_admin',password=adminpw,autocommit=True) as c:
                c.execute(sql.SQL('CREATE ROLE {} LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE').format(sql.Identifier(run_id),sql.Literal(password)))
                c.execute(sql.SQL('CREATE DATABASE {} OWNER {}').format(sql.Identifier(run_id),sql.Identifier(run_id)))
                c.execute(sql.SQL('ALTER DATABASE {} SET rpb.test_run_id = {}').format(sql.Identifier(run_id),sql.Literal(run_id)))
            with psycopg.connect(host=str(DB),dbname=run_id,user='fixture_admin',password=adminpw,autocommit=True) as c:
                c.execute('CREATE EXTENSION vector')
            save(target,dict(host=str(DB),database=run_id,username=run_id,password=password,run_id=run_id,binary_dir=str(BIN)))
        # All application preparation is local; network attempts fail before connecting.
        original = socket.socket.connect
        def local_only(sock, address):
            if sock.family in (socket.AF_INET,socket.AF_INET6): raise RuntimeError('Network forbidden during evaluation preparation')
            return original(sock,address)
        socket.socket.connect = local_only
        app, engine = create_demo(target, 8765)
        try:
            credentials = BASE/'account.local.json'
            new_account = not credentials.exists()
            if new_account: save(credentials,dict(username='ResearchEval1106',email='research-eval@example.invalid',password='Eval!'+secrets.token_hex(24)))
            account = json.loads(credentials.read_text())
            with TestClient(app) as c:
                def csrf():
                    r=c.get('/api/v1/auth/csrf'); r.raise_for_status()
                    return {'Origin':'http://127.0.0.1:8765','X-CSRF-Token':r.json()['data']['csrf_token']}
                ensure_account(c, csrf, account)
                r=c.post('/api/v1/projects',headers=csrf()|{'Idempotency-Key':'research-eval-20261106-v1'},json=dict(name='Research RAG Evaluation v1',description='独立评测准备：四篇固定版本论文；未调用模型；知识版本待构建。',research_scope='Graph-RAG、长上下文与多跳问答')); r.raise_for_status()
                project=r.json()['data']; pid=project['id']
                r=c.get('/api/v1/projects/'+pid); r.raise_for_status(); assert r.json()['data']['default_knowledge_version_id'] is None
                import sqlalchemy as sa
                with engine.connect() as conn:
                    assert conn.scalar(sa.text('select count(*) from projects')) == 1
                    counts={t:conn.scalar(sa.text('select count(*) from '+t)) for t in ['knowledge_versions','construction_runs']}
                    assert all(v==0 for v in counts.values())
                receipt=dict(project_id=pid,project_name=project['name'],default_knowledge_version_id=None,counts=counts,models_called=False,workers_started=False,database_root=str(DB),corpus_state='frozen_pending_build')
                save(BASE/'project.local.json',receipt)
                print(json.dumps(receipt,ensure_ascii=False))
        finally:
            engine.dispose(); socket.socket.connect=original
    finally:
        if started and (DB/'data/postmaster.pid').exists(): pg('pg_ctl','-D',str(DB/'data'),'-m','fast','-w','stop')
if __name__=='__main__': main()
