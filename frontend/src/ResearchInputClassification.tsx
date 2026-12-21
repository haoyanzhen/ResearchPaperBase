import { useEffect, useRef, useState } from 'react';
type Classification = {revision:string;source:{content_revision:string};classification:string;confirmation_status:string};
type Props = {onConfirmation?:(source:string,kind:string)=>void;subject?:'question'|'brief'|'chapter'|'outline'|'final';project:string;source:string;actor:string;disabled:boolean;api:<T>(url:string, init?:RequestInit)=>Promise<T>;write:<T>(url:string,body:unknown,key?:string,actor?:string)=>Promise<T>;failed:(error:unknown)=>void};
const subjects = {
 question: {label:'问题', title:'历史问题', detail:'后续轮次会使用已受理的问题与成功回复。'},
 brief: {label:'简报', title:'综述简报', detail:'章节撰写将使用已保存的综述简报。'},
 outline: {label:'大纲', title:'当前大纲修订', detail:'独立审查和章节写作会读取已保存的大纲。'},
 final: {label:'终稿', title:'当前终稿修订', detail:'送审时核对本次保存的终稿及来源。'},
 chapter: {label:'章节稿', title:'当前章节修订', detail:'重审使用已保存的章节修订，并核对正文及来源。'},
};
export function ResearchInputClassification({project,source,actor,disabled,api,write,failed,onConfirmation,subject='question'}:Props) {
 const {label,title,detail} = subjects[subject];
 const generation = useRef(0);
 const [retry, setRetry] = useState(0);
 const [readFailed, setReadFailed] = useState(false);
 const root=`/api/v1/projects/${project}/material-sources/${source}/classification`;
 const [value,setValue]=useState<Classification|null>(null),[kind,setKind]=useState('private'),[basis,setBasis]=useState(''),[busy,setBusy]=useState(false),[open,setOpen]=useState(false);
 useEffect(()=>{generation.current++;let live=true;void api<Classification>(root,{headers:{'X-Expected-Actor':actor}}).then(v=>{if(live){setValue(v);setKind(v.classification);}}).catch(e=>{if(live){setReadFailed(true);failed(e);}});return()=>{live=false;generation.current++;};},[root,actor,retry]);
 useEffect(()=>{
   if (value) onConfirmation?.(source, value.confirmation_status === 'confirmed' ? value.classification : 'unconfirmed');
 }, [value, source, onConfirmation]);
 async function save(){if(!value||busy)return;setBusy(true);const epoch=generation.current;try{const v=await write<Classification>(root+'/'+(value.confirmation_status==='confirmed'?'correct':'confirm'),{expected_revision:value.revision,content_revision:value.source.content_revision,classification:kind,basis,explicit_confirmation:true},crypto.randomUUID(),actor);if(epoch===generation.current){setValue(v);setOpen(false);}}catch(e){if(epoch===generation.current)failed(e);}finally{if(epoch===generation.current)setBusy(false);}}
 if (readFailed) return <button type="button" onClick={() => {
   setReadFailed(false);
   setRetry(n => n+1);
 }}>重新读取{title}资料分类</button>;
 return <details open={open} onToggle={e=>setOpen(e.currentTarget.open)}><summary>{title}资料分类：{value?.confirmation_status==='confirmed'?(value.classification==='public'?'已确认公开':'已确认私人'):'尚未确认'}</summary><p>{detail}请按实际内容确认分类。私人资料还须符合项目的 Agent 读取设置。</p><form onSubmit={e=>{e.preventDefault();void save();}}><fieldset disabled={disabled||busy||!value}><label>{label}分类<select aria-label={label+'分类'} value={kind} onChange={e=>setKind(e.target.value)}><option value="private">私人</option><option value="public">公开</option></select></label><label>分类依据<input required maxLength={2000} value={basis} onChange={e=>setBasis(e.target.value)}/></label><button disabled={!basis.trim()}>确认{label}分类</button></fieldset></form></details>;
}
