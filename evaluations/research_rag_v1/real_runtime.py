"""Bounded evaluator for the explicitly authorized local tunnel."""
from graph_budget import GRAPH_OUTPUT_TOKENS
import hashlib,json,math,threading,time
import fcntl,uuid
from dataclasses import asdict
from contextlib import nullcontext
from pathlib import Path
from rpb.adapters.llm_provider import HTTPProvider,ProviderFailure
from compatibility_probe import BASE,MODEL,DEADLINE,OUT,MAX_CONCURRENCY,START
LOCK_PATH=Path.home()/'.rpb-eval/model-request.lock'

class BudgetHTTP(HTTPProvider):
    lock=threading.BoundedSemaphore(MAX_CONCURRENCY)
    def __init__(self):
        super().__init__({('127.0.0.1',18000)})
        self.counts={}
    def request(self,base_url,path,secret,protocol,api_version,payload,timeout,authorize=nullcontext,response_format='json'):
        if time.time()<START:raise TimeoutError('Authorized evaluation window has not started')
        if base_url.rstrip('/') not in {BASE,BASE+'/v1'}:raise ProviderFailure('CONFIG_CONNECTION_FAILED')
        if not self.lock.acquire(blocking=False):raise RuntimeError('Evaluation concurrency limit reached')
        lockfile=None
        call_id=uuid.uuid4().hex
        started=time.time()
        def event(status,**fields):
            with (OUT/'request-events.jsonl').open('a') as f:
                f.write(json.dumps(dict(id=call_id,time=time.time(),status=status,path=path,**fields),ensure_ascii=False)+'\n')
        try:
            for slot in range(MAX_CONCURRENCY):
                candidate=LOCK_PATH if slot==0 else LOCK_PATH.with_name(LOCK_PATH.name+f'.{slot}')
                opened=candidate.open('a')
                try:fcntl.flock(opened,fcntl.LOCK_EX|fcntl.LOCK_NB)
                except BlockingIOError:
                    opened.close()
                    continue
                except BaseException:
                    opened.close()
                    raise
                lockfile=opened
                break
            if lockfile is None:raise RuntimeError('Another evaluator owns all model request slots')
            left=DEADLINE-time.time()
            if left<=5:raise TimeoutError('Authorized evaluation budget exhausted')
            digest=hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()
            event('started',request_sha256=digest)
            result=super().request(base_url,path,secret,protocol,api_version,payload,min(timeout,max(1,math.floor(left-2))),authorize,response_format)
            with (OUT/'model-calls.jsonl').open('a') as f:
                f.write(json.dumps({'start':started,'end':time.time(),'path':path,'request_sha256':digest,'request':payload,'response':result},ensure_ascii=False)+'\n')
            if path=='/tokenize' and payload is not None:
                mode=payload.get('chat_template_kwargs',{}).get('enable_thinking',True)
                key=json.dumps([payload['model'],payload['messages'],mode],sort_keys=True)
                self.counts[key]=result.get('count')
            if path=='/chat/completions' and payload is not None:
                mode=payload.get('reasoning_effort')!='none'
                key=json.dumps([payload['model'],payload['messages'],mode],sort_keys=True)
                if key in self.counts and result.get('usage',{}).get('prompt_tokens')!=self.counts[key]:
                    raise ProviderFailure('PROVIDER_RESPONSE_INVALID')
            event('completed')
            return result
        except BaseException as exc:
            event('failed',error_type=type(exc).__name__,code=getattr(exc,'code',None))
            raise
        finally:
            if lockfile is not None:lockfile.close()
            self.lock.release()



def graph_probe():
    from rpb.adapters.graph_extraction_provider import GraphExtractionProvider
    config={'protocol':'openai_chat','base_url':BASE+'/v1','api_version':'','parameters':{'temperature':0,'max_output_tokens':GRAPH_OUTPUT_TOKENS},'timeout_seconds':90,'model_context_windows':{MODEL:262144}}
    value=GraphExtractionProvider(BudgetHTTP()).extract_with_report(config,MODEL,'','GraphRAG uses knowledge graphs.',{},nullcontext)
    (OUT/'graph-probe.json').write_text(json.dumps(value,default=asdict,ensure_ascii=False,indent=2)+'\n')
    print('Graph provider accepted real extraction:',json.dumps(value,default=asdict,ensure_ascii=False))
if __name__=='__main__':graph_probe()
