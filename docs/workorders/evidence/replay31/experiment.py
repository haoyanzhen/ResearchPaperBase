"""Run only inside the verified disposable restore, after loading the V2 project."""
from rpb.adapters.review_tables import tasks,runs
from rpb.adapters.review_protection import pending_chapter
from rpb.adapters.review_worker import ReviewWorker
from rpb.adapters.llm_provider import HTTPProvider,ProviderFailure
from rpb.adapters.local_stream import LocalStream
from run_member_research import embedding,member_provider
import base64,time
def emit(name,b):
    print('ARCHIVE',name,base64.b64encode(b).decode(),flush=True)
def dump(name,obj):
    emit(name,json.dumps(obj,ensure_ascii=False,indent=2).encode())
rid=UUID('e0d5de8d-6980-4fc2-a1e8-29e7dcb3b760')
tid=UUID('849c2f2e-bf7a-4b2f-b3bb-8ec0e9a40cc7')
with engine.begin() as conn:
    assert engine.url.query['host']==tmp and tmp.startswith('/tmp/rpb-recovery-')
    assert conn.exec_driver_sql('select inet_server_addr() is null').scalar()
    assert not conn.scalar(sa.select(sa.func.count()).select_from(tasks).where(tasks.c.status.in_(['running','queued'])))
    task=conn.execute(sa.select(tasks).where(tasks.c.id==tid)).mappings().one()
    assert task['project_id']==project and task['run_id']==rid and task['status']=='failed'
    assert str(task['knowledge_version_id'])=='94011136-3fdc-43d2-84e6-57b8a4b03542'
    a=task['data']
    assert a['config']['base_url']=='http://127.0.0.1:8000/v1'
    state=conn.scalar(sa.select(runs.c.data).where(runs.c.id==rid))
    assert original['revision']==original['confirmed_revision']==a['outline_revision']
    ch=pending_chapter(original['chapters'][0])
    assert ch['id']==str(task['chapter_id'])
    ch['revision']=a['chapter_revision']
    state.update(outline=original,chapters={ch['id']:ch},current_final_id=None,finals={})
    conn.execute(runs.update().where(runs.c.id==rid).values(data=state))
    conn.execute(tasks.update().where(tasks.c.id==tid).values(status='queued'))
store=app.state.review_store
job=store.claim()
if not job:
    with engine.connect() as conn:
        print('claim error',conn.scalar(sa.select(tasks.c.data).where(tasks.c.id==tid))['error']['code'])
    raise RuntimeError('claim failed')
assert job['id']==str(tid) and job['operation']=='chapter'
print('restored failed task',job['id'],job['knowledge_version_id'])
model=member_provider()
old=HTTPProvider.request
read=LocalStream.read
calls=[]
def request(self,url,path,secret,protocol,api_version,payload,*args,**kwargs):
    assert url in ('http://127.0.0.1:8000','http://127.0.0.1:8000/v1')
    if path=='/chat/completions':
        stage=['write','audit'][len(calls)]
        assert payload['model']=='qwen3.8-27b' and payload['max_tokens']==8192
        assert payload['stream'] and payload['temperature']==0 and payload['reasoning_effort']=='none'
        assert secret not in json.dumps(payload) if secret else True
        calls.append(stage)
        emit(stage+'.wire.json',json.dumps(payload).encode())
        dump(stage+'.request.json',payload)
        print(stage,'started',time.strftime('%T'),flush=True)
    return old(self,url,path,secret,protocol,api_version,payload,*args,**kwargs)
def stream(self,response):
    name=calls[-1]
    start=time.monotonic()
    with (d/(name+'.sse')).open('wb') as f:
        class Tap:
            getheader=response.getheader
            def readline(self,size):
                b=response.readline(size)
                f.write(b)
                return b
        try:
            result=read(self,Tap())
        finally:
            f.flush()
            emit(name+'.sse',(d/(name+'.sse')).read_bytes())
    dump(name+'.response.json',result)
    choice=result['choices'][0]
    emit(name+'.txt',choice['message']['content'].encode())
    print(name,choice['finish_reason'],self.chars,result['usage']['prompt_tokens'],result['usage']['completion_tokens'],round(time.monotonic()-start,2),flush=True)
    return result
HTTPProvider.request=request
LocalStream.read=stream
try:
    ReviewWorker(store,base/'knowledge-files',embedding,model).execute(job)
except ProviderFailure as error:
    print('worker rejected',error.code)
    if len(calls)!=2:raise
assert calls==['write','audit']
