from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime,timezone
from pathlib import Path
import sys,time,json,threading
import client,compare
from rpb.adapters.research_local import MODEL,LocalHTTP,BASE,CONTEXT
from rpb.adapters.research_agent import ResearchAgent
from rpb.adapters.research_agent_prompts import PartialText

D=Path(__file__).resolve().parent
cases=compare.dataset()['cases']
arms=['free','strict']
real_request=client.request
state=threading.local()

lock=threading.Lock()
next_request=0
def tracked(model,body):
    global next_request
    body['reasoning_effort']='low'
    state.totals=[]
    for attempt in range(7):
        with lock:
            time.sleep(max(0,next_request-time.monotonic()))
            next_request=time.monotonic()+12
        try:
            r=real_request(model,body)
            state.totals.append(r['usage']['total_tokens'])
            break
        except client.RemoteError as e:
            if str(e)!='HTTP 429' or attempt==6:raise
            print('429 backoff',attempt,flush=True)
            with lock: next_request=max(next_request,time.monotonic()+22)

    u=r.get('usage',{})
    state.hit=u.get('prompt_cache_hit_tokens',(u.get('input_tokens_details') or {}).get('cached_tokens'))
    state.writes={k:v for k,v in (u.get('input_tokens_details') or {}).items() if 'write' in k}
    return r

def local(path,body=None):
    return LocalHTTP().request(BASE if body is None else BASE+'/v1',path,'local-eval-no-auth','openai_chat','',body,240)

def generate(model,system,content,structured):
    if model!=MODEL:
        return client.generate(model,system,content,structured)
    body=dict(model=model,temperature=0,stream=False,reasoning_effort="none",max_tokens=4096,
              messages=[dict(role="system",content=system),dict(role="user",content=content)])
    if structured:body['response_format']={'type':'json_object'}
    r=local('/chat/completions',body)
    c=r['choices'][0]
    u=r['usage']
    state.hit=(u.get('prompt_tokens_details') or {}).get('cached_tokens')
    return c['message']['content'],dict(finish=c['finish_reason'],model=model,input_tokens=u['prompt_tokens'],output_tokens=u['completion_tokens'])

class Provider(compare.Provider):
    def call(self,stage,system,content):
        state.hit=None
        state.writes={}
        start=datetime.now(timezone.utc).isoformat()
        try:return super().call(stage,system,content)
        finally:self.events[-1].update(start=start,totals=state.totals,cached=state.hit,writes=state.writes)

def run(job):
    model,k,arm=job
    c=cases[k]
    dest=D/'results'/model/arm/(k+'.json')
    dest.parent.mkdir(parents=True,exist_ok=True)
    if dest.exists():return True
    svc=Provider(model)
    start=time.monotonic()
    q=c['question']
    docs=c['docs']
    r=dict(model=model,key=k,question=q,arm=arm,events=svc.events)
    try:
        evidence=[dict(excerpt=t,evidence=dict(id=f"paper-{i}",locator=dict(start_offset=0,end_offset=len(t)))) for i,t in enumerate(docs,1)]
        a=ResearchAgent(svc,"E",{},model,"",(),q)
        a.advisory=True
        a.constraint=arm
        if arm=='free':
            a.memory.questions=[dict(id='q1',need=q,gap='')]
            a.memory.stop='stop'
        else:
            extra=a.plan(evidence,nullcontext,None)
            if extra:
                if arm=='strict':a.plan(evidence,nullcontext,None)
                else:a.memory.stop='limit'
        out=[]
        answer=a.generate({},model,"",(),q,evidence,nullcontext,out.append,record_capacity=None)
        assert out==[answer] and answer.strip()
        refs=[]
        for item in answer.citations:
            src=item['evidence']
            n=int(src['origin_evidence_id'].removeprefix('paper-'))
            x,y=[src['locator'][p+'_offset'] for p in ('start','end')]
            assert 1<=n<=len(docs) and 0<=x<y<=len(docs[n-1]) and docs[n-1][x:y]==item['excerpt']
            refs.append([n,x,y])
        r.update(answer=answer,refs=refs,delivery=a.delivery_summary,seconds=round(time.monotonic()-start,3))
        compare.persist(dest,r)
        print('OK',*job,len(svc.events),r['seconds'],flush=True)
        return True
    except Exception as ex:
        code=str(ex) if isinstance(ex,client.RemoteError) else type(ex).__name__
        print('FAIL',*job,code,flush=True)
        err=D/'failures'
        err.mkdir(exist_ok=True)
        compare.persist(err/f'{model}_{arm}_{k}_{time.time_ns()}.json',dict(**r,error=code))
        return False

if __name__=='__main__':
    client.request=tracked
    compare.generate=generate
    jobs=[('gemini-4-hydrogen',k,arms[(i+j)%2]) for i,k in enumerate(cases) for j in range(2)]
    if not run(jobs[0]):sys.exit(1)
    with ThreadPoolExecutor(max_workers=2) as pool:
        ok=list(pool.map(run,jobs))
    sys.exit(int(not all(ok)))
