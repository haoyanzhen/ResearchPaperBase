import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, expect, test, vi } from 'vitest';
import { ReviewRuns } from './ReviewRuns';

const root = '/api/v1/projects/p/review-runs';
const model = {source:'user', config_id:'config', model_id:'27B'};
const reference = {id:'ref', project_id:'p', asset_id:'paper', knowledge_version_id:'old'};
const generated = {content:'已生成 [1]', content_state:'agent_draft'};
const manual = {content:'我的人工修改 [1]', content_state:'manual_edit'};
const preview = {confirmation_token:'proof', affected_items:[], blocked_reasons:[], risks:[]};
const agentTrace = {actor_id:null, at:'2026-11-27T10:00:00Z', source_action:'Review.GenerateChapter', content_revision:'c2'};
const humanTrace = {actor_id:'author', at:'2026-11-27T09:00:00Z', source_action:'Review.EditChapter', content_revision:'c1'};

function setup({paged=false, incomplete=false, generatingBrief=false, legacyBrief=false, confirmed=true, content=manual as typeof manual|null, missingSource=false, conflict=false, confirmConflict=false, applyConflict=false, unavailable=false, finalBlocked=false, finalSaveUnavailable=false, status='active', actor='a'} = {}) {
  const outline = {id:'outline', revision:'o', title:'大纲', abstract_prompt:'摘要', confirmed_revision:confirmed?'o':null,
    chapters:[{id:'c', title:'第一章', key_points:['原文核验'], support_summary:'本章证据有限', risk_codes:['limited']}],
    review_issues:[{id:'i', description:'支撑不足', suggestion:'加入更多独立观测'}]};
  const run = {id:'r', topic:'天文综述', latest_knowledge_version_id:'new', last_execution_knowledge_version_id:'old', lifecycle_status:'waiting_user', tasks:[], outline, revision:'run-1', current_final_id:null as string|null};
  let finalUnavailable = false;
  const finalSources = {outline_revision:'o',chapters:[{chapter_id:'c',revision:'c1'}]};
  const final = {id:'f',revision:'f1',knowledge_version_id:'new',acceptance:'accepted',content:{content:'确切终稿 [1]'},
    references:[reference],citation_issues:[],review_history:[{id:'first-review',content_revision:'f1',knowledge_version_id:'new',
      issues:[{id:'final-issue',description:'请核对段落用词',suggestion:'统一术语'}]}]};
  let chapter = {review_count:paged ? 21 : undefined,id:'c',revision:'c1',review_source_id:undefined as string|undefined,confirmed_revision:null as string|null,knowledge_version_id:content?'old':null, content, trace:content?{...(content.content_state==='agent_draft'?agentTrace:humanTrace),content_revision:'c1'}:null, evidence:content?[reference]:[],
    review_history:content?[{id:'assess',content_revision:'c1',incomplete:incomplete || undefined,issues:incomplete ? [] : [{id:'i',revision:'i1',resolution:'open' as 'open'|'ignored'|'applied',description:'曝光时间需核对',suggestion:'参见第二页',source_revision:'c1'}]}]:[],
    citation_issues:[] as {id:string;description:string;suggestion:string;source_revision:string}[]};
  const api = vi.fn(async (url:string) => {
    if (url.endsWith('model-options')) return {items:[{...model, available:true}]};
    if (url.endsWith('model-selection')) return {valid:true,selection:model};
    if (url === root) return {items:[run]};
    if (url === root+'/r' && generatingBrief) {
      generatingBrief=false;
      return {...run, outline: null, tasks:[{task_id:'initial',target:{type:'review_run',id:'r'},execution_status:'running'}]};
    }
    if (url === root+'/r') return run;
    if (url === root+'/r/brief') return {
      topic:'原主题', scope:'用户范围', requirements:'用户要求', revision:'brief-1', knowledge_version_id:'v-original',
      trace:{...humanTrace,source_action:'Review.Create'}, expanded_brief:legacyBrief ? null :
        {topic:'扩写主题原文',scope:'扩写范围原文',background:'扩写背景原文'},
    };
    if (url === root+'/r/finalization-preview') return {
      revision:'preview-1',source_revisions:finalSources,optional_chapters:[],
      required_chapters:[{chapter_id:'c',confirmed_revision:'c1'}],
      blocked_reasons:finalBlocked?['CHAPTER_SOURCE_RESTRICTED']:[],
    };
    if (url === root+'/r/finals/f') {
      if (finalUnavailable) throw Object.assign(new Error(),{status:404});
      return final;
    }
    if (url === root+'/r/chapters/c') { if (unavailable) throw Object.assign(new Error(), {status:404}); return chapter; }
    if (url.endsWith('/material-sources/c1/classification')) return {revision:'class-1',source:{content_revision:'c1'},classification:'private',confirmation_status:'unconfirmed'};
    if (url.includes('/evidence/ref?knowledge_version_id=old')) {
      if (missingSource) throw Object.assign(new Error(), {status:404});
      return {...reference,asset_kind:'paper',text_source_kind:'full_text',excerpt:'This is the source.',resolution:{integrity:'verified'},locator:{start_offset:10,end_offset:29}};
    }
    if (url.includes('/papers/paper?knowledge_version_id=old')) return {id:'paper',project_id:'p',title:'Original paper',knowledge_version_id:'old',document_refs:['doc']};
    if (url.includes('/papers/paper/file-access?knowledge_version_id=old&document_asset_id=doc')) return {filename:'original.pdf',download_url:'/download/pdf'};
    throw Error(url);
  });
  const write = vi.fn(async (url:string, body:Record<string,unknown>, _key?:string, _actor?:string, method?:string):Promise<unknown> => {
    if (url.endsWith('/finals/f') && method === 'PATCH' && finalSaveUnavailable) {
      finalUnavailable = true;
      run.revision = 'remote';
      throw Object.assign(new Error(), {status:412});
    }
    if (url.endsWith('/complete')) {
      run.lifecycle_status='succeeded';
      run.revision='run-done';
      return run;
    }
    if (url.endsWith('/finalize')) { run.current_final_id='f'; run.revision='run-2'; return {}; }
    if (url.endsWith('/finals/f/review')) {
      final.review_history=[...final.review_history,{id:'second-review',content_revision:'f1',knowledge_version_id:'new',
        issues:[{id:'second-issue',description:'请检查结论范围',suggestion:'限制推论'}]}];
      run.revision='run-3'; return {};
    }
    if (url.endsWith('/chapters/c/source')) { chapter={...chapter,review_source_id:'c1'}; return chapter; }
    if (url.endsWith('/material-sources/c1/classification/confirm')) return {revision:'class-2',source:{content_revision:'c1'},classification:body.classification,confirmation_status:'confirmed'};
    if (url.endsWith('/chapters/c/review')) {
      chapter={...chapter,review_count:paged ? 22 : undefined,review_history:[...chapter.review_history,{id:'independent',content_revision:'c1',incomplete:undefined,issues:[
        {id:'new-issue',revision:'i2',resolution:'open',description:'独立重审意见',suggestion:'限定结论',source_revision:'c1'},
      ]}]};
      return {};
    }
    if (url.endsWith('/outline/action-preview')) return {...preview,risks:[{id:'low',message:'确认本章低支撑风险'}]};
    if (url.endsWith('/outline/confirm')) { outline.confirmed_revision='o'; return outline; }
    if (url.endsWith('/chapters/c/action-preview') && body.action === 'confirm') return preview;
    if (url.endsWith('/chapters/c/confirm')) {
      if (confirmConflict) {
        chapter={...chapter, revision:'remote', content:{content:'另一窗口的新稿',content_state:'manual_edit'}};
        throw Object.assign(new Error(),{status:412});
      }
      chapter={...chapter,confirmed_revision:chapter.revision}; return chapter;
    }
    if (url.endsWith('/chapters/c/action-preview')) return {...preview,affected_items:[{reason:'生成结果会替换人工正文'}]};
    if (url.endsWith('/chapters/c/generate')) { chapter={...chapter,revision:'c2',content:generated,knowledge_version_id:'old',trace:agentTrace,evidence:[reference]}; return {}; }
    if (url.endsWith('/issues/i/resolve')) {
      const applying = body.action === 'apply';
      if (applying && applyConflict) {
        chapter = {...chapter, revision:'remote', content:{content:'另一窗口的正文',content_state:'manual_edit'}};
        throw Object.assign(new Error(),{status:412});
      }
      chapter = {...chapter, review_history: chapter.review_history.map(entry => ({...entry,
        issues: entry.issues.map(issue => ({...issue, revision:'i2', resolution:applying?'applied':'ignored'})),
      }))};
      if (applying) chapter = {...chapter, revision:'c3', confirmed_revision:null,
        content:{content:String(body.replacement_markdown),content_state:'manual_edit'}};
      return chapter;
    }
    if (url.endsWith('/chapters/c') && method === 'PATCH') {
      if (conflict) { conflict=false; chapter={...chapter,revision:'remote',content:{content:'另一个窗口保存的稿件',content_state:'manual_edit'}}; throw Object.assign(new Error(),{status:412}); }
      chapter={...chapter,revision:'c3',confirmed_revision:null,trace:{...humanTrace,content_revision:'c3'},content:{content:String(body.markdown),content_state:'manual_edit'},citation_issues:String(body.markdown).includes('[999]')?
        [{id:'broken',description:'引用标记 [999] 缺少已登记的证据。',suggestion:'核对该标记与原文。',source_revision:'c3'}]:[]}; return chapter;
    }
    throw Error(url);
  });
  const historyPage = async () => ({
    data:{items:[...chapter.review_history].reverse(),total:chapter.review_count ?? 0},meta:{next_cursor:null},
  });
  const props = {historyPage:paged ? historyPage : undefined,project:{id:'p',status,default_knowledge_version_id:'new'},actor,api:api as never,write:write as never,failed:vi.fn()};
  const mount = () => render(<ReviewRuns {...props}/>);
  const view=mount();
  return {api,write,mount,view,open:async()=>{
    fireEvent.click(await screen.findByRole('button',{name:'天文综述'}));
    await screen.findByRole('region',{name:'综述大纲'});
    await waitFor(()=>expect(screen.getByRole('button',{name:'打开输入简报'})).toBeEnabled());
  }};
}
beforeEach(()=>{
  localStorage.clear(); sessionStorage.clear();
  const held = new Set<string>();
  Object.defineProperty(navigator,'locks',{configurable:true,value:{
    async request(id:string,_options:unknown,callback:(lock:object|null)=>Promise<void>) {
      if(held.has(id)) return callback(null);
      held.add(id); try { return await callback({}); } finally { held.delete(id); }
    }
  }});
});

test('low-support confirmation precedes pending chapter and first generation uses the chapter revision',async()=>{
  const s=setup({confirmed:false,content:null}); await s.open();
  expect(screen.getByRole('button',{name:'打开章节 第一章'})).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'确认大纲'}));
  const dialog=await screen.findByRole('dialog',{name:'大纲确认'});
  expect(within(dialog).getByText('确认并开始写作')).toBeDisabled();
  fireEvent.click(within(dialog).getByRole('checkbox'));fireEvent.click(within(dialog).getByText('确认并开始写作'));
  await screen.findByText('大纲已确认');
  expect(s.write).toHaveBeenCalledWith(root+'/r/outline/confirm',{expected_revision:'o',acknowledged_risk_ids:['low'],confirmation_token:'proof'},expect.any(String),'a');
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));await screen.findByText('待写章节');
  expect(screen.queryByLabelText('章节正文')).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'生成章节草稿'}));
  expect(await screen.findByLabelText('章节正文')).toHaveValue(generated.content);
  expect(s.write).toHaveBeenCalledWith(root+'/r/chapters/c/generate',{expected_revision:'c1',acknowledged_risk_ids:[],model_selection:model},expect.any(String),'a');
});

test('saved edits reopen and cancelling regeneration only previews the reviewed revision',async()=>{
  const s=setup({content:generated});await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  expect(await screen.findByText('当前修订审查 · c1')).toBeVisible();
  expect(screen.getByText(/曝光时间需核对/)).toHaveTextContent('参见第二页');
  fireEvent.change(await screen.findByLabelText('章节正文'),{target:{value:manual.content}});
  expect(screen.getByRole('button',{name:'重新生成章节'})).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'保存人工修改'}));
  await screen.findByText('章节修订 c3');expect(screen.getByText('对应旧稿 · c1')).toBeVisible();
  fireEvent.click(screen.getByRole('button',{name:'重新生成章节'}));
  fireEvent.click(await screen.findByRole('button',{name:'保留人工修改'}));
  expect(s.write.mock.calls.map(call=>call[0])).toEqual([root+'/r/chapters/c',root+'/r/chapters/c/action-preview']);
  s.view.unmount();s.mount();
  expect(await screen.findByLabelText('章节正文')).toHaveValue(manual.content);
});

test('explicit replacement shows the new draft and its latest modification record', async () => {
  const s = setup();
  await s.open();
  fireEvent.click(screen.getByRole('button', {name:'打开章节 第一章'}));
  const record = within(await screen.findByRole('region', {name:'当前修改记录'}));
  for (const field of ['人工修改', 'author', humanTrace.at, humanTrace.source_action]) {
    expect(record.getByText(field)).toBeVisible();
  }
  fireEvent.click(screen.getByRole('button', {name:'重新生成章节'}));
  const dialog = await screen.findByRole('dialog', {name:'覆盖人工修改'});
  expect(s.write.mock.calls.map(call => call[0])).toEqual([root+'/r/chapters/c/action-preview']);
  fireEvent.click(within(dialog).getByRole('button', {name:'确认替换人工修改'}));
  await screen.findByText('章节修订 c2');
  expect(s.write).toHaveBeenCalledWith(root+'/r/chapters/c/generate', {
    expected_revision:'c1', model_selection:model, acknowledged_risk_ids:[], confirmation_token:'proof',
  }, expect.any(String), 'a');
  expect(screen.getByLabelText('章节正文')).toHaveValue(generated.content);
  for (const field of ['生成草稿', 'Agent', agentTrace.at, agentTrace.source_action]) {
    expect(record.getByText(field)).toBeVisible();
  }
  expect(record.queryByText(humanTrace.source_action)).toBeNull();
});

test('confirm the saved revision while keeping its editor, review attribution and references', async () => {
  const s = setup({content:generated}); await s.open();
  const path = root+'/r/chapters/c';
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.change(await screen.findByLabelText('章节正文'),{target:{value:manual.content}});
  expect(screen.getByRole('button',{name:'确认章节'})).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'保存人工修改'}));
  await screen.findByText('章节修订 c3');
  fireEvent.click(screen.getByRole('button',{name:'确认章节'}));
  const previewDialog = await screen.findByRole('dialog',{name:'章节确认'});
  expect(previewDialog).toHaveTextContent('第一章 · 章节修订 c3');
  fireEvent.click(within(previewDialog).getByRole('button',{name:'返回章节'}));
  expect(s.write.mock.calls.some(([url])=>url===path+'/confirm')).toBe(false);
  fireEvent.click(screen.getByRole('button',{name:'确认章节'}));
  fireEvent.click(await screen.findByRole('button',{name:'确认当前修订'}));
  await screen.findByText('已确认修订 c3');
  expect(s.write).toHaveBeenCalledWith(path+'/action-preview',{action:'confirm',expected_revision:'c3'},undefined,'a');
  expect(s.write).toHaveBeenCalledWith(path+'/confirm',{expected_revision:'c3',confirmation_token:'proof',acknowledged_risk_ids:[]},expect.any(String),'a');
  expect(screen.getByRole('region',{name:'当前修改记录'})).toHaveTextContent('Review.EditChapter');
  expect(screen.getByText('对应旧稿 · c1')).toBeVisible();
  expect(screen.getByLabelText('章节正文')).toHaveValue(manual.content);
  expect(screen.getByLabelText('查看章节引用 [1]')).toBeVisible();
  expect(screen.queryByRole('button',{name:'确认章节'})).toBeNull();
});

test('stale confirmation opens the new revision without confirming it', async () => {
  const s = setup({confirmConflict:true}); await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.click(await screen.findByRole('button',{name:'确认章节'}));
  fireEvent.click(await screen.findByRole('button',{name:'确认当前修订'}));
  expect(await screen.findByText('章节修订 remote')).toBeVisible();
  expect(screen.getByLabelText('章节正文')).toHaveValue('另一窗口的新稿');
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(screen.getByRole('button',{name:'确认章节'})).toBeEnabled();
  expect(s.write.mock.calls.filter(([url])=>url.endsWith('/confirm'))).toHaveLength(1);
});

test('apply submits the full reviewed editor text and preserves the advice under the prior revision', async () => {
  const s = setup(); await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  const apply = await screen.findByRole('button',{name:'应用建议并保存编辑框正文'});
  expect(apply).toBeDisabled();
  const editor = screen.getByLabelText('章节正文');
  fireEvent.change(editor,{target:{value:'核对后的完整正文 [1]'}});
  expect(screen.getByRole('button',{name:'忽略建议'})).toBeDisabled();
  fireEvent.click(apply);
  await screen.findByText('对应旧稿 · c1');
  expect(screen.getByText('已应用')).toBeVisible();
  expect(editor).toHaveValue('核对后的完整正文 [1]');
  expect(s.write).toHaveBeenCalledWith(root+'/r/chapters/c/issues/i/resolve',
    {expected_revision:'c1', issue_revision:'i1', action:'apply', replacement_markdown:'核对后的完整正文 [1]'},
    expect.any(String),'a');
  expect(s.write.mock.calls).toHaveLength(1);
  expect(screen.queryByRole('button',{name:'应用建议并保存编辑框正文'})).toBeNull();
});

test('register and classify a saved revision before review without sending editor text', async () => {
  const s = setup(); await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  expect(await screen.findByRole('button',{name:'重审当前章节'})).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'为当前章节稿登记资料来源'}));
  fireEvent.click(await screen.findByText('当前章节修订资料分类：尚未确认'));
  const kind = screen.getByLabelText('章节稿分类');
  await waitFor(()=>expect(kind).toBeEnabled());
  fireEvent.change(kind,{target:{value:'public'}});
  fireEvent.change(screen.getByLabelText('分类依据'),{target:{value:'整理自公开论文'}});
  fireEvent.click(screen.getByRole('button',{name:'确认章节稿分类'}));
  await screen.findByText('当前章节修订资料分类：已确认公开');
  fireEvent.click(screen.getByRole('button',{name:'重审当前章节'}));
  await screen.findByText('独立重审意见 限定结论');
  expect(screen.getByLabelText('章节正文')).toHaveValue(manual.content);
  expect(s.write).toHaveBeenCalledWith(root+'/r/chapters/c/source',{expected_revision:'c1'},expect.any(String),'a');
  expect(s.write).toHaveBeenCalledWith(root+'/r/chapters/c/review',
    {expected_revision:'c1',model_selection:model,acknowledged_risk_ids:[]},expect.any(String),'a');
});

test('ignore sends no replacement and keeps the chapter revision and editor text', async () => {
  const s = setup(); await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.click(await screen.findByRole('button',{name:'忽略建议'}));
  await screen.findByText('已忽略');
  expect(screen.getByText('当前修订审查 · c1')).toBeVisible();
  expect(screen.getByLabelText('章节正文')).toHaveValue(manual.content);
  expect(s.write).toHaveBeenCalledWith(root+'/r/chapters/c/issues/i/resolve',
    {expected_revision:'c1',issue_revision:'i1',action:'ignore'},expect.any(String),'a');
});

test('a stale apply keeps the replacement draft for comparison and disables the historical suggestion', async () => {
  const s = setup({applyConflict:true}); await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  const editor = await screen.findByLabelText('章节正文');
  fireEvent.change(editor,{target:{value:'保留这份替换稿 [1]'}});
  fireEvent.click(screen.getByRole('button',{name:'应用建议并保存编辑框正文'}));
  fireEvent.click(await screen.findByRole('button',{name:'读取最新保存稿'}));
  const compare = await screen.findByRole('region',{name:'核对章节修订'});
  expect(compare).toHaveTextContent('另一窗口的正文');
  expect(editor).toHaveValue('保留这份替换稿 [1]');
  expect(screen.queryByRole('button',{name:'应用建议并保存编辑框正文'})).toBeNull();
  expect(s.write.mock.calls.filter(([url])=>url.endsWith('/resolve'))).toHaveLength(1);
});

test('citation reads the original asset version and opens its authorized PDF',async()=>{
  const s=setup();await s.open();fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.click(await screen.findByLabelText('查看章节引用 [1]'));
  const source=await screen.findByRole('complementary',{name:'章节引用原文'});
  expect(within(source).getByText('This is the source.')).toBeVisible();
  expect(within(source).getByText('Original paper')).toBeVisible();
  fireEvent.click(within(source).getByRole('button',{name:'读取章节引用原版文件'}));
  expect(await within(source).findByRole('link',{name:'下载章节引用原版文件'})).toHaveAttribute('href','/download/pdf');
  expect(s.write).not.toHaveBeenCalled();
});

test('an unavailable citation preserves accessible chapter and 412 preserves the unsaved edit',async()=>{
  const s=setup({missingSource:true,conflict:true});await s.open();fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.click(await screen.findByLabelText('查看章节引用 [1]'));
  await screen.findByText('此引用的原版来源暂时不可读。');
  fireEvent.change(screen.getByLabelText('章节正文'),{target:{value:'保留下我的输入 [999]'}});
  expect(screen.getByText(/没有对应的已登记证据/)).toHaveTextContent('[999]');
  fireEvent.click(screen.getByRole('button',{name:'保存人工修改'}));
  await waitFor(()=>expect(screen.getByRole('alert')).toHaveTextContent('修订已变化'));
  expect(screen.getByLabelText('章节正文')).toHaveValue('保留下我的输入 [999]');
  expect(screen.getByRole('button',{name:'保存人工修改'})).toBeDisabled();
  fireEvent.click(screen.getByRole('button',{name:'读取最新保存稿'}));
  const comparison=await screen.findByRole('region',{name:'核对章节修订'});
  expect(within(comparison).getByText('另一个窗口保存的稿件')).toBeVisible();
  expect(s.write).toHaveBeenCalledTimes(1);
  fireEvent.click(within(comparison).getByRole('button',{name:'保留本窗口草稿并继续编辑'}));
  expect(s.write).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole('button',{name:'保存人工修改'}));
  await screen.findByText('章节修订 c3');
  expect(within(screen.getByRole('region',{name:'已保存正文的引用问题'})).getByText(/引用标记/)).toBeVisible();
  expect(s.write).toHaveBeenLastCalledWith(root+'/r/chapters/c',{expected_revision:'remote',markdown:'保留下我的输入 [999]'},undefined,'a','PATCH');
  expect(Object.keys(localStorage).filter(key=>key.includes(':draft:'))).toEqual([]);
});

test('unsaved text restores only after the original chapter is authorized and can be discarded',async()=>{
  const s=setup();await s.open();fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.change(await screen.findByLabelText('章节正文'),{target:{value:'尚未提交的本地修改'}});
  s.view.unmount();
  s.mount();expect(screen.queryByDisplayValue('尚未提交的本地修改')).toBeNull();
  expect(await screen.findByLabelText('章节正文')).toHaveValue('尚未提交的本地修改');
  expect(s.write).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole('button',{name:'放弃未提交草稿'}));
  expect(screen.getByLabelText('章节正文')).toHaveValue(manual.content);
  expect(Object.keys(localStorage).filter(key=>key.includes(':draft:'))).toEqual([]);
});

test.each(['archived','unavailable','other-actor'])('draft remains hidden on %s recovery',async(kind)=>{
  const s=setup();await s.open();fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.change(await screen.findByLabelText('章节正文'),{target:{value:'仅此账号的私有草稿'}});
  s.view.unmount();
  const other=setup({status:kind==='archived'?'archived':'active',unavailable:kind==='unavailable',actor:kind==='other-actor'?'b':'a'});
  if (kind==='archived') expect(await screen.findByLabelText('章节正文')).toBeDisabled();
  if (kind==='unavailable') await screen.findByRole('alert');
  if (kind==='other-actor') { await other.open(); fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'})); await screen.findByLabelText('章节正文'); }
  expect(screen.queryByDisplayValue('仅此账号的私有草稿')).toBeNull();
  expect(other.write).not.toHaveBeenCalled();
  if(kind==='unavailable') expect([...Object.keys(sessionStorage), ...Object.keys(localStorage)].filter(key=>key.includes(':draft:'))).toEqual([]);
});

test('a second window edits its own branch and cannot erase the first window draft',async()=>{
  const s=setup();await s.open();fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.change(await screen.findByLabelText('章节正文'),{target:{value:'窗口甲'}});
  const first=Object.fromEntries(Object.entries(sessionStorage));
  s.view.unmount();sessionStorage.clear();const second=s.mount();
  expect(await screen.findByLabelText('章节正文')).toHaveValue('窗口甲');
  fireEvent.change(screen.getByLabelText('章节正文'),{target:{value:'窗口乙'}});
  fireEvent.click(screen.getByRole('button',{name:'保存人工修改'}));await screen.findByText('章节修订 c3');
  second.unmount();sessionStorage.clear();Object.entries(first).forEach(([k,v])=>sessionStorage.setItem(k,v));
  s.mount();expect(await screen.findByLabelText('章节正文')).toHaveValue('窗口甲');
  expect(within(screen.getByRole('region',{name:'核对章节修订'})).getByText('窗口乙')).toBeVisible();
  expect(s.write).toHaveBeenCalledTimes(1);
});

test('a duplicated tab with a cloned session pointer forks its text and leaves the original recoverable', async()=>{
  const s=setup(); await s.open();fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  fireEvent.change(await screen.findByLabelText('章节正文'),{target:{value:'被复制之前的甲窗口草稿'}});
  const copiedSession = Object.fromEntries(Object.entries(sessionStorage));
  const originalDiskKey = Object.keys(localStorage).find(key=>key.includes(':draft:'))!;
  const second = s.mount(); // jsdom shares storage; its contents here equal a complete opener clone.
  const b = within(second.container);
  expect(await b.findByLabelText('章节正文')).toHaveValue('被复制之前的甲窗口草稿');
  fireEvent.change(b.getByLabelText('章节正文'),{target:{value:'复制出来的乙窗口草稿'}});
  fireEvent.click(b.getByRole('button',{name:'保存人工修改'}));
  await b.findByText('章节修订 c3');
  expect(JSON.parse(localStorage.getItem(originalDiskKey)!)).toMatchObject({markdown:'被复制之前的甲窗口草稿'});
  second.unmount(); s.view.unmount();sessionStorage.clear();
  Object.entries(copiedSession).forEach(([k,v])=>sessionStorage.setItem(k,v));
  s.mount();
  expect(await screen.findByLabelText('章节正文')).toHaveValue('被复制之前的甲窗口草稿');
  expect(within(screen.getByRole('region',{name:'核对章节修订'})).getByText('复制出来的乙窗口草稿')).toBeVisible();
  expect(s.write).toHaveBeenCalledTimes(1);
});


test('finalization submits the exact preview, then rereview only adds advice', async () => {
  const s=setup(); await s.open();
  const region=screen.getByRole('region',{name:'综述终稿'});
  fireEvent.click(within(region).getByRole('button',{name:'查看汇总来源'}));
  expect(await within(region).findByText('第一章 · c1')).toBeVisible();
  fireEvent.click(within(region).getByRole('button',{name:'汇总终稿并终审'}));
  expect(await within(region).findByText('确切终稿 [1]')).toBeVisible();
  expect(s.write).toHaveBeenCalledWith(root+'/r/finalize',{
    expected_revision:'preview-1',source_revisions:{outline_revision:'o',chapters:[{chapter_id:'c',revision:'c1'}]},
    model_selection:model,acknowledged_risk_ids:[],
  },expect.any(String),'a');
  fireEvent.click(within(region).getByRole('button',{name:'重新终审'}));
  expect(await within(region).findByText(/请检查结论范围/)).toBeVisible();
  expect(within(region).getByText('确切终稿 [1]')).toBeVisible();
  expect(within(region).getByText(/请核对段落用词/)).toBeVisible();
});

test('finalization preview prevents dispatch of restricted chapters', async () => {
  const s=setup({finalBlocked:true}); await s.open();
  fireEvent.click(screen.getByRole('button',{name:'查看汇总来源'}));
  expect(await screen.findByText(/请核对来源章节的资料分类/)).toBeVisible();
  expect(screen.getByRole('button',{name:'汇总终稿并终审'})).toBeDisabled();
  expect(s.write).not.toHaveBeenCalled();
});


test('completion sends the current run and final revisions and preserves download in read-only mode', async () => {
  const s=setup(); await s.open();
  const region=screen.getByRole('region',{name:'综述终稿'});
  fireEvent.click(within(region).getByRole('button',{name:'查看汇总来源'}));
  fireEvent.click(await within(region).findByRole('button',{name:'汇总终稿并终审'}));
  expect(await within(region).findByText('确切终稿 [1]')).toBeVisible();
  fireEvent.click(within(region).getByRole('button',{name:'完成综述'}));
  expect(await within(region).findByText('综述已完成，仅供阅读和下载。')).toBeVisible();
  expect(s.write).toHaveBeenCalledWith(root+'/r/complete',{
    expected_revision:'run-2',final_id:'f',final_revision:'f1',
  },expect.any(String),'a');
  expect(within(region).queryByRole('button',{name:'完成综述'})).toBeNull();
  expect(within(region).queryByRole('button',{name:'重新终审'})).toBeNull();
  expect(within(region).getByRole('button',{name:'下载终稿 Markdown'})).toBeEnabled();
});


test('a stale nested download keeps the active chapter draft while refreshing the run', async () => {
  const request = vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(
    JSON.stringify({error:{code:'PERMISSION_RESOURCE_UNAVAILABLE'}}), {status:404},
  ));
  try {
    const s=setup(); await s.open();
    const region=screen.getByRole('region',{name:'综述终稿'});
    fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
    const editor=await screen.findByLabelText('章节正文');
    await waitFor(() => expect(within(region).getByRole('button',{name:'查看汇总来源'})).toBeEnabled());
    fireEvent.click(within(region).getByRole('button',{name:'查看汇总来源'}));
    fireEvent.click(await within(region).findByRole('button',{name:'汇总终稿并终审'}));
    await waitFor(() => expect(within(region).getByRole('button',{name:'下载终稿 Markdown'})).toBeEnabled());
    fireEvent.change(editor,{target:{value:'本地未保存的章节草稿'}});
    fireEvent.click(within(region).getByRole('button',{name:'下载终稿 Markdown'}));
    expect(await screen.findByText('当前终稿已变化，请核对最新修订后下载。')).toBeVisible();
    expect(editor).toHaveValue('本地未保存的章节草稿');
    expect(request).toHaveBeenCalledWith(root+'/r/finals/f/download?expected_revision=f1',
      expect.objectContaining({headers:{'X-Expected-Actor':'a'}}));
  } finally {
    request.mockRestore();
  }
});


test('a cancelled switch keeps unsaved final edits in the current review', async () => {
  const s=setup(); await s.open();
  const region=screen.getByRole('region',{name:'综述终稿'});
  fireEvent.click(within(region).getByRole('button',{name:'查看汇总来源'}));
  fireEvent.click(await within(region).findByRole('button',{name:'汇总终稿并终审'}));
  const start=await within(region).findByRole('button',{name:'编辑终稿'});
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);
  const editor=within(region).getByRole('textbox',{name:'终稿 Markdown'});
  fireEvent.change(editor,{target:{value:'未保存的终稿'}});
  fireEvent.change(screen.getByLabelText('综述主题'),{target:{value:'另一篇综述'}});
  const confirm=vi.spyOn(window,'confirm').mockReturnValue(false);
  try {
    fireEvent.click(screen.getByRole('button',{name:/^生成大纲$/}));
    expect(confirm).toHaveBeenCalledWith('终稿仍有未保存的修改。放弃终稿修改并切换综述？');
    expect(editor).toHaveValue('未保存的终稿');
    expect(s.write.mock.calls.map(call=>call[0])).toEqual([root+'/r/finalize']);
  } finally {
    confirm.mockRestore();
  }
});


test('a stale save with an unreadable nested final keeps the current run and final input', async () => {
  const s=setup({finalSaveUnavailable:true}); await s.open();
  const region=screen.getByRole('region',{name:'综述终稿'});
  fireEvent.click(within(region).getByRole('button',{name:'查看汇总来源'}));
  fireEvent.click(await within(region).findByRole('button',{name:'汇总终稿并终审'}));
  const start=await within(region).findByRole('button',{name:'编辑终稿'});
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);
  const editor=within(region).getByRole('textbox',{name:'终稿 Markdown'});
  fireEvent.change(editor,{target:{value:'保留终稿输入'}});
  fireEvent.click(within(region).getByRole('button',{name:'保存终稿'}));
  await waitFor(() => expect(editor).toHaveAttribute('readonly'));
  expect(editor).toHaveValue('保留终稿输入');
  expect(screen.getByRole('article',{name:'当前综述'})).toBeVisible();
  expect(within(region).getByRole('button',{name:'保存终稿'})).toBeDisabled();
});

test.each([false, true])('opens the saved brief independently and refetches it on reopening (legacy %s)', async legacyBrief => {
  const s=setup({legacyBrief});
  await s.open();
  expect(s.api.mock.calls.some(([url]) => url.endsWith('/brief'))).toBe(false);
  fireEvent.click(screen.getByRole('button', {name:'打开输入简报'}));
  const panel=within(await screen.findByRole('region',{name:'已保存的输入简报'}));
  for (const text of ['原主题','用户范围','用户要求','简报修订 brief-1','简报知识版本 v-original']) {
    expect(panel.getByText(text)).toBeVisible();
  }
  for (const text of legacyBrief ? ['未记录'] : ['扩写主题原文','扩写范围原文','扩写背景原文']) {
    expect(panel.getByText(text)).toBeVisible();
  }
  fireEvent.click(screen.getByRole('button',{name:'收起输入简报'}));
  expect(screen.queryByRole('region',{name:'已保存的输入简报'})).toBeNull();
  fireEvent.click(screen.getByRole('button',{name:'打开输入简报'}));
  await screen.findByRole('region',{name:'已保存的输入简报'});
  expect(s.api.mock.calls.filter(([url])=>url===root+'/r/brief')).toHaveLength(2);
  expect(s.write).not.toHaveBeenCalled();
});

test('refreshes the opened brief after the first outline completes and ignores the stale read', async () => {
  const s=setup({generatingBrief:true});
  fireEvent.click(await screen.findByRole('button',{name:'天文综述'}));
  const open=await screen.findByRole('button',{name:'打开输入简报'});
  await waitFor(()=>expect(open).toBeEnabled());
  let finishOld!: (saved:never) => void;
  s.api.mockImplementationOnce(() => new Promise(resolve => {finishOld=resolve;}));
  fireEvent.click(open);
  const region=await screen.findByRole('region',{name:'已保存的输入简报'},{timeout:4000});
  expect(within(region).getByText('扩写背景原文')).toBeVisible();
  finishOld({topic:'迟到的旧数据',scope:'',requirements:'',revision:'old',expanded_brief:null} as never);
  await waitFor(()=>expect(within(region).getByText('扩写背景原文')).toBeVisible());
  expect(screen.queryByText('迟到的旧数据')).toBeNull();
  expect(s.write).not.toHaveBeenCalled();
});

test.each([false,true])('unavailable brief checks parent access and protects authorized drafts (revoked %s)', async revoked => {
  const s=setup(); await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  const editor=await screen.findByLabelText('章节正文');
  fireEvent.change(editor,{target:{value:'可访问的本地输入'}});
  await waitFor(()=>expect(screen.getByRole('button',{name:'打开输入简报'})).toBeEnabled());
  s.api.mockRejectedValueOnce({status:404});
  if (revoked) s.api.mockRejectedValueOnce({status:403});
  fireEvent.click(screen.getByRole('button',{name:'打开输入简报'}));
  if (revoked) {
    await waitFor(()=>expect(screen.queryByLabelText('当前综述')).toBeNull());
  } else {
    expect(await screen.findByText('输入简报暂不可读，请刷新后重试。')).toBeVisible();
    expect(editor).toHaveValue('可访问的本地输入');
  }
  expect(s.write).not.toHaveBeenCalled();
});

test('brief preview binds changed fields, affected confirmations, risk acknowledgements and save', async () => {
  const s = setup(); await s.open();
  const saved = {revision:'b2',topic:'原主题',scope:'新范围',requirements:'用户要求',
    knowledge_version_id:'v-original',trace:{...humanTrace,source_action:'Review.EditBrief'},
    expanded_brief_source_revision:'brief-1',expanded_brief:{topic:'旧扩写',scope:'旧范围',background:'原背景'}};
  s.write.mockImplementation(async (url, body) => {
    if (url.endsWith('/brief/action-preview')) return {...preview,risks:[{id:'changed',message:'核对受影响章节'}],
      affected_items:[{kind:'confirmation_invalidation',object:{type:'review_chapter',id:'c',revision:'c1'},confirmation_revision:'c1',reason:'需要重新确认'}],
      retained_items:[{kind:'protected_scope',reason:'保留正文和历史'}]};
    if (url.endsWith('/brief')) return saved;
    throw Error(JSON.stringify(body));
  });
  fireEvent.click(screen.getByRole('button',{name:'打开输入简报'}));
  fireEvent.click(await screen.findByRole('button',{name:'编辑输入简报'}));
  fireEvent.change(screen.getByLabelText('简报范围'),{target:{value:'新范围'}});
  fireEvent.click(screen.getByText('预览简报修改影响'));
  const dialog = await screen.findByRole('dialog',{name:'简报修改影响'});
  expect(s.write).toHaveBeenCalledWith(root+'/r/brief/action-preview',
    {action:'edit',expected_revision:'brief-1',proposed_changes:{scope:'新范围'}},undefined,'a');
  expect(within(dialog).getByText('第一章 · c1 · 需要重新确认')).toBeVisible();
  expect(within(dialog).getByText('保留正文和历史')).toBeVisible();
  const submit=within(dialog).getByText('确认影响并保存简报');
  expect(submit).toBeDisabled();
  fireEvent.click(within(dialog).getByRole('checkbox')); fireEvent.click(submit);
  expect(await screen.findByText('扩写依据较早的简报修订 brief-1')).toBeVisible();
  expect(s.write).toHaveBeenCalledWith(root+'/r/brief',
    {scope:'新范围',expected_revision:'brief-1',confirmation_token:'proof',acknowledged_risk_ids:['changed']},undefined,'a','PATCH');
});

test('brief conflict preserves the draft and rebases only explicitly edited fields',async()=>{
  const s=setup(); await s.open();
  const open=screen.getByText('打开输入简报'); fireEvent.click(open);
  fireEvent.click(await screen.findByText('编辑输入简报'));
  fireEvent.change(screen.getByLabelText('简报范围'),{target:{value:'本窗口的修改'}});
  s.write.mockRejectedValueOnce(Object.assign(Error(),{status:412}));
  s.api.mockResolvedValueOnce({revision:'other',topic:'其他窗口的新主题',scope:'其他范围',requirements:'新要求',
    knowledge_version_id:'v',trace:null,expanded_brief:null} as never);
  fireEvent.click(screen.getByText('预览简报修改影响'));
  const rebase=await screen.findByText('核对已保存简报后保留修改并采用最新修订');
  expect(screen.getByLabelText('简报范围')).toHaveValue('本窗口的修改');
  expect(screen.getByText('预览简报修改影响')).toBeDisabled();
  fireEvent.click(rebase);
  expect(screen.getByLabelText('简报主题')).toHaveValue('其他窗口的新主题');
  expect(screen.getByLabelText('简报写作要求')).toHaveValue('新要求');
  s.write.mockResolvedValueOnce({...preview,retained_items:[]} as never);
  fireEvent.click(screen.getByText('预览简报修改影响'));
  await screen.findByRole('dialog',{name:'简报修改影响'});
  expect(s.write).toHaveBeenLastCalledWith(root+'/r/brief/action-preview',
    {action:'edit',expected_revision:'other',proposed_changes:{scope:'本窗口的修改'}},undefined,'a');
});

test('archived project brief remains readable without edit controls', async()=>{
  const s=setup({status:'archived'});await s.open();
  fireEvent.click(screen.getByText('打开输入简报'));
  expect(await screen.findByText('扩写背景原文')).toBeVisible();
  expect(screen.queryByRole('button',{name:'编辑输入简报'})).toBeNull();
});

test('a modified unsaved brief prevents completing the run and losing the local edit',async()=>{
  const s=setup(); await s.open();
  fireEvent.click(screen.getByText('查看汇总来源'));
  fireEvent.click(await screen.findByText('汇总终稿并终审'));
  const complete=await screen.findByRole('button',{name:'完成综述'});
  await waitFor(()=>expect(complete).toBeEnabled());
  fireEvent.click(screen.getByText('打开输入简报'));
  fireEvent.click(await screen.findByText('编辑输入简报'));
  const field=screen.getByLabelText('简报范围');
  fireEvent.change(field,{target:{value:'正在核对的范围'}});
  expect(complete).toBeDisabled();
  fireEvent.click(complete);
  expect(field).toHaveValue('正在核对的范围');
  expect(s.write.mock.calls.some(([url])=>url.endsWith('/complete'))).toBe(false);
  fireEvent.click(screen.getByText('取消简报编辑'));
  expect(complete).toBeEnabled();
});

test('opening the selected chapter again fetches updates from other windows',async()=>{
  const s=setup(); await s.open();
  const open=screen.getByRole('button',{name:'打开章节 第一章'});
  fireEvent.click(open);
  await screen.findByLabelText('章节正文');
  await waitFor(()=>expect(open).toBeEnabled());
  s.api.mockClear();
  fireEvent.click(open);
  await waitFor(()=>expect(s.api.mock.calls.some(([path])=>path===root+'/r/chapters/c')).toBe(true));
});

test('cancelling B reloads a concurrent result for the open chapter A using the bound run',async()=>{
  const s=setup({content:null});
  const original=s.api.getMockImplementation()!;
  let finished=false;
  s.api.mockImplementation(async path=>{
    const value=await original(path);
    if(path===root+'/r' && !finished) return {...value,tasks:['c','b'].map(id=>({
      target:{type:'review_chapter',id},operation_id:'Review.GenerateChapter',execution_status:'running',
      task_id:'job-'+id,attempt_id:'attempt-'+id,revision:'revision-'+id,cancel_url:'/unexpected',
    }))} as never;
    if(path===root+'/r/chapters/c' && finished) return {...value,revision:'new',content:generated} as never;
    return value;
  });
  s.write.mockImplementationOnce(async()=>{finished=true;return {};});
  await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  await screen.findByText('待写章节');
  const cancel=screen.getByRole('button',{name:'取消任务'});
  await waitFor(()=>expect(cancel).toBeEnabled());
  const prompt=vi.spyOn(window,'confirm').mockReturnValueOnce(true);
  fireEvent.click(cancel);
  prompt.mockRestore();
  expect(s.write.mock.calls[0].slice(0,2)).toEqual([root+'/r/tasks/job-b/cancel',
    {expected_revision:'revision-b',attempt_id:'attempt-b'}]);
  expect(await screen.findByLabelText('章节正文')).toHaveValue(generated.content);
});

test.each([false,true])('incomplete self-review preserves the draft through retry, paged=%s',async(paged)=>{
  const s=setup({content:generated,incomplete:true,paged});
  await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  expect(await screen.findByText(/章节草稿已保存，自审未完成/)).toBeVisible();
  if(paged) fireEvent.click(screen.getByRole('button',{name:'查看审查历史'}));
  expect(await screen.findByText('该次自审未完成。')).toBeVisible();
  expect(screen.queryByText('该次审查未提出修改建议。')).toBeNull();
  expect(screen.getByLabelText('章节正文')).toHaveValue(generated.content);
  fireEvent.click(screen.getByRole('button',{name:'重审当前章节'}));
  if(paged){
    await screen.findByText('章节审查记录（22）');
    fireEvent.click(screen.getByRole('button',{name:'查看审查历史'}));
  }
  await screen.findByText('独立重审意见 限定结论');
  expect(screen.queryByText(/章节草稿已保存，自审未完成/)).toBeNull();
  expect(screen.getByText('该次自审未完成。')).toBeVisible();
  expect(screen.getByLabelText('章节正文')).toHaveValue(generated.content);
});

test('unfinished prose shows a nonblocking warning that follows edits and ignores citation suffixes',async()=>{
  const body='完整句。 [1 p1]\n\n条纹跟踪的功能在于 [1 p2][1 p3]\n\n另一句。\n\n结果成立。\n\n但同时存在 [1]';
  const s=setup({content:{...generated,content:body}});
  await s.open();
  fireEvent.click(screen.getByRole('button',{name:'打开章节 第一章'}));
  const editor=await screen.findByLabelText('章节正文');
  expect(editor).toHaveValue(body);
  expect(screen.getByText(/第 2、5 段可能未写完/)).toBeVisible();
  expect(screen.getByRole('button',{name:'确认章节'})).toBeEnabled();
  expect(screen.getByRole('button',{name:'重审当前章节'})).toBeEnabled();
  fireEvent.change(editor,{target:{value:'完整句。 [1 p1]\n\n另一段仍有未解释的'}});
  expect(screen.getByText(/第 2 段可能未写完/)).toBeVisible();
  expect(screen.getByRole('button',{name:'保存人工修改'})).toBeEnabled();
  fireEvent.change(editor,{target:{value:'完整句。 [1 p1]\n\n另一段仍有未解释的现象。'}});
  expect(screen.queryByText(/段可能未写完/)).toBeNull();
});
