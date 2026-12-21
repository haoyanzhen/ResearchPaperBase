import pytest
import daily as d
import json

def test_cap_restart_and_isolation(tmp_path):
    calls=[]
    def send(model,body): calls.append(model)
    budget=d.Budget(tmp_path,send,0)
    with pytest.raises(ValueError):budget('qwen4-max',{})
    for _ in range(20):budget(d.MODEL,dict(model=d.MODEL))
    with pytest.raises(d.live.client.RemoteError):
        d.Budget(tmp_path,send,0)(d.MODEL,dict(model=d.MODEL))
    assert calls==[d.MODEL]*20

def test_stop_429(tmp_path):
    def send(*args):raise d.live.client.RemoteError('HTTP 429')
    budget=d.Budget(tmp_path,send,0)
    with pytest.raises(d.live.client.RemoteError,match='Provider stop'):
        budget(d.MODEL,dict(model=d.MODEL))
    assert budget.blocked and budget.used==1
    assert d.Budget(tmp_path,send,0).blocked

def test_resume(tmp_path,monkeypatch):
    monkeypatch.setattr(d.live,'D',tmp_path)
    jobs=list(d.pending())
    assert len(jobs)==62
    def save(job):
        m,k,l=job
        dest=tmp_path/'results'/m/l/(k+'.json')
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open('x') as f: json.dump(dict(key=k,arm=l,model=m,question=d.live.cases[k]['question'],answer='ok',refs=[]),f)
        return True
    save(jobs[0])
    assert list(d.pending())==jobs[1:]
    budget=d.Budget(tmp_path,None)
    budget.used=15
    monkeypatch.setattr(d.live,'run',save)
    assert d.resume(budget)==0 and list(d.pending())==jobs[1:]
    budget.used=0
    assert d.resume(budget)==0 and not list(d.pending())
    assert d.resume(budget)==0

def test_refusal(monkeypatch,tmp_path):
    monkeypatch.setattr(d.live,'D',tmp_path)
    calls=[]
    monkeypatch.setattr(d.live,'run',lambda job:calls.append(job))
    assert d.resume(d.Budget(tmp_path,None))==1 and len(calls)==1

def test_wire(tmp_path,monkeypatch):
    calls=[]
    def send(model,body):
        calls.append((model,body['reasoning_effort']))
        return dict(usage=dict(total_tokens=41))
    monkeypatch.setattr(d.live,'real_request',d.Budget(tmp_path,send,0))
    d.live.tracked(d.MODEL,dict(model=d.MODEL))
    assert calls==[(d.MODEL,'low')] and d.live.state.totals==[41]

def test_midnight(tmp_path,monkeypatch):
    monkeypatch.setattr(d,'today',lambda:'2026-12-19')
    budget=d.Budget(tmp_path,None)
    monkeypatch.setattr(d.time,'sleep',lambda _:monkeypatch.setattr(d,'today',lambda:'2026-12-20'))
    with pytest.raises(d.live.client.RemoteError,match='Pacific date changed'):
        budget(d.MODEL,dict(model=d.MODEL))
    assert budget.used==0 and not budget.path.exists()
