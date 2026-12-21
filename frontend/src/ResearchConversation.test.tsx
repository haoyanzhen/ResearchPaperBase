import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import * as stream from './researchStream';
import { ResearchConversation } from './ResearchConversation';

const denied = () => Object.assign(new Error('unavailable'), { code: 'PERMISSION_RESOURCE_UNAVAILABLE' });
const ref = {id:'e',asset_id:'p',knowledge_version_id:'v',text_source_kind:'abstract_fallback'};
function setup(
  revoked: boolean | string = false,
  delayed = false,
  parentDelayed = false,
  numbered = false,
  state: 'regular' | 'running' | 'fallback' = 'regular',
  material = false,
  sourceOverrides: {id?: string; project_id?: string; knowledge_version_id?: string} = {},
) {
 let reject!: (error: unknown) => void;
 const failed=vi.fn();
 const sourceRef = material ? {...ref, asset_kind:'material', text_source_kind:'material_text'} : ref;
 const api=vi.fn(async (url: string) => {
  if(url.includes('/evidence/')) {
   if(delayed) return new Promise((_,r)=>{reject=r;});
   if(numbered) return {...sourceRef, origin_evidence_id:'parent', locator:{start_offset:18,end_offset:23},excerpt:'a\n  b',resolution:{integrity:'verified'}};
   throw denied();
  }
  if(url.includes('/papers/')) return {id:'p',project_id:'p',knowledge_version_id:'v',title:'Pinned paper',metadata:{authors:[],abstract:''},document_refs:[],graph_refs:[]};
  if(url.includes('/materials/') && url.includes('/file-access')) return {download_url:'/original-v',filename:'pinned.pdf'};
  if(url.includes('/materials/')) return {id:'p',project_id:'p',knowledge_version_id:'v',title:'Pinned material',document_refs:['d'],graph_refs:[],...sourceOverrides};
  if(url.endsWith('/research-sessions/s')) { if(parentDelayed) return new Promise((_,r)=>{reject=r;}); if(revoked) throw Object.assign(denied(), {code: typeof revoked === 'string' ? revoked : 'PERMISSION_RESOURCE_UNAVAILABLE'}); return {id:'s'}; }
  if(url.endsWith('model-options')) return {items:[]};
  if(url.endsWith('model-selection')) return {selection:null,valid:false};
  return {classification:'public',confirmation_status:'confirmed',source:{content_revision:'c'},revision:'r'};
 });
 const envelope=vi.fn(async()=>({data:{items:[{id:'t',knowledge_version_id:'v',user_message:{id:'u',text:'retained question'},attempts:[{id:'a',revision:'r',status:state === 'running' ? 'running' : 'succeeded',accepted_text:state === 'running' ? null : state === 'fallback' ? '回答未通过科学关系核验。与本题直接相关的原文：\nSee [1] in the paper. [1]' : numbered ? 'Conclusion [1]' : 'retained answer',partial_result_ref:null,evidence:[numbered ? {...sourceRef,origin_evidence_id:"parent"} : sourceRef],task:{material_use_notices:[]},confirmations:[]}]}]},meta:{next_cursor:null,has_more:false}}));
 const view=render(<ResearchConversation project={{id:'p',status:'active'}} session={{id:'s',revision:'r'}} actor="a" api={api as never} envelope={envelope as never} write={vi.fn() as never} failed={failed}/>);
 return {view,failed,api,reject:(error:unknown)=>reject(error)};
}

test('opens a research material citation and its original version download', async()=>{
  const {api}=setup(false,false,false,true,'regular',true);
  fireEvent.click(await screen.findByRole('button',{name:'查看引用 [1]'}));
  expect(await screen.findByText('原版本资料：Pinned material')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button',{name:'读取原版文件'}));
  expect(await screen.findByRole('link',{name:'下载已授权原版文件'})).toHaveAttribute('href','/original-v');
  expect(api).toHaveBeenCalledWith('/api/v1/projects/p/materials/p?knowledge_version_id=v',expect.anything());
  expect(api).toHaveBeenCalledWith('/api/v1/projects/p/materials/p/file-access?knowledge_version_id=v&document_asset_id=d',expect.anything());
  expect(api.mock.calls.some(([url])=>url.includes('/papers/'))).toBe(false);
});

test.each([{id:'another-asset'},{project_id:'another-project'},{knowledge_version_id:'new-version'}])(
  'rejects a mismatched research material source %o',
  async (sourceOverrides) => {
    setup(false,false,false,true,'regular',true,sourceOverrides);
    fireEvent.click(await screen.findByRole('button',{name:'查看引用 [1]'}));
    expect(await screen.findByRole('alert')).toHaveTextContent('来源版本或归属不匹配');
    expect(screen.queryByRole('complementary',{name:'引用定位'})).not.toBeInTheDocument();
    expect(screen.getByText(/Conclusion/)).toBeInTheDocument();
  }
);

test('missing original evidence preserves accessible session history', async()=>{
 const {failed,api}=setup();
 fireEvent.click(await screen.findByRole('button',{name:'证据 1（摘要）'}));
 await waitFor(()=>expect(api).toHaveBeenCalledWith('/api/v1/projects/p/research-sessions/s',expect.anything()));
 expect(screen.getByText('retained answer')).toBeInTheDocument();
 expect(failed).not.toHaveBeenCalled();
});

test.each(['PERMISSION_RESOURCE_UNAVAILABLE','AUTH_SESSION_EXPIRED'])('actual session revocation %s clears retained conversation after resource failure',async(code)=>{
 const {failed}=setup(code);
 fireEvent.click(await screen.findByRole('button',{name:'证据 1（摘要）'}));
 await waitFor(()=>expect(failed).toHaveBeenCalledOnce());
 expect(screen.queryByText('retained answer')).not.toBeInTheDocument();
 expect(screen.queryByText('retained question')).not.toBeInTheDocument();
});

test('late original-evidence denial after unmount cannot affect another session',async()=>{
 const {view,failed,reject}=setup(true,true);
 fireEvent.click(await screen.findByRole('button',{name:'证据 1（摘要）'}));
 view.unmount();
 await act(async()=>reject(denied()));
 expect(failed).not.toHaveBeenCalled();
});


test('late parent-session denial after unmount cannot clear a new session',async()=>{
 const {view,failed,api,reject}=setup(true,false,true);
 fireEvent.click(await screen.findByRole('button',{name:'证据 1（摘要）'}));
 await waitFor(()=>expect(api).toHaveBeenCalledWith('/api/v1/projects/p/research-sessions/s',expect.anything()));
 view.unmount();
 await act(async()=>reject(denied()));
 expect(failed).not.toHaveBeenCalled();
});

test('reloaded numbered citation opens its pinned original source with preserved whitespace',async()=>{
 const {api}=setup(false,false,false,true);
 const marker=await screen.findByRole('button',{name:'查看引用 [1]'});
 expect(screen.queryByRole('blockquote')).not.toBeInTheDocument();
 fireEvent.click(marker);
 const original=await screen.findByRole('blockquote');
 expect(original.textContent).toBe('a\n  b');
 expect(screen.getByText('文本范围：18–23')).toBeInTheDocument();
 expect(api).toHaveBeenCalledWith('/api/v1/projects/p/evidence/e?knowledge_version_id=v',expect.anything());
});

test('a streaming insufficient-evidence reply clears retrieval references before reload',async()=>{
 const follow = vi.spyOn(stream, 'followResearch').mockImplementation(async (_task,_actor,_api,_signal,update) => {
   update({text:'本轮证据不足',citations:[],warnings:[],notices:[],status:'running'});
 });
 try {
   setup(false,false,false,false,'running');
   expect(await screen.findByText('本轮证据不足')).toBeInTheDocument();
   expect(screen.queryByRole('button',{name:/证据 1/})).not.toBeInTheDocument();
 } finally { follow.mockRestore(); }
});

test('a literature reference inside the fallback original stays plain text',async()=>{
 setup(false,false,false,true,'fallback');
 expect(await screen.findByRole('button',{name:'查看引用 [1]'})).toBeInTheDocument();
 expect(screen.getAllByRole('button',{name:'查看引用 [1]'})).toHaveLength(1);
 expect(screen.getByText(/See \[1\] in the paper/)).toBeInTheDocument();
});

test('opens each overlap source at its own fragment without losing the pinned graph', async()=>{
  const project = 'project', version = 'pinned-version', paper = 'planet';
  const citation = {id:'origin', asset_id:paper, project_id:project, knowledge_version_id:version, text_source_kind:'full_text'};
  const quote = 'With that precision Earth-sized planets would be detectable.';
  const sourceIds = ['support-1', 'support-2'];
  const api = vi.fn(async(url: string)=>{
    const evidence = url.match(/\/evidence\/([\w-]+)\?knowledge_version_id=pinned-version$/);
    if (evidence) {
      const id=evidence[1], index=sourceIds.indexOf(id);
      return {...citation,id,resolution:{integrity:'verified'},locator:{start_offset:2,end_offset:12},
        excerpt:index>=0 ? quote : 'Initial citation',direction:'undirected',
        target:{fragment_id:index>=0 ? 'frag-'+(index+1) : null},
        endpoint_mentions:[{endpoint:'source',mention_id:'m',quote:'precision',start_offset:2,end_offset:11}]};
    }
    if (url.includes('/papers/')) return {id:paper,project_id:project,knowledge_version_id:version,title:'Transit',metadata:{authors:[],abstract:''},document_refs:[],graph_refs:['n']};
    if (url.endsWith('model-options')) return {items:[]};
    if (url.endsWith('model-selection')) return {selection:null,valid:false};
    return {classification:'public',confirmation_status:'confirmed',source:{content_revision:'c'},revision:'r'};
  });
  const graph={project_id:project,knowledge_version_id:version,
    nodes:[{id:'n',label:'precision',kind:'concept'},{id:'p',label:'planet',kind:'concept'}],
    edges:[{id:'rel',source:'n',target:'p',label:'related_to',direction:'undirected',
      evidence_ids:sourceIds,sealed_edge_ids:['e1','e2']}]};
  const envelope=vi.fn(async(url:string)=>({data:url.includes('/graph?') ? graph : {
    items:[{id:'turn',knowledge_version_id:version,user_message:{id:'u',text:'可探测什么？'},
      attempts:[{id:'a',revision:'r',status:'succeeded',accepted_text:'答案',partial_result_ref:null,evidence:[citation],task:{material_use_notices:[]},confirmations:[]}]}]
  },meta:{next_cursor:null,has_more:false}}));
  render(<ResearchConversation project={{id:project,status:'active'}} session={{id:'s',revision:'r'}} actor="actor"
    api={api as never} envelope={envelope as never} write={vi.fn() as never} failed={vi.fn()}/>);
  fireEvent.click(await screen.findByRole('button',{name:/证据 1/}));
  fireEvent.click(await screen.findByRole('button',{name:'查看原版图谱'}));
  for (const i of [1,2]) {
    fireEvent.click(await screen.findByRole('button',{name:'查看片段来源 '+i}));
    expect(await screen.findByText('来源片段：frag-'+i)).toBeInTheDocument();
    expect(screen.getByRole('blockquote')).toHaveTextContent(quote);
    expect(screen.queryByText(/关系起点|关系终点/)).not.toBeInTheDocument();
    expect(api.mock.calls.filter(([url])=>url.includes('/evidence/support-'+i+'?knowledge_version_id='+version))).toHaveLength(1);
  }
  expect(envelope.mock.calls.filter(([url])=>url.includes('/graph?'))).toHaveLength(1);
});

test('legacy turn lists do not offer inactive controls', async () => {
  setup();
  await screen.findByText('retained answer');
  expect(screen.queryByLabelText('Agent 约束')).not.toBeInTheDocument();
});

test('preserves the chosen level and request identity on a retry after remount', async () => {
  const model = {source:'user', config_id:'config', model_id:'my-model', available:true};
  const api = vi.fn(async (url: string) => url.endsWith('model-options') ? {items:[model]} :
    url.endsWith('model-selection') ? {selection:model, valid:true} : {revision:'r'});
  const envelope = vi.fn(async () => ({data:{items:[], agent_constraint_available:true}, meta:{next_cursor:null, has_more:false}}));
  const write = vi.fn().mockRejectedValueOnce(new Error('断开')).mockResolvedValueOnce({});
  const mount = () => render(<ResearchConversation project={{id:'pc',status:'active'}} session={{id:'s',revision:'r'}}
    actor="a" api={api as never} envelope={envelope as never} write={write} failed={vi.fn()} />);
  const first = mount();
  const control = await screen.findByLabelText('Agent 约束');
  expect(control).toHaveValue('free');
  expect([...control.querySelectorAll('option')].map(o => o.textContent)).toEqual(['自由', '严格']);
  fireEvent.change(control,{target:{value:'strict'}});
  fireEvent.change(screen.getByLabelText('研究问题'),{target:{value:'比较两项工作'}});
  fireEvent.click(screen.getByRole('button',{name:'发送问题'}));
  await screen.findByText('断开');
  first.unmount();
  mount();
  const restored = await screen.findByLabelText('Agent 约束');
  expect(restored).toBeDisabled();
  expect(restored).toHaveValue('strict');
  fireEvent.click(screen.getByRole('button',{name:'重试发送同一问题'}));
  await waitFor(() => expect(restored).toBeEnabled());
  expect(write.mock.calls[0][1]).toMatchObject({agent_constraint:'strict',model_selection:{model_id:'my-model'}});
  expect(write.mock.calls[1]).toEqual(write.mock.calls[0]);
});

test('an old pending guided request keeps its identity without becoming a new option', async () => {
  const body = {expected_revision:'r',text:'旧问题',model_selection:{model_id:'old'},agent_constraint:'guided'};
  sessionStorage.setItem('rpb-research-draft:a:p:old:pending',JSON.stringify({key:'same-key',body}));
  const api = vi.fn(async (url:string) => url.endsWith('model-options') ? {items:[]} : {valid:false});
  const envelope = vi.fn(async () => ({data:{items:[],agent_constraint_available:true},meta:{next_cursor:null,has_more:false}}));
  const write = vi.fn().mockRejectedValueOnce(Object.assign(new Error('已停用'), {status:409}));
  render(<ResearchConversation project={{id:'p',status:'active'}} session={{id:'old',revision:'r'}}
    actor="a" api={api as never} envelope={envelope as never} write={write} failed={vi.fn()} />);
  await screen.findByText(/旧版约束档/);
  expect(screen.queryByRole('option',{name:'约束'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'重试发送同一问题'}));
  await waitFor(() => expect(screen.getByLabelText('Agent 约束')).toHaveValue('free'));
  expect(write).toHaveBeenCalledWith(expect.stringMatching(/messages$/), body, 'same-key', 'a');
  expect(write).toHaveBeenCalledTimes(1);
});

test('a historical guided answer remains labeled without offering guided on new turns', async () => {
  const api = vi.fn(async (url:string) => url.endsWith('model-options') ? {items:[]} : {valid:false});
  const turn = {
    id:'t', knowledge_version_id:'v', user_message:{id:'old',text:'历史问题'},
    attempts:[{id:'a', status:'succeeded', revision:'r', agent_constraint:'guided',
      accepted_text:'历史回答', evidence:[], task:{material_use_notices:[]}, confirmations:[]}],
  };
  const envelope = vi.fn(async () => ({
    data:{items:[turn], agent_constraint_available:true}, meta:{next_cursor:null, has_more:false},
  }));
  const write = vi.fn();
  render(<ResearchConversation project={{id:'p',status:'active'}} session={{id:'history',revision:'r'}}
    actor="a" api={api as never} envelope={envelope as never} write={write} failed={vi.fn()} />);
  expect(await screen.findByText('Agent 约束 · 约束（旧版）')).toBeInTheDocument();
  expect(screen.getByText('历史回答')).toBeInTheDocument();
  const current = screen.getByLabelText('Agent 约束');
  expect(current).toHaveValue('free');
  expect([...current.querySelectorAll('option')].map(o => o.value)).toEqual(['free','strict']);
  expect(write).not.toHaveBeenCalled();
});

test('waits for history, retries classification and checks private access without losing drafts', async () => {
  const model = {source:'user', config_id:'c', model_id:'m', available:true};
  let mode = 'public_only';
  let reject!: (error: Error) => void;
  const classify = vi.fn().mockImplementationOnce(() => new Promise((_, r) => {reject = r;}))
    .mockResolvedValue({classification:'private', confirmation_status:'confirmed', source:{content_revision:'u'}});
  const api = vi.fn(async (url:string) => {
    if (url.endsWith('classification')) return classify();
    if (url.endsWith('material-policy')) return {mode};
    if (url.endsWith('model-options')) return {items:[model]};
    if (url.endsWith('model-selection')) return {selection:model, valid:true};
    return {revision:'r'};
  });
  const write = vi.fn().mockResolvedValue({});
  const turn = {id:'t', knowledge_version_id:'v', user_message:{id:'u',text:'历史问题'},
    attempts:[{id:'a',status:'failed',accepted_text:null,error:{code:'STATE_OPERATION_NOT_ALLOWED',message:'未完成'},
      evidence:[],task:{material_use_notices:[]},confirmations:[]}]};
  const envelope = vi.fn(async () => ({data:{items:[turn]},meta:{next_cursor:null,has_more:false}}));
  render(<ResearchConversation project={{id:'p',status:'active'}} session={{id:'privacy',revision:'r'}}
    actor="a" api={api as never} envelope={envelope as never} write={write} failed={vi.fn()} />);
  await screen.findByText(/请核对历史问题/);
  const draft = screen.getByLabelText('研究问题');
  fireEvent.change(draft,{target:{value:'保留这次追问'}});
  const send = screen.getByRole('button',{name:'发送问题'});
  expect(send).toBeDisabled();
  await act(async () => reject(new Error('读取中断')));
  expect(send).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'重新读取历史问题资料分类'}));
  await waitFor(() => expect(send).toBeEnabled());
  fireEvent.click(send);
  await screen.findByText(/当前项目不允许/);
  expect(draft).toHaveValue('保留这次追问');
  expect(write).not.toHaveBeenCalled();
  mode = 'allow_private';
  fireEvent.click(send);
  await waitFor(() => expect(write).toHaveBeenCalledTimes(1));
  expect(write.mock.calls[0][1].text).toBe('保留这次追问');
});
