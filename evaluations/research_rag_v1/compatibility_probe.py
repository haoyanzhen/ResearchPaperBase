"""Explicit user-authorized, sequential vLLM compatibility probe."""
import datetime, hashlib, json, os, time, urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'docs/workorders/evidence/task056_real_eval'
DEADLINE=datetime.datetime.fromisoformat('2026-11-06T10:12:31+00:00').timestamp()
START=DEADLINE-3600
MAX_CONCURRENCY=1
if os.environ.get('RPB_EVAL_ROUND') in {'round2', 'round3', 'round4', 'round5', 'round6', 'round7', 'round8', 'round9', 'round10', 'round11', 'round12', 'round13', 'table-verification'}:
 OUT=OUT/os.environ['RPB_EVAL_ROUND']
 authorization=json.loads((OUT/'authorization.json').read_text())
 START=authorization['start']
 DEADLINE=authorization['deadline']
 MAX_CONCURRENCY=authorization['max_concurrency']
 assert MAX_CONCURRENCY==5 and authorization['deadline']-authorization['start']==3600
BASE='http://127.0.0.1:18000'
MODEL='qwen3.8-27b'
def call(path,body=None):
 if time.time()<START:raise TimeoutError('Authorized evaluation window has not started')
 remaining=DEADLINE-time.time()
 if remaining<=5:raise TimeoutError('Authorized one-hour budget reached')
 start=time.time();payload=None if body is None else json.dumps(body,ensure_ascii=False).encode()
 req=urllib.request.Request(BASE+path,data=payload,headers={'Content-Type':'application/json'})
 if MAX_CONCURRENCY>1:
  from real_runtime import BudgetHTTP
  endpoint=BASE+'/v1' if path.startswith('/v1/') else BASE
  relative=path[3:] if path.startswith('/v1/') else path
  result=BudgetHTTP().request(endpoint,relative,'','openai_chat','',body,min(90,remaining-2))
 else:
  with urllib.request.urlopen(req,timeout=min(90,remaining-2)) as r:result=json.load(r)
 with (OUT/'compatibility-calls.jsonl').open('a') as f:
  f.write(json.dumps(dict(path=path,start=start,end=time.time(),request_sha256=hashlib.sha256(payload or b'').hexdigest(),request=body,response=result),ensure_ascii=False)+'\n')
 return result

def main():
 models=call('/v1/models'); version=call('/version')
 metadata=next(m for m in models['data'] if m['id']==MODEL)
 results=[]
 for name,messages in [
  ('plain',[{'role':'system','content':'Reply with only OK.'},{'role':'user','content':'Hello.'}]),
  ('history',[{'role':'system','content':'Answer accurately and briefly.'},{'role':'user','content':'请记住暗号 EVAL-B-1106。'},{'role':'assistant','content':'已记住。'},{'role':'user','content':'What was the exact marker?'}]),
  ('json',[{'role':'system','content':'Return valid JSON only.'},{'role':'user','content':'Return an object with status equal to ok and items equal to an empty array.'}])]:
  body=dict(model=MODEL,messages=messages,temperature=0,max_tokens=512,stream=False)
  if name=='json':body['response_format']={'type':'json_object'}
  tokens=call('/tokenize',dict(model=MODEL,messages=messages,add_generation_prompt=True))
  result=call('/v1/chat/completions',body)
  choice=result['choices'][0]
  outcome=dict(name=name,count=tokens.get('count'),usage=result['usage'],finish_reason=choice['finish_reason'],message=choice['message'])
  outcome['count_matches']=tokens.get('count')==result['usage']['prompt_tokens']
  results.append(outcome)
  print(json.dumps(outcome,ensure_ascii=False),flush=True)
  assert outcome['count_matches'], 'tokenizer/chat template mismatch'
 (OUT/'compatibility.json').write_text(json.dumps(dict(model=metadata,version=version,checks=results),ensure_ascii=False,indent=2)+'\n')
if __name__=='__main__':main()
