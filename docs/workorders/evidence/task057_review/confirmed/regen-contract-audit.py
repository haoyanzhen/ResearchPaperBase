from pathlib import Path
from pypdf import PdfReader
from hashlib import sha256
import json, re,logging
logging.getLogger('pypdf').setLevel(logging.ERROR)
root=Path('docs/workorders/evidence'); d=root/'task057_review/confirmed/live'
read=lambda p:json.loads(p.read_text())
x=read(d/'observations.json'); base=read(root/'task057_review/milestone/observations.json')
accepted=read(d/'accepted.json')
assert x['previous']==base['manual'] and x['run']==base['run_id']==accepted['run'] and x['version']==base['version']==accepted['version']
assert x['task']['task_id']==accepted['task']['task_id'] and x['task']['execution_status']=='succeeded'
a=x['previous']; b=x['current']
assert a['id']==b['id'] and a['revision']!=b['revision'] and a['content']['content']!=b['content']['content'] and a['content']['content_state']=='manual_edit' and b['content']['content_state']=='agent_draft'
assert a['trace']['source_action']=='Review.EditChapter' and a['trace']['actor_id']
assert b['trace']['source_action']=='Review.GenerateChapter' and b['trace']['actor_id'] is None and b['trace']['at']>a['trace']['at'] and b['trace']['content_revision']==b['revision']
assert b['review_history'][:-1]==a['review_history'] and b['review_history'][-1]['content_revision']==b['revision']
calls=[json.loads(i) for i in (d/'model-calls.jsonl').read_text().splitlines() if json.loads(i)['path']=='/chat/completions']
assert len(calls)==2 and all(i['request']['model']==i['response']['model']==x['model']=='qwen3.8-27b' and i['response']['choices'][0]['finish_reason']=='stop' for i in calls)
m=read(root/'task056_real_eval/joint-20261126/membership-audit.json')['papers']
assert len(x['citations'])==len(b['evidence']) and {int(n) for n in re.findall(r'\[(\d+)\]',b['content']['content'])}==set(range(1,len(b['evidence'])+1))
for name,h in x['downloaded'].items():
 pdf=root/'task056_real_eval/blind-20261121/sources'/f'{name}.pdf'; assert sha256(pdf.read_bytes()).hexdigest()==h
 pages=[(n,t+'\n') for n,p in enumerate(PdfReader(pdf).pages,1) if (t:=p.extract_text()).strip()]
 assert sha256(''.join(t for _,t in pages).encode()).hexdigest()==m[name]['text_sha256']
 loc={}; offset=0
 for n,t in pages: loc[n]=(offset,t); offset+=len(t)
 for i,ref in enumerate(x['citations']):
  if ref['paper']!=name: continue
  assert ref['id']==b['evidence'][i]['id'] and ref['source_revision']==m[name]['text_revision'] and ref['pdf_sha256']==h
  start,text=loc[ref['page']]; s=ref['start']-start;e=ref['end']-start
  assert 0<=s<e<=len(text) and text[s:e]==ref['quote']
assert set(x['downloaded'])=={r['paper'] for r in x['citations']} and not x['page_errors']
print('PASS', a['revision'], b['revision'], len(x['citations']),x['downloaded'],[(c['request']['model'], c['response']['choices'][0]['finish_reason']) for c in calls])
