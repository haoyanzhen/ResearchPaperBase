import json
import pytest
import qwen_auto as q

c=q.live.client

@pytest.mark.parametrize('key',['','sk-sp-dummy'])
def test_no_plan_fallback(key,monkeypatch):
    monkeypatch.setenv('DASHSCOPE_API_KEY',key)
    monkeypatch.setattr(c,'qwen_key',lambda:pytest.fail('plan fallback'))
    monkeypatch.setattr(c.http.client,'HTTPSConnection',lambda *a,**kw:pytest.fail('network'))
    with pytest.raises(c.RemoteError,match='Local'):
        c.request(c.QWEN,dict(model=c.QWEN),dashscope=True)

def test_service_refusal(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(q.live,'D',tmp_path)
    monkeypatch.setenv('DASHSCOPE_API_KEY','sk-test-dummy')
    monkeypatch.setenv('HTTPS_PROXY','')
    monkeypatch.setattr('builtins.input',lambda *a:pytest.fail('prompt'))
    calls=[]
    class Connection:
        def __init__(self,host,*args,**kw):
            assert host=='dashscope.aliyuncs.com'
        def request(self,method,path,wire,headers):
            assert headers['Authorization']=='Bearer sk-test-dummy'
            calls.append((method,path,json.loads(wire)['model']))
        def getresponse(self):return self
        status=403
        def read(self,*a):return b'not-for-logging'
        def close(self):pass
    monkeypatch.setattr(c.http.client,'HTTPSConnection',Connection)
    assert q.main()==1
    assert calls==[('POST','/compatible-mode/v1/chat/completions',c.QWEN)]
    output=capsys.readouterr().out
    assert 'HTTP 403' in output and 'sk-test-dummy' not in output and 'not-for-logging' not in output

def test_queue(tmp_path,monkeypatch):
    monkeypatch.setattr(q.live,'D',tmp_path)
    monkeypatch.setattr('builtins.input',lambda *a:pytest.fail('prompt'))
    jobs=list(q.pending())
    assert len(set(jobs))==62
    calls=[]
    def save(job):
        m,k,l=job
        calls.append(job)
        path=tmp_path/'results'/m/l/(k+'.json')
        path.parent.mkdir(exist_ok=True,parents=True)
        with path.open('x') as f:json.dump(dict(key=k,model=m,arm=l,question=q.live.cases[k]['question'],answer='ok',refs=[]),f)
        return True
    save(jobs[0])
    monkeypatch.setattr(q.live,'run',save)
    assert q.main()==0 and calls==jobs
    assert q.main()==0 and calls==jobs
    next(tmp_path.glob('results/*/*/*.json')).write_text('invalid')
    with pytest.raises(ValueError):q.main()

def test_single_and_batch_lock(tmp_path,monkeypatch):
    import single
    monkeypatch.setattr(q.live,'D',tmp_path)
    monkeypatch.setattr(single.sys.stdin,'isatty',lambda:True)
    monkeypatch.setattr('builtins.input',lambda *a:pytest.fail('prompt'))
    calls=[]
    def run(job):
        calls.append(job)
        with pytest.raises(BlockingIOError):q.main()
        return True
    monkeypatch.setattr(q.live,'run',run)
    with pytest.raises(SystemExit):single.main('lantern1','guided')
    with pytest.raises(SystemExit):single.main('other','free')
    assert single.main('lantern1','strict')==0
    assert calls==[(c.QWEN,'lantern1','strict')]
