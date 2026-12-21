import { afterEach, expect, test, vi } from 'vitest';
import { ResearchBuffer, followResearch, type ResearchTask, type Output } from './researchStream';

const task: ResearchTask = {task_id:'task', attempt_id:'execution', project_id:'project', knowledge_version_id:'v1', target:{type:'research_attempt',id:'reply'}, execution_status:'running',event_cursor:'initial',status_url:'/task',events_url:'/events',partial_result_ref:{url:'/output'},warnings:[],material_use_notices:[]};
const snapshot: Output = {task_id:'task',attempt_id:'execution',text:'研😀',text_length_chars:2,execution_status:'running',event_cursor:'opaque',citations:[],warnings:[],material_use_notices:[]};
function event(id: string, sequence: number, payload: Record<string,unknown>) {return {...task,event_id:id,sequence,payload};}
afterEach(() => {vi.unstubAllGlobals();});
test('restoration replaces Unicode buffer, duplicates are ignored and sequence gaps are allowed', () => {
 const buffer = new ResearchBuffer(task,snapshot);
 const delta = event('one',7,{text:'继续'});
 expect(buffer.apply('delta',delta,'one')).toBe(true);
 expect(buffer.apply('delta',delta,'one')).toBe(false);
 expect(buffer.value.text).toBe('研😀继续');
 expect(() => buffer.apply('delta',event('older',6,{text:'错'}),'older')).toThrow('乱序');
 expect(buffer.value.text).toBe('研😀继续');
});
test('wrong task, execution, project, target, version and citation cannot mutate buffer', () => {
 for (const field of ['task_id','attempt_id','project_id','knowledge_version_id','target'] as const) {
  const buffer = new ResearchBuffer(task,snapshot), wrong = {...event('x',1,{text:'错'}),[field]:field === 'target' ? {type:'research_attempt',id:'other'} : 'other'};
  expect(() => buffer.apply('delta',wrong,'x')).toThrow('身份');
  expect(buffer.value.text).toBe('研😀');
 }
 const buffer = new ResearchBuffer(task,snapshot);
 expect(() => buffer.apply('citation',event('x',1,{citation_ref:{id:'ref',project_id:'project',knowledge_version_id:'v2'}}),'x')).toThrow('版本');
 expect(() => buffer.apply('done',event('x',1,{execution_status:'waiting_user'}),'x')).toThrow();
 expect(() => new ResearchBuffer(task,{...snapshot,text_length_chars:3})).toThrow();
});
test('stream resumes after snapshot cursor, handles split UTF8, duplicate frames, then terminal state', async () => {
 const updates: string[] = [], refresh = vi.fn();
 const delta = event('next',12,{text:'末😀'}), done = event('last',14,{execution_status:'succeeded'});
 const frame = (kind:string,e:ReturnType<typeof event>) => `id: ${e.event_id}\nevent: ${kind}\ndata: ${JSON.stringify(e)}\n\n`;
 const bytes = new TextEncoder().encode(frame('delta',delta)+frame('delta',delta)+frame('done',done));
 const fetcher = vi.fn(async () => ({ok:true,body:new ReadableStream({start(c){for (const byte of bytes)c.enqueue(new Uint8Array([byte]));c.close();}})}));vi.stubGlobal('fetch',fetcher);
 const api = vi.fn(async (url:string) => url === '/task' ? task : snapshot);
 await followResearch(task,'actor',api as never,new AbortController().signal,b => updates.push(b.text),refresh);
 expect(fetcher.mock.calls[0]).toEqual(expect.arrayContaining(['/events?after_event_id=opaque']));
 expect(updates.at(-1)).toBe('研😀末😀');
 expect(updates).not.toContain('研😀末😀末😀');
 expect(refresh).toHaveBeenCalledOnce();
 expect(api.mock.calls.map(c => c[0])).toEqual(['/task','/output']);
});
test('late snapshot after abandoning a session produces no output or subscription', async () => {
 const controller = new AbortController(), update=vi.fn(), fetcher=vi.fn();vi.stubGlobal('fetch',fetcher);
 const api=vi.fn(async () => {controller.abort();return task;});
 await followResearch(task,'actor',api as never,controller.signal,update,vi.fn());
 expect(update).not.toHaveBeenCalled();expect(fetcher).not.toHaveBeenCalled();
});

test('disconnect restoration replaces partial text and never starts another generation', async () => {
 const updates:string[]=[];let reads=0;const fetcher=vi.fn(async()=>({ok:true,body:new ReadableStream({start(c){const e=event('d',4,{text:'中'});c.enqueue(new TextEncoder().encode(`id: d\nevent: delta\ndata: ${JSON.stringify(e)}\n\n`));c.close();}})}));vi.stubGlobal('fetch',fetcher);
 const api=vi.fn(async(url:string)=>{if(url==='/task'){reads++;return task;}return reads===1?snapshot:{...snapshot,text:'研😀中终',text_length_chars:4,execution_status:'succeeded',event_cursor:'done'};});
 await followResearch(task,'actor',api as never,new AbortController().signal,b=>updates.push(b.text),vi.fn());
 expect(updates).toEqual(['研😀','研😀中','研😀中终']);expect(fetcher).toHaveBeenCalledOnce();expect(api.mock.calls.map(x=>x[0])).toEqual(['/task','/output','/task','/output']);
});

test('reviewed text replaces retrieval candidates, including when no fallback passage qualifies', () => {
 const buffer = new ResearchBuffer(task,snapshot);
 const source = {id:'candidate',project_id:'project',knowledge_version_id:'v1'};
 buffer.apply('citation',event('first',1,{citation_ref:source}),'first');
 expect(() => buffer.apply('delta',event('invalid',2,{text:'错',answer_citations:[{...source,knowledge_version_id:'v2'}]}),'invalid')).toThrow('版本');
 expect(buffer.value.citations).toEqual([source]);
 buffer.apply('delta',event('final',3,{text:'证据不足',answer_citations:[]}),'final');
 expect(buffer.value.citations).toEqual([]);
});

test('restores stage and advances only on matching status events', () => {
 const buffer = new ResearchBuffer({...task,stage:'planning'},snapshot);
 expect(buffer.value.stage).toBe('planning');
 const next = event('s',3,{execution_status:'running',stage:'followup'});
 expect(buffer.apply('status',next,'s')).toBe(true);
 expect(buffer.value.stage).toBe('followup');
 expect(() => buffer.apply('status',{...event('x',4,{execution_status:'running',stage:'reviewing'}),project_id:'other'},'x')).toThrow();
 expect(buffer.value.stage).toBe('followup');
});
