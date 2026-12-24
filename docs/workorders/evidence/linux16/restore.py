"""Offline, socket-only recovery probe on a throwaway PG17 cluster. No worker startup."""
import os,subprocess,sys,json,hashlib,tempfile
from pathlib import Path
from uuid import UUID
import sqlalchemy as sa
from rpb.adapters.knowledge_evidence import resolve
from rpb.adapters.immutable_files import ImmutableFileStore
from rpb.adapters.research_turn_tables import turns
from rpb.adapters.knowledge_tables import heads
from rpb.adapters.project import projects
from rpb.bootstrap.business import create_business_app
root=Path.home()/'.local/share/rpb-member-1212'
base=root/'private'/sys.argv[1]
assert base.parent==root/'private'
os.umask(0o077)
keys=root/'recovery-keys'/base.name
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def verified(manifest):
 if hashlib.sha256(json.dumps(manifest).encode()).hexdigest()!=(keys/'manifest.sha256').read_text():return False
 if not {'key-version','member.dump'}<=set(manifest) or not any(k.startswith('knowledge-files/') for k in manifest):return False
 if any(p.is_symlink() for p in base.rglob('*')):return False
 if {str(p.relative_to(base)) for p in base.rglob('*') if p.is_file()}!=set(manifest)|{'manifest.json'}:return False
 return all(sha(base/name)==value for name,value in manifest.items()) and sha(keys/'llm-demo.key')==(base/'key-version').read_text()
manifest=json.loads((base/'manifest.json').read_text())
assert not verified({}) and not verified(dict(list(manifest.items())[1:]))
assert sha(base/'manifest.json')==(keys/'manifest.sha256').read_text() and verified(manifest)
print('verified snapshot files',len(manifest))
with tempfile.TemporaryDirectory(prefix='rpb-recovery-',dir='/tmp') as tmp:
 d=Path(tmp); data=d/'db'
 env={'PATH':'/usr/bin:/bin','HOME':str(d)}
 def invoke(name,*args):
  return subprocess.run([root/'postgres/bin'/name,*args],env=env,check=True,stdout=subprocess.DEVNULL)
 invoke('initdb','-D',data,'--no-locale','--encoding=UTF8','--auth-local=peer','--auth-host=reject')
 invoke('pg_ctl','-D',data,'-l',d/'postgres.log','-o',f"-k {d} -h '' -p 5432 -c timezone=UTC",'-w','start')
 try:
  invoke('pg_restore','--exit-on-error','--no-owner','--no-acl','--single-transaction','-h',d,'-d','postgres',base/'member.dump')
  engine=sa.create_engine(sa.URL.create('postgresql+psycopg',database='postgres',query={'host':tmp}),hide_parameters=True)
  app=create_business_app(engine,'http://127.0.0.1:18975',(keys/'llm-demo.key').read_bytes())
  files=ImmutableFileStore(base/'knowledge-files')
  app.state.research_store.files=files
  with engine.connect() as conn:
   assert conn.exec_driver_sql('select inet_server_addr() is null').scalar()
   project=UUID(sys.argv[2])
   assert conn.scalar(sa.select(projects.c.id).where(projects.c.id==project))==project
   print('restored project',project,'head',conn.scalar(sa.select(heads.c.version_id).where(heads.c.project_id==project)))
   from rpb.adapters.knowledge_tables import versions
   from rpb.adapters.knowledge_graph_read import verified_graph
   from rpb.adapters.knowledge_vector_baseline import read_baseline_vectors
   from rpb.adapters.knowledge_files import read_file
   records=conn.execute(sa.select(versions).where(versions.c.project_id==project)).mappings().all()
   assert len(records)>=2
   for row in records:
    ver=row['id'];m=row['manifest']
    verified_graph(conn,files,project,ver)
    vec=read_baseline_vectors(conn,project,ver,m['papers'],retained_materials=tuple(m.get('materials',[])))
    vec.verify_artifacts(conn,files,project)
    for member in m['materials']:read_file(conn,files,project,ver,UUID(member['objects']['file']))
    print('verified graph, vectors, materials',ver,len(vec.members),len(m['materials']))
   for row in conn.execute(sa.select(turns).where(turns.c.project_id==project).order_by(turns.c.created_at)).mappings():
    payload=row['payload']
    if row['status']!='succeeded':continue
    refs=[]
    for ref in payload['evidence']:
     ev=resolve(conn,files,project,row['knowledge_version_id'],UUID(ref['id']))
     assert ev['resolution']['integrity']=='verified'
     refs.append(hashlib.sha256(ev['excerpt'].encode()).hexdigest())
    print(json.dumps(dict(attempt=str(row['attempt_id']),version=str(row['knowledge_version_id']),answer=hashlib.sha256(payload['accepted_text'].encode()).hexdigest(),refs=refs)))
  if len(sys.argv)>3:
   import threading,uvicorn
   socket=root/'private'/('restore-'+sys.argv[1]+'.sock')
   assert not socket.exists()
   server=uvicorn.Server(uvicorn.Config(app,uds=str(socket),access_log=False,proxy_headers=False))
   def stop():server.should_exit=True
   timer=threading.Timer(150,stop);timer.daemon=True;timer.start()
   def watch():
    sys.stdin.readline();stop()
   threading.Thread(target=watch,daemon=True).start()
   print('RESTORE READY',flush=True)
   server.run()
   if socket.exists():socket.unlink()
  engine.dispose()
 finally:
  invoke('pg_ctl','-D',data,'-m','fast','-w','stop')
print('isolated restore stopped',not d.exists())
