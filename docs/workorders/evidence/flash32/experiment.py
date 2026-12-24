"""Offline preparation and explicit DeepSeek-only V29 replay. No implicit retries."""
import json,sys,time,hashlib,http.client,os
from urllib.parse import urlsplit
from pathlib import Path
import client
from rpb.adapters import review_generation as g
from rpb.adapters.research_scientific_review import parse_review_json
d=Path(__file__).resolve().parent
r=d.parent/'replay31'
p=r/'trial1/capture'
model='deepseek-flash'
host,key=client.MODELS[model]
assert host=='api.deepseek.com'
def read(f):return json.loads(f.read_bytes())
def save(f,x):f.write_text(json.dumps(x,ensure_ascii=False,indent=2))
def original(name):
 f=p/(name+'.wire.json')
 assert hashlib.sha256(f.read_bytes()).hexdigest()==read(r/'verify/sha256.json')[f.name]
 b=read(f)
 assert b['messages'][0]['content']==(g.CHAPTER_ASSESS if name=='audit' else g.CHAPTER)
 assert b['max_tokens']==8192 and b['temperature']==0 and b.pop('reasoning_effort')=='none'
 b.update(model=model,thinking={'type':'disabled'})
 return b
def payload(b):return json.loads(b['messages'][1]['content'])
def query(b):return json.loads(payload(b)['question'])
a=original('audit')
w=original('write')
assert payload(a)['evidence']==payload(w)['evidence']
source={k:v for group in payload(a)['evidence'] for k,v in group['passages'].items()}
assert len(source)==79
assert query(a)==g.assessment_context(query(w),g.ChapterDraft.model_validate_json((p/'write.txt').read_bytes()))
def send(name,b):
 folder=d/name
 if (folder/'result.json').exists():
  assert read(folder/'request.json')==b
  return read(folder/'result.json')
 folder.mkdir()
 wire=json.dumps(b,ensure_ascii=False).encode()
 assert b['model']==model and b['stream'] and b['response_format']=={'type':'json_object'}
 save(folder/'request.json',b)
 (folder/'wire.json').write_bytes(wire)
 proxy=urlsplit(os.getenv('HTTPS_PROXY',os.getenv('https_proxy','')))
 if proxy.scheme=='http' and proxy.hostname in ('localhost','127.0.0.1'):
  c=http.client.HTTPSConnection(proxy.hostname,proxy.port,timeout=180)
  c.set_tunnel(host,443)
 else:c=http.client.HTTPSConnection(host,timeout=180)
 token=client.credentials()[key]
 assert token.encode() not in wire
 start=time.monotonic()
 try:
  c.request('POST','/chat/completions',wire,{'Authorization':'Bearer '+token,'Content-Type':'application/json'})
  res=c.getresponse()
  print(name,'HTTP',res.status,flush=True)
  if res.status!=200:
   err=res.read(8192)
   try:print('error code',json.loads(err)['error']['code'])
   except Exception:pass
   raise RuntimeError('HTTP '+str(res.status))
  assert res.getheader('Content-Type','').startswith('text/event-stream')
  parts=[];first=None;finish=[];usage=None;done=False;models=set()
  with (folder/'output.sse').open('xb') as f:
   for line in res:
    f.write(line)
    if not line.startswith(b'data:'):continue
    data=line[5:].strip()
    if data==b'[DONE]':done=True;break
    item=json.loads(data)
    models.add(item['model'])
    if item.get('usage'):usage=item['usage']
    for ch in item['choices']:
     assert not ch['delta'].get('reasoning_content')
     if ch.get('finish_reason'):finish.append(ch['finish_reason'])
     if text:=ch['delta'].get('content'):
      if first is None:first=time.monotonic()-start
      parts.append(text)
  result=dict(model=sorted(models),finish=finish,seconds=round(time.monotonic()-start,3),first=round(first,3) if first else None,usage=usage)
  text=''.join(parts);(folder/'output.txt').write_bytes(text.encode())
  print(result,'chars',len(text),flush=True)
  assert done and len(finish)==1 and usage
  save(folder/'result.json',result)
  return result
 finally:c.close()
def validate(name):
 text=(d/name/'output.txt').read_text()
 obj=parse_review_json(text)
 if name=='write':
  draft=g.ChapterDraft.model_validate(obj)
  assert all(x in source for para in draft.paragraphs for x in para.passages)
  return draft
 result=g.ChapterAssessment.model_validate(obj)
 assert all(x in source for issue in result.issues for x in issue.omitted_passages)
 print(name,'schema OK',len(result.issues),'issues')
 return result
if __name__=='__main__':
 assert sys.argv[1] in ('--run','--check')
 if sys.argv[1]=='--run':
  send('fixed',a)
  send('write',w)
 draft=validate('write')
 b=original('audit')
 env=payload(b)
 env['question']=json.dumps(g.assessment_context(query(w),draft),ensure_ascii=False)
 b['messages'][1]['content']=json.dumps(env,ensure_ascii=False)
 if sys.argv[1]=='--run':send('self',b)
 for name,body in [('fixed',a),('write',w),('self',b)]:
  assert read(d/name/'wire.json')==read(d/name/'request.json')==body
  assert read(d/name/'result.json')['finish']==['stop']
  validate(name)
