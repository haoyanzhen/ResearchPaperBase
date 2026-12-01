import { useEffect, useRef, useState } from 'react';

import {chapterDrafts, tabChapterDraft, persistChapterDraft, forgetChapterDraft, DraftEditor, type LocalChapterDraft} from './reviewDrafts';

type Chapter = {id?:string; title:string; type:string; order:number; required:boolean; key_points:string[]};
type Outline = {revision:string; title:string; abstract_prompt:string; chapters:Chapter[]};
type Change = {kind:string; reason:string; object?:{type:string;id:string;revision:string}; confirmation_revision?:string};
type Impact = {confirmation_token:string; affected_items:Change[]; retained_items:Change[];
  risks:{id:string;message:string}[]; blocked_reasons:string[]};
type Props = {draftKey?:string; outline:Outline; model:string; disabled:boolean;
  request:(suffix:string,body:unknown,method?:'POST'|'PATCH')=>Promise<unknown>;
  refresh:()=>Promise<void>; perform:(action:()=>Promise<void>)=>void; onEditing:(value:boolean)=>void};
type Draft = {base:string;title:string;abstract_prompt:string;chapters:Chapter[]};
type Preview = {selectedModel:string;action:'edit'|'generate';revision:string;params:object;impact:Impact};

function decode(record:LocalChapterDraft):Draft|null {
  try {
    const d=JSON.parse(record.markdown) as Draft;
    if (d && d.base===record.base && typeof d.title==='string' && typeof d.abstract_prompt==='string' &&
      Array.isArray(d.chapters) && d.chapters.every(ch=>ch && typeof ch.title==='string' &&
        typeof ch.type==='string' && typeof ch.required==='boolean' && Array.isArray(ch.key_points) &&
        ch.key_points.every(k=>typeof k==='string'))) return d;
  } catch { /* Ignore malformed local data. */ }
  return null;
}

export function ReviewOutlineActions({draftKey,outline,model,disabled,request,refresh,perform,onEditing}:Props) {
  const [records,setRecords] = useState(()=>draftKey ? chapterDrafts(draftKey).filter(r=>decode(r)) : []);
  const [initial] = useState(()=>draftKey ? tabChapterDraft(draftKey) ??
    (sessionStorage.getItem(draftKey)!=='saved' && records.length===1 ? records[0] : null) : null);
  const [draft,displayDraft] = useState<Draft|null>(()=>initial ? decode(initial) : null);
  const owner = useRef('');
  const current = useRef(initial);
  const lease = useRef(new DraftEditor());
  const [storageError,setStorageError] = useState(false);
  useEffect(()=>{
    const guard=lease.current;
    if(initial) void guard.claim(initial.id).then(ok=>{if(ok && current.current===initial && !owner.current) owner.current=initial.id;});
    return ()=>guard.close();
  },[initial]);
  function setDraft(next:Draft|null) {
    displayDraft(next);
    if (!draftKey) return;
    try {
      if (!next) {
        forgetChapterDraft(draftKey,owner.current===current.current?.id?current.current:null);
        current.current=null;owner.current='';lease.current.close();
      } else {
        if (!owner.current) {owner.current=crypto.randomUUID();void lease.current.claim(owner.current);}
        const record={id:owner.current,base:next.base,markdown:JSON.stringify(next),at:Date.now()};
        persistChapterDraft(draftKey,record);current.current=record;
      }
      setRecords(chapterDrafts(draftKey).filter(r=>decode(r)));setStorageError(false);
    } catch {setStorageError(true);}
  }
  const [preview,setPreview] = useState<Preview|null>(null);
  const [risks,setRisks] = useState<string[]>([]);
  const editing = !!draft || !!preview;
  useEffect(()=>{onEditing(editing);return ()=>onEditing(false);},[editing,onEditing]);
  function start() {
    const chapters = outline.chapters.map(({id,title,type,required,key_points},order)=>({id,title,type,required,key_points:[...key_points],order}));
    setDraft({base:outline.revision,title:outline.title,abstract_prompt:outline.abstract_prompt,chapters});
  }
  function update(index:number,patch:Partial<Chapter>) {
    if (draft) setDraft({...draft,chapters:draft.chapters.map((ch,i)=>i===index?{...ch,...patch}:ch)});
  }
  function move(index:number,step:number) {
    if (!draft) return;
    const chapters = [...draft.chapters];
    chapters.splice(index+step,0,...chapters.splice(index,1));
    setDraft({...draft,chapters});
  }
  function show(action:'edit'|'generate') {
    const revision = draft?.base ?? outline.revision;
    const params = action==='edit' && draft ? {
      title:draft.title,abstract_prompt:draft.abstract_prompt,
      chapters:draft.chapters.map((ch,order)=>({...ch,order,key_points:ch.key_points.map(v=>v.trim()).filter(Boolean)})),
    } : {model_selection:JSON.parse(model)};
    perform(async()=>{
      const impact = await request('/action-preview',{action,expected_revision:revision,proposed_changes:params}) as Impact;
      setPreview({selectedModel:model,action,revision,params,impact}); setRisks([]);
    });
  }
  useEffect(()=>{
    if (preview?.action==='generate' && preview.selectedModel!==model) setPreview(null);
  },[preview,model]);
  function submit() {
    if (!preview || (preview.action==='generate' && preview.selectedModel!==model)) return;
    perform(async()=>{
      const edit = preview.action==='edit';
      try {
        await request(edit?'':'/generate',{...preview.params,expected_revision:preview.revision,
          confirmation_token:preview.impact.confirmation_token,acknowledged_risk_ids:risks},edit?'PATCH':'POST');
      } catch(error) { setPreview(null); throw error; }
      setDraft(null);setPreview(null);await refresh();
    });
  }
  function describe(item:Change) {
    const object=item.object;
    const name=object?.type==='review_chapter'?outline.chapters.find(c=>c.id===object.id)?.title:
      object?.type==='review_outline'?outline.title:undefined;
    return [name,object?.id,item.confirmation_revision ?? object?.revision,item.reason].filter(Boolean).join(' · ');
  }
  return <section aria-label="大纲操作">
    {storageError && draft && <p role="alert">浏览器无法保存草稿。请保留当前窗口。</p>}
    {!editing && <>
      {records.map(r=><button disabled={disabled} key={r.id} onClick={()=>setDraft(decode(r))}>恢复大纲草稿 · {decode(r)?.title} · {new Date(r.at).toLocaleString()}</button>)}
      <button disabled={disabled} onClick={start}>编辑大纲</button>
      <button disabled={disabled || !model} onClick={()=>show('generate')}>重新生成整份大纲</button>
      <button disabled={disabled || !model} onClick={()=>perform(async()=>{
        await request('/review',{expected_revision:outline.revision,model_selection:JSON.parse(model),acknowledged_risk_ids:[]});await refresh();
      })}>独立审查大纲</button>
    </>}
    {draft && <fieldset disabled={disabled || !!preview}><legend>局部编辑大纲</legend>
      <label>大纲标题<input value={draft.title} onChange={e=>setDraft({...draft,title:e.target.value})}/></label>
      <label>摘要提示<textarea value={draft.abstract_prompt} onChange={e=>setDraft({...draft,abstract_prompt:e.target.value})}/></label>
      {draft.chapters.map((ch,i)=><fieldset key={ch.id ?? i}><legend>第 {i+1} 章</legend>
        <label>章节标题<input value={ch.title} onChange={e=>update(i,{title:e.target.value})}/></label>
        <label>章节类型<input maxLength={64} value={ch.type} onChange={e=>update(i,{type:e.target.value})}/></label>
        <label>章节要点（每行一项）<textarea value={ch.key_points.join('\n')} onChange={e=>update(i,{key_points:e.target.value.split('\n')})}/></label>
        <label><input type="checkbox" checked={ch.required} onChange={e=>update(i,{required:e.target.checked})}/>必需章节</label>
        <button disabled={!i} onClick={()=>move(i,-1)}>上移</button>
        <button disabled={i===draft.chapters.length-1} onClick={()=>move(i,1)}>下移</button>
        <button disabled={draft.chapters.length===1} onClick={()=>setDraft({...draft,chapters:draft.chapters.filter((_,index)=>i!==index)})}>移除本章</button>
      </fieldset>)}
      <button onClick={()=>setDraft({...draft,chapters:[...draft.chapters,{title:'',type:'',order:draft.chapters.length,required:true,key_points:[]}]})}>新增章节</button>
      {draft.base!==outline.revision && <p role="alert">大纲已变化。当前输入仍在此处，请核对后重新编辑。</p>}
      <button disabled={draft.base!==outline.revision || !draft.title.trim() || !draft.abstract_prompt.trim() || draft.chapters.some(c=>!c.title.trim() || !c.type.trim() || !c.key_points.some(k=>k.trim()))} onClick={()=>show('edit')}>预览大纲修改影响</button>
      <button onClick={()=>setDraft(null)}>取消大纲编辑</button>
    </fieldset>}
    {preview && <section role="dialog" aria-label="大纲变更影响">
      <h5>受影响的内容及确认</h5><ul>{preview.impact.affected_items.map((v,i)=><li key={i}>{describe(v)}</li>)}</ul>
      <h5>保留内容</h5><ul>{preview.impact.retained_items.map((v,i)=><li key={i}>{describe(v)}</li>)}</ul>
      {preview.impact.risks.map(r=><label key={r.id}><input type="checkbox" checked={risks.includes(r.id)} onChange={e=>setRisks(e.target.checked?[...risks,r.id]:risks.filter(id=>id!==r.id))}/>{r.message}</label>)}
      {preview.impact.blocked_reasons.map(reason=><p key={reason}>{reason}</p>)}
      <button disabled={disabled} onClick={()=>setPreview(null)}>取消预览</button>
      <button disabled={disabled || preview.revision!==outline.revision || !!preview.impact.blocked_reasons.length || preview.impact.risks.some(r=>!risks.includes(r.id))} onClick={submit}>{preview.action==='edit'?'确认保存大纲':'确认重新生成整纲'}</button>
    </section>}
  </section>;
}
