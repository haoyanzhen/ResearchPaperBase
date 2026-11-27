import json,subprocess,tarfile,logging,re,hashlib
from pathlib import Path
from pypdf import PdfReader
logging.getLogger("pypdf").setLevel(logging.ERROR)
root=Path('docs/workorders/evidence');p=root/'task057_review';d=p/'manual'; read=lambda path:json.loads(path.read_text()); h=lambda b:hashlib.sha256(b).hexdigest()
scope=read(d/'accepted-scope.json'); rev=read(d/'commit.log')['commit']; git=lambda *args:subprocess.check_output(['git',*args])
assert set(git('diff','--name-only',scope['head'],rev).decode().splitlines())==set(scope['files'])
for file,key in [('source-manifest.json','snapshot_manifest_sha256'),('source.tar.gz','snapshot_archive_sha256')]:assert h((p/'confirmed/final-snapshot'/file).read_bytes())==scope[key]
with tarfile.open(p/'confirmed/final-snapshot/source.tar.gz') as tar:
 for name,digest in scope['files'].items():
  assert h(git('show',rev+':'+name))==digest
  if name.startswith(('backend/','frontend/','scripts/')) or name.endswith('03-03_ui_research_review_appendix.md'):assert h(tar.extractfile(name).read())==digest
base=read(p/'confirmed/live/observations.json')
results=[read(d/k/'observations.json') for k in ['edit','confirm','readback']]
manual=results[0]['chapter']; old=base['current']
assert old['content']['content'].count('白道耀发')==1 and manual['content']['content']==old['content']['content'].replace('白道耀发','白光耀发')
assert old['revision']!=manual['revision'] and not manual['confirmed_revision']
for i,obs in enumerate(results):
 c=obs['chapter']; assert (obs['run'],obs['version'],obs['model'])==(base['run'],base['version'],base['model'])
 assert obs['task_count']==3 and c['id']==old['id'] and c['revision']==manual['revision']==c['trace']['content_revision']
 assert c['content']==manual['content'] and c['trace']==manual['trace'] and c['trace']['source_action']=='Review.EditChapter' and c['trace']['actor_id'] and c['content']['content_state']=='manual_edit'
 assert c['confirmed_revision']==(c['revision'] if i else None)
 assert c['review_history']==old['review_history'] and all(issue['source_revision']==entry['content_revision']!=c['revision'] for entry in c['review_history'] for issue in entry['issues'])
 assert obs['citations']==base['citations'] and obs['downloaded']==base['downloaded'] and not obs['page_errors']
 assert c['evidence']==old['evidence'] and not (d/['edit','confirm','readback'][i]/'model-calls.jsonl').exists()
refs=results[2]['citations']; assert len(refs)==len(manual['evidence'])==len(set(re.findall(r'\[(\d+)\]',manual['content']['content'])))
for name,digest in base['downloaded'].items():
 path=root/'task056_real_eval/blind-20261121/sources'/f'{name}.pdf'; assert h(path.read_bytes())==digest
 pages=[(n,t+'\n') for n,page in enumerate(PdfReader(path).pages,1) if (t:=page.extract_text()).strip()]
 section={}; offset=0
 for n,t in pages: section[n]=(offset,t); offset+=len(t)
 for n,r in enumerate(refs):
  if r['paper']==name:
   start,t=section[r['page']];a,b=r['start']-start,r['end']-start; assert 0<=a<b<=len(t) and t[a:b]==r['quote'] and manual['evidence'][n]['id']==r['id']
issues=old['review_history'][-1]['issues']; assert any('66 white-light flares' in i['description'] and 'No change needed for this paragraph.'==i['suggestion'] for i in issues)
print('verified', rev,len(scope['files']),manual['revision'],len(refs),len(issues),'historical assessment issues')
