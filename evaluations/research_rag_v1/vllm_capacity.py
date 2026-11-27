"""Evaluation-only verified tokenizer resolver for the one authorized endpoint."""
import hashlib,json
from rpb.adapters.research_capacity import CapacityProof
from rpb.adapters.research_provider import ResearchProvider, SYSTEM
from rpb.adapters.llm_provider import ProviderFailure
from compatibility_probe import BASE,MODEL,OUT

class EvaluatedResearchProvider(ResearchProvider):
    def capacity(self,config,model,history,query,*,secret=None,authorize=None,record_capacity=None,system=SYSTEM):
        if config['base_url'].rstrip('/')!=BASE+'/v1' or config['protocol']!='openai_chat' or model!=MODEL or authorize is None:
            raise ProviderFailure('CONFIG_CONNECTION_FAILED')
        baseline=json.loads((OUT/'compatibility.json').read_text())
        def send(path,body,endpoint=BASE):
            return self.http.request(endpoint,path,secret or '',config['protocol'],config['api_version'],body,config['timeout_seconds'],authorize)
        metadata=send('/v1/models',None)
        matching=[m for m in metadata.get('data',[]) if m.get('id')==model]
        if len(matching)!=1 or any(matching[0].get(k)!=baseline['model'].get(k) for k in ('id','root','max_model_len')):
            raise ProviderFailure('CONFIG_CONNECTION_FAILED')
        if send('/version',None)!=baseline['version']:
            raise ProviderFailure('CONFIG_CONNECTION_FAILED')
        if not all(c.get('count_matches') for c in baseline['checks']):
            raise ProviderFailure('CONFIG_CONNECTION_FAILED')
        mode_proof=None
        if config['parameters'].get('custom_params',{}).get('reasoning_effort')=='none':
            mode_proof=json.loads((OUT/'none-template-proof.json').read_text())
            if mode_proof['model']!=baseline['model'] or mode_proof['version']!=baseline['version'] or mode_proof['count']!=mode_proof['usage_prompt_tokens'] or mode_proof['tokenize_chat_template_kwargs']!={'enable_thinking':False}:
                raise ProviderFailure('CONFIG_CONNECTION_FAILED')
        context=matching[0]['max_model_len']
        if type(context)is not int or context<=4096:raise ProviderFailure('CONFIG_CONNECTION_FAILED')
        def count(body):
            if 'response_format' in body and body['response_format'] != {'type':'json_object'}:
                raise ProviderFailure('CONFIG_CONNECTION_FAILED')
            if set(body)-{'response_format','model','messages','stream','temperature','max_tokens','reasoning_effort'} or body['model']!=model:
                raise ProviderFailure('CONFIG_CONNECTION_FAILED')
            token_body={'model':model,'messages':body['messages'],'add_generation_prompt':True}
            if 'reasoning_effort' in body:
                if body['reasoning_effort']!='none':raise ProviderFailure('CONFIG_CONNECTION_FAILED')
                token_body['chat_template_kwargs']={'enable_thinking':False}
            result=send('/tokenize',token_body)
            value=result.get('count')
            if type(value)is not int or value<0 or result.get('max_model_len')!=context:
                raise ProviderFailure('PROVIDER_RESPONSE_INVALID')
            return value
        revision='verified-vllm-chat-v1:'+hashlib.sha256(json.dumps({'model':baseline['model'],'version':baseline['version'],'parameters':config['parameters'],'mode_proof':mode_proof},sort_keys=True).encode()).hexdigest()
        proof=CapacityProof(model,revision,context,8192,1024,count,8192)
        provider=ResearchProvider(self.http,capabilities=lambda c,m:proof)
        return provider.capacity(config,model,history,query,secret=secret,authorize=authorize,record_capacity=record_capacity,system=system)
