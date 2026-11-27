"""Explicit evaluator using normal application APIs/workers in the isolated Project."""
import json,os,sys,time,uuid,signal,re
from pathlib import Path
from contextlib import contextmanager
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from compatibility_probe import DEADLINE,MODEL,BASE,OUT,START
from real_runtime import BudgetHTTP
from graph_budget import graph_parameters, require_graph_budget
import prepare_project
prepare_project.BIN=Path(json.loads((Path.home()/'.rpb-eval/rpb-db-research-1106/target.json').read_text())['binary_dir'])
from prepare_project import DB,BASE as LOCAL,pg,save,create_demo,ensure_account
from rpb.adapters.llm import LLMStore
from rpb.adapters.llm_worker import LLMWorker
from rpb.adapters.paper_retrieval import PaperRetrieval
from rpb.adapters.run_worker import RunWorker
ROOT=Path(__file__).resolve().parents[2]
STATE=LOCAL/'evaluation.local.json'

def check_time():
 if time.time()<START:raise TimeoutError('Authorized evaluation window has not started')
 if time.time()>=DEADLINE-5:raise TimeoutError('Authorized evaluation time limit reached')

@contextmanager
def environment(*, local_configuration=False):
 if not local_configuration:check_time()
 if (DB/'data/postmaster.pid').exists():raise RuntimeError('Database already running')
 pg('pg_ctl','-D',str(DB/'data'),'-l',str(DB/'postgres.log'),'-o',f"-k {DB} -h '' -p 5432 -c timezone=UTC",'-w','start')
 try:
  keyfile=LOCAL/'evaluation.key'
  if not keyfile.exists():
   fd=os.open(keyfile,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
   with os.fdopen(fd,'wb') as f:f.write(Fernet.generate_key())
  key=keyfile.read_bytes();app,engine=create_demo(DB/'target.json',8765,key)
  try:
   with TestClient(app) as client:
    def csrf():
     return {'Origin':'http://127.0.0.1:8765','X-CSRF-Token':client.get('/api/v1/auth/csrf').json()['data']['csrf_token']}
    ensure_account(client,csrf,json.loads((LOCAL/'account.local.json').read_text()))
    yield client,csrf,app,engine,key
  finally:engine.dispose()
 finally:pg('pg_ctl','-D',str(DB/'data'),'-m','fast','-w','stop')

class API:
 def __init__(self,c,h,*,local_configuration=False):
  self.c=c;self.h=h;self.local_configuration=local_configuration
 def call(self,method,path,body=None,key=None):
  if self.local_configuration:
   allowed=(method=='POST' and path=='/api/v1/me/llm-configs') or (method=='GET' and re.fullmatch(r'/api/v1/me/llm-configs/[0-9a-f-]{36}',path))
   if not allowed:raise RuntimeError('Only local configuration read/create is allowed')
  else:check_time()
  headers=self.h()
  if method!='GET':headers['Idempotency-Key']=('research-'+key) if key else str(uuid.uuid4())
  r=self.c.request(method,path,headers=headers,json=body)
  if r.status_code>=400:
   print('API failure',method,path,r.status_code,r.text[:3000],flush=True);r.raise_for_status()
  return r.json()['data']
 def get(self,path):return self.call('GET',path)
 def post(self,path,body,key=None):return self.call('POST',path,body,key)
 def classify(self,root,source):
  path=root+'/material-sources/'+source+'/classification';v=self.get(path)
  return self.post(path+'/confirm',dict(expected_revision=v['revision'],content_revision=v['source']['content_revision'],classification='public',basis='Public arXiv evaluation corpus; user authorized evaluation',explicit_confirmation=True))
 def confirm(self,url):
  run=self.get(url);wait=run['waiting_items'][0];proof=wait['confirmation']
  if not proof:raise RuntimeError('Waiting item has no confirmation: '+json.dumps(wait))
  if proof.get('risks'):raise RuntimeError('New risks require inspection: '+json.dumps(proof['risks']))
  return self.post(url+'/waiting-items/'+wait['id']+'/confirm',dict(expected_revision=wait['revision'],subject_revision=proof['subject_revision'],candidate_revision=proof['candidate_revision'],confirmation_token=proof['confirmation_token'],acknowledged_risk_ids=[]))
 def candidates(self,url):return self.get(url+'/candidates')['items']

def embedding_factory(permit):
 from rpb.adapters.local_embeddings import LocalEmbeddings
 check_time()
 env={k:v for k,v in os.environ.items() if not k.startswith('RPB_') and k!='DATABASE_URL'}
 env.update(RPB_EMBEDDING_MODEL_DIR=str(LOCAL.parent/'models/multilingual-e5-base'),RPB_EMBEDDING_WEIGHTS_SHA256='a18a44fad1d0b46ded15928144138cff1135d5cc8233bdd90be5f18822de09a7',HF_HUB_OFFLINE='1',TRANSFORMERS_OFFLINE='1')
 return LocalEmbeddings([str(ROOT/'embedding-runtime/.venv/bin/python'),str(ROOT/'embedding-runtime/worker.py')],env,permit,timeout=min(120,max(1,DEADLINE-time.time()-5)))

def execute_stage(stage):
 local_configuration=stage=='prepare_graph_output'
 with environment(local_configuration=local_configuration) as (c,h,app,engine,key):
  api=API(c,h,local_configuration=local_configuration);state=json.loads(STATE.read_text()) if STATE.exists() else {}
  root='/api/v1/projects/'+json.loads((LOCAL/'project.local.json').read_text())['project_id']
  http=BudgetHTTP()
  binding=None
  if state.get('online_source')=='openalex':
   from fixed_openalex import FixedOpenAlex
   binding=FixedOpenAlex(state['binding_path'],state['binding_sha256'])
  def candidate_version(item):
   return binding.resolve(item['metadata'])['arxiv_version'] if binding else item['metadata']['arxiv_id']
  if stage=='setup':
   if 'config_id' not in state:
    cfg=api.post('/api/v1/me/llm-configs',dict(name='Evaluation Qwen vLLM',provider='custom',protocol='openai_chat',base_url=BASE+'/v1',secret={'operation':'set','value':'local-eval-no-auth'},parameters={'temperature':0,'max_output_tokens':4096},timeout_seconds=90,model_context_windows={MODEL:262144}),'eval56-config-v1')
    state['config_id']=cfg['id'];save(STATE,state)
   path='/api/v1/me/llm-configs/'+state['config_id']
   api.post(path+'/test',{'model_id':MODEL},'eval56-test-v1')
   assert LLMWorker(LLMStore(app.state.term_store.account,key),http).run_once()
   cfg=api.get(path);(OUT/'configured-model.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n')
   state['selection']=dict(source='user',config_id=state['config_id'],model_id=MODEL);save(STATE,state)
   if 'source_id' not in state:
    src=api.post('/api/v1/me/data-source-configs',dict(name='Evaluation arXiv',provider='arxiv',base_url='https://export.arxiv.org/api',access_mode='anonymous',enabled=True),'eval56-source-v1')
    state['source_id']=src['id'];save(STATE,state)
   w=api.get(root+'/construction-workspace');api.classify(root,w['topic_source']['source_id'])
   query='id:2404.16130 OR id:2307.03172 OR id:2401.15391 OR id:2412.10079'
   term=api.post(root+'/construction-workspace/search-terms',{'query':query},'eval56-term-v1')
   api.post(root+'/construction-workspace/search-terms/'+term['id']+'/confirm',dict(expected_revision=term['revision'],confirmation_token=term['confirmations'][0]['confirmation_token'],acknowledged_risk_ids=[]),'eval56-term-confirm-v1')
   state['term']=term;save(STATE,state)
   print('Configured real model and exact-ID retrieval term',flush=True)
  elif stage=='configure_nonreasoning':
   url=root+'/construction-runs/'+state['run_id'];run=api.get(url)
   assert run['status']=='waiting_user' and run['phase']=='analysis'
   api.post(url+'/cancel',dict(expected_revision=run['revision'],attempt_id=run['task']['attempt_id']))
   state.setdefault('previous_runs',[]).append(state.pop('run_id'))
   state.pop('dedup_confirmed',None);state.pop('processed',None)
   cfg=api.post('/api/v1/me/llm-configs',dict(name='Evaluation Qwen no reasoning',provider='custom',protocol='openai_chat',base_url=BASE+'/v1',secret={'operation':'set','value':'local-eval-no-auth'},parameters={'temperature':0,'max_output_tokens':4096,'custom_params':{'reasoning_effort':'none'}},timeout_seconds=120,model_context_windows={MODEL:262144}),'eval56-config-nothinking')
   state['config_id']=cfg['id'];state['selection']=dict(source='user',config_id=cfg['id'],model_id=MODEL)
   state['restart_epoch']='no-reasoning-v1';save(STATE,state)
   api.post('/api/v1/me/llm-configs/'+cfg['id']+'/test',{'model_id':MODEL},'eval56-nothinking-test')
   assert LLMWorker(LLMStore(app.state.term_store.account,key),http).run_once()
   print('Created tested nonreasoning config; prior failed Run cancelled normally',flush=True)
  elif stage=='restart_processing':
   # The failed Run has a committed running lease; do not fabricate a resume.
   # Preserve its diagnostic snapshot, cancel through the normal API, start a new Run.
   url=root+'/construction-runs/'+state['run_id'];run=api.get(url)
   assert run['phase']=='processing' and run['status']=='running'
   api.post(url+'/cancel',dict(expected_revision=run['revision'],attempt_id=run['task']['attempt_id']))
   state.setdefault('previous_runs',[]).append(state.pop('run_id'))
   state.pop('dedup_confirmed',None);state['restart_epoch']='normalized-v1';save(STATE,state)
   print('Cancelled interrupted processing Run through normal API; retained diagnostic evidence',flush=True)
  elif stage=='prepare_graph_output':
   # Create a separate next-Run configuration; preserve the failed Run and its selection.
   current=api.get('/api/v1/me/llm-configs/'+state['config_id'])
   params=graph_parameters(current['parameters'])
   cfg=api.post('/api/v1/me/llm-configs',dict(name='Evaluation graph output 8192',provider='custom',protocol='openai_chat',base_url=BASE+'/v1',secret={'operation':'set','value':'local-eval-no-auth'},parameters=params,timeout_seconds=current['timeout_seconds'],model_context_windows={MODEL:262144}),'eval56-graph-output8192-v1')
   state['next_graph_selection']=dict(source='user',config_id=cfg['id'],model_id=MODEL)
   save(STATE,state)
   (ROOT/'docs/workorders/evidence/task056_real_eval/output8192/next-graph-config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n')
   print('Prepared separate 8192 graph config; existing Run unchanged; connection test and new Run required',flush=True)
  elif stage=='test_graph_output':
   selection=state['next_graph_selection']
   path='/api/v1/me/llm-configs/'+selection['config_id']
   api.post(path+'/test',{'model_id':MODEL},'eval56-graph8192-test-'+OUT.name)
   assert LLMWorker(LLMStore(app.state.term_store.account,key),http).run_once()
   cfg=api.get(path);require_graph_budget(cfg)
   (OUT/'tested-graph-config.json').write_text(json.dumps(cfg,ensure_ascii=False,indent=2)+'\n')
   assert cfg['connection_status']=='available'
   print('8192 configuration connection test passed',flush=True)
  elif stage=='select_graph_output':
   # Local orchestration checkpoint only; the next normal Run captures a fresh config.
   old=api.get(root+'/construction-runs/'+state['run_id'])
   assert old['status']=='failed'
   selection=state['next_graph_selection']
   cfg=api.get('/api/v1/me/llm-configs/'+selection['config_id'])
   require_graph_budget(cfg)
   assert cfg['connection_status']=='available'
   (OUT/'old-run-before-new-selection.json').write_text(json.dumps(old,ensure_ascii=False,indent=2)+'\n')
   state.setdefault('previous_runs',[]).append(state.pop('run_id'))
   for field in ('dedup_confirmed','processed','analyzed','knowledge_version_id'):state.pop(field,None)
   state['selection']=selection;state['config_id']=selection['config_id']
   state['restart_epoch']='graph8192-'+OUT.name;save(STATE,state)
   print('Selected tested 8192 config for next Run; old failed Run unchanged',flush=True)
  elif stage=='retrieve':
   if 'run_id' not in state:
    terms=state.get('terms',[state['term']]);data=api.post(root+'/construction-runs',dict(selected_terms=[dict(term_id=term['id'],confirmed_revision=term['revision']) for term in terms],retrieval_range=dict(published_from=None,published_until=None),result_limit_per_source=state.get('result_limit',20),model_selection=state['selection']),'eval56-run-'+state.get('restart_epoch','v1'))
    state['run_id']=data['run']['id'];save(STATE,state)
   assert RunWorker(app.state.run_store,PaperRetrieval()).run_once()
   url=root+'/construction-runs/'+state['run_id']
   run=api.get(url);(OUT/'run-retrieved.json').write_text(json.dumps(run,ensure_ascii=False,indent=2)+'\n')
   items=api.candidates(url);(OUT/'candidates-retrieved.json').write_text(json.dumps(items,ensure_ascii=False,indent=2)+'\n')
   print('Retrieval',run['state'] if 'state' in run else run.get('status'),len(items),flush=True)
   if run.get('status') != 'waiting_user':
    raise RuntimeError('Retrieval did not reach confirmation; inspect retained run-retrieved.json')
  elif stage=='process':
   from rpb.adapters.pdf_processing import PDFProvider
   from rpb.adapters.paper_processing import ProcessingWorker
   import hashlib
   url=root+'/construction-runs/'+state['run_id']
   items=api.candidates(url)
   manifest=json.loads((ROOT/'evaluations/research_rag_v1/corpus.json').read_text())
   expected={p['arxiv_version']:p for p in manifest['papers']}
   assert {candidate_version(i) for i in items}==set(expected)
   if binding:
    mapped=binding.validate_candidates(items)
    (OUT/'candidate-pdf-bindings.json').write_text(json.dumps(mapped,ensure_ascii=False,indent=2)+'\n')
   if not state.get('dedup_confirmed'):
    api.confirm(url);state['dedup_confirmed']=True;save(STATE,state)
   for item in api.candidates(url):
    api.classify(root,item['id'])
    api.call('PATCH',url+'/candidates/'+item['id'],dict(expected_revision=item['revision'],screening=dict(valid=True,reason='Included by user-authorized fixed evaluation corpus; not a model quality judgment')))
   api.confirm(url)
   class FrozenPDF(PDFProvider):
    def prepare(self,sources,authorize):
     if binding:
      from rpb.adapters.pdf_processing import parse_pdf
      return binding.prepare(sources,authorize,LOCAL/'corpus',LOCAL/'normalized'/state['run_id'],parser=lambda raw:parse_pdf(raw,engine=self.engine,runner=self.runner))
     from text_normalization import prepare_text
     result=super().prepare(sources,authorize)
     source=next((s for s in sources if s['id']==result.get('source_id')),None)
     if source:
      version=source['metadata']['arxiv_id']
      result=prepare_text(result,LOCAL/'normalized'/state['run_id'],version)
     return result
    def download(self,link,authorize):
     version=link.rsplit('/',1)[-1].removesuffix('.pdf')
     if version not in expected:raise RuntimeError('Unexpected source PDF '+link)
     paper=expected[version]
     with authorize():
      raw=(LOCAL/'corpus'/paper['pdf_file']).read_bytes()
      if hashlib.sha256(raw).hexdigest()!=paper['pdf_sha256']:raise RuntimeError('Frozen PDF digest mismatch')
      return raw
   assert ProcessingWorker(app.state.run_store,FrozenPDF()).run_once()
   items=api.candidates(url)
   (OUT/'processed-candidates.json').write_text(json.dumps(items,ensure_ascii=False,indent=2)+'\n')
   for item in items:
    processing=item.get('processing',{})
    if processing.get('status')!='available':raise RuntimeError('PDF processing unavailable '+json.dumps(processing))
    api.classify(root,processing['basis']['document_asset_id'])
   api.confirm(url)
   state['processed']=True;save(STATE,state)
   print('Four real frozen PDFs parsed through ProcessingWorker; ready for analysis',flush=True)
  elif stage=='analyze':
   from rpb.adapters.paper_analysis_worker import AnalysisWorker
   from rpb.adapters.paper_analysis_provider import AnalysisProvider
   url=root+'/construction-runs/'+state['run_id']
   for item in api.candidates(url):
    check_time()
    if item.get('analysis_current'):continue
    api.post(url+'/candidates/'+item['id']+'/analysis/generate',dict(expected_revision=item['revision'],acknowledged_risk_ids=[]))
    assert AnalysisWorker(app.state.run_store,AnalysisProvider(http)).run_once()
    updated=next(i for i in api.candidates(url) if i['id']==item['id'])
    (OUT/('analysis-'+candidate_version(item)+'.json')).write_text(json.dumps(updated,ensure_ascii=False,indent=2)+'\n')
    print('Analysis',candidate_version(item),updated.get('analysis_current'),updated.get('analysis_error'),flush=True)
    if not updated.get('analysis_current'):raise RuntimeError('Real analysis failed; no automatic retry')
   api.confirm(url)
   state['analyzed']=True;save(STATE,state)
   print('Four analyses confirmed under authorized evaluation preparation; ready for ingestion',flush=True)
  elif stage=='build':
   from rpb.adapters.first_publication_worker import FirstPublicationWorker
   from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
   from rpb.adapters.immutable_files import ImmutableFileStore
   url=root+'/construction-runs/'+state['run_id']
   require_graph_budget(api.get(url)['config_snapshot'])
   from reviewed_tables import load_reviewed_tables
   table_source=load_reviewed_tables()
   # Verify actual offline inference before accepting publication work.
   with embedding_factory(__import__('contextlib').nullcontext) as port:
    vector=port.embed('GraphRAG evaluation readiness.')
    assert len(vector)==768
    (OUT/'e5-profile.json').write_text(json.dumps(port.profile,indent=2)+'\n')
   files=LOCAL/'knowledge-files';files.mkdir(exist_ok=True)
   app.state.run_store.files=ImmutableFileStore(files)
   worker=FirstPublicationWorker(app.state.run_store,files,embedding_factory,GraphExtractionProvider(http),table_source=table_source)
   preview=api.get(url+'/ingestion-preview')
   (OUT/'ingestion-preview.json').write_text(json.dumps(preview,ensure_ascii=False,indent=2)+'\n')
   api.confirm(url)
   assert worker.run_once()
   run=api.get(url);project=api.get(root)
   (OUT/'publication-result.json').write_text(json.dumps(dict(run=run,project=project),ensure_ascii=False,indent=2)+'\n')
   version=project['default_knowledge_version_id']
   if not version:raise RuntimeError('Knowledge build did not publish; inspect retained state')
   state['knowledge_version_id']=version;save(STATE,state)
   print('Published real Knowledge Version',version,flush=True)
  elif stage=='dev':
   from run_development import execute
   execute(api,root,app,state,out=OUT,local=LOCAL,embedding=embedding_factory,http=http,check_time=check_time)
  else:raise ValueError(stage)
class EvaluationDeadlineExceeded(BaseException):
 pass

def main(stage):
 if stage=='prepare_graph_output':
  return execute_stage(stage)  # Local configuration only; no model or provider test.
 # A main-thread wall-clock fence also covers local embedding and final commits.
 # The one-shot signal is consumed before environment() cleans up the private DB.
 check_time()
 def expired(signum, frame):
  raise EvaluationDeadlineExceeded('Authorized evaluation time limit reached')
 previous=signal.signal(signal.SIGALRM,expired)
 signal.setitimer(signal.ITIMER_REAL,max(0.001,DEADLINE-time.time()-5))
 try:execute_stage(stage)
 finally:
  signal.setitimer(signal.ITIMER_REAL,0)
  signal.signal(signal.SIGALRM,previous)

if __name__=='__main__':main(sys.argv[1])
