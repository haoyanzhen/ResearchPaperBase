import { UnverifiedDraft, type RecoveredDraft } from './UnverifiedDraft';
import { ChapterFragmentNotice } from './ChapterFragmentNotice';
import { ReviewProgress, running, type ReviewTask as Task } from './ReviewProgress';
import { useEffect, useRef, useState } from 'react';
import { ResearchInputClassification } from './ResearchInputClassification';
import { ReviewOutlineActions } from './ReviewOutlineActions';
import { ReviewReferences, selfReviewIncomplete, type ReviewCitationFormat, type CitationOccurrence } from './ReviewReferences';
import { DraftEditor, chapterDrafts, tabChapterDraft, forgetChapterDraft, persistChapterDraft, purgeChapterDrafts, type LocalChapterDraft } from './reviewDrafts';
import type { Evidence } from './researchStream';

type Model = { source: string; config_id: string; model_id: string; available?: boolean; label?: string };
type Trace = { actor_id: string | null; at: string; source_action: string; content_revision: string };
type ReviewBrief = {
  revision: string; topic: string; scope: string; requirements: string;
  knowledge_version_id: string | null; trace: Trace | null;
  expanded_brief_source_revision?: string | null;
  expanded_brief: {topic: string; scope: string; background: string} | null;
};
const briefFields = ['topic','scope','requirements'] as const;
type BriefFields = Pick<ReviewBrief, typeof briefFields[number]>;
type BriefDraft = {base:ReviewBrief; fields:BriefFields};
type ImpactItem = {kind:string; object?:{type:string;id:string;revision:string|null};reason:string;confirmation_revision?:string};
type BriefPreview = Omit<Preview,'affected_items'|'retained_items'> & {affected_items:ImpactItem[];retained_items:ImpactItem[]};
const briefLabels = {topic:'简报主题',scope:'简报范围',requirements:'简报写作要求'};
function changesToBrief(draft:BriefDraft):Partial<BriefFields> {
  return Object.fromEntries(briefFields.filter(key => draft.fields[key] !== draft.base[key]).map(key => [key,draft.fields[key]]));
}
type Outline = {
  content_state?:string;trace?:Trace;
  brief_reconfirmation_required?: boolean; revision: string; knowledge_version_id: string; confirmed_revision: string | null; title: string; abstract_prompt: string;
  review_history?:{id:string;knowledge_version_id:string;content_revision:string;issues:{id:string;description:string;suggestion:string|null}[]}[];
  chapter_support?:Record<string,Evidence[]>;support_version?:string;assessment_id?:string;assessment_required?:boolean;review_source_id?:string;
  chapters: { id: string; type:string; required:boolean; order:number; title: string; support_summary: string; key_points: string[]; risk_codes: string[] }[];
  review_issues: { id: string; description: string; suggestion: string | null }[];
};
type Run = { rejected_finals?:{id:string;revision:string;actor_id:string;at:string;source_action:string;content_state:string}[]; retained_chapters?:{id:string;title:string;review_count?:number}[];chapter_summaries?:{id:string;review_count?:number;revision?:string;confirmed_revision?:string|null;title?:string;outline_reconfirmation_required?:boolean;brief_reconfirmation_required?:boolean}[]; id: string; topic: string; revision?:string; current_final_id?:string|null;
  latest_knowledge_version_id: string; last_execution_knowledge_version_id: string | null;
  lifecycle_status: string; brief_source_id?: string; outline: Outline | null; tasks: Task[] };
type Issue = { id: string; revision: string; description: string; suggestion: string | null;
  omitted_evidence?: Evidence[]; source_revision: string; note?:string|null; resolution: 'open' | 'applied' | 'handled' | 'ignored' };
type Chapter = { unverified_draft?:RecoveredDraft; citation_format?:ReviewCitationFormat|null; review_count?:number; outline_reconfirmation_required?:boolean; brief_reconfirmation_required?:boolean; citation_issues?: Issue[]; review_source_id?:string; review_history?: {id:string; content_revision:string; knowledge_version_id?:string; incomplete?:boolean; issues:Issue[]}[];
  id: string; revision: string; confirmed_revision: string | null; knowledge_version_id: string | null; evidence: Evidence[];
  content: { content: string; content_state: string } | null; trace: Trace | null };
type FinalizationPreview = {
  revision:string; blocked_reasons:string[]; confirmations?:Preview[]; selectedModel?:string;
  required_chapters:{chapter_id:string;confirmed_revision:string|null}[];
  source_revisions:{outline_revision:string;chapters:{chapter_id:string;revision:string}[]};
};
type Final = {
  citation_format?:ReviewCitationFormat|null; citation_occurrences?:CitationOccurrence[];
  id:string; revision:string; knowledge_version_id:string; acceptance:string; review_source_id?:string;
  content:{content:string;content_state?:string}; trace?:Trace; abstract:string; keywords:string[]; references:Evidence[];
  source_outline_title?:string;source_outline_confirmation?:{actor_id?:string;at?:string;revision:string;knowledge_version_id?:string;risks?:string[]}|null; source_chapter_titles?:Record<string,string>;
  source_outline_revision?:string; source_chapter_revisions?:{chapter_id:string;revision:string}[];
  citation_issues:Issue[];
  review_history:{id:string; content_revision:string; knowledge_version_id:string; issues:Issue[]}[];
};
type FinalDraft = {finalId:string; base:string; initial:string; markdown:string};
const finalBlockers: Record<string,string> = {
  BRIEF_RECONFIRMATION_REQUIRED:'请按修改后的简报重新确认受影响的大纲和章节。',
  OUTLINE_RECONFIRMATION_REQUIRED:'请按修改后的大纲重新确认受影响的章节。',
  OUTLINE_NOT_CONFIRMED:'请先确认大纲。',
  REQUIRED_CHAPTER_NOT_CONFIRMED:'请先确认全部必需章节。',
  CHAPTER_SOURCE_RESTRICTED:'请核对来源章节的资料分类、引用和项目 Agent 读取设置。',
  REVIEW_TASK_ACTIVE:'请等待当前综述任务完成。',
  PROJECT_READ_ONLY:'当前项目为只读。',
  REVIEW_RUN_COMPLETED:'综述已完成，仅供阅读和下载。',
  FINAL_CONTENT_PROTECTED:'当前终稿含受保护内容。',
};
const previewLabels = {
  outline: {dialog:'大纲确认', title:'确认当前大纲', cancel:'返回大纲', submit:'确认并开始写作'},
  regenerate: {dialog:'覆盖人工修改', title:'替换当前章节的人工修改？', cancel:'保留人工修改', submit:'确认替换人工修改'},
  confirmChapter: {dialog:'章节确认', title:'确认当前章节的已保存修订？', cancel:'返回章节', submit:'确认当前修订'},
};
type PreviewKind = keyof typeof previewLabels;
type Preview = { confirmation_token: string; risks: { id: string; message: string }[];
  affected_items: (ImpactItem & {content_scope?:string[]})[]; retained_items?:{reason:string}[]; blocked_reasons: string[] };
type Project = { id: string; status: string; default_knowledge_version_id: string | null };
type HistoryPage = {data:{items:NonNullable<Chapter['review_history']>;total:number};meta:{next_cursor:string|null}};
type Props = { historyPage?:(url:string, init?:RequestInit)=>Promise<HistoryPage>; project: Project; actor: string; api: <T>(url: string, init?: RequestInit) => Promise<T>;
  write: <T>(url: string, body: unknown, key?: string, actor?: string, method?: string) => Promise<T>;
  failed: (error: unknown) => void };
const unavailableResource = (reason: unknown) => [403,404].includes((reason as {status?:number}).status ?? 0);
const modelValue = (model: Model) => JSON.stringify({ source: model.source, config_id: model.config_id, model_id: model.model_id });

export function HistoricalChapterSidebar({chapter, revision, path, project, actor, api, failed}: {
  chapter: string; revision: string; path: string; project: string; actor: string;
  api: Props['api']; failed: (reason: unknown) => void;
}) {
  const [snapshot, setSnapshot] = useState<Chapter | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const epoch = useRef(0);
  useEffect(() => () => { epoch.current++; }, []);
  async function open() {
    const request = ++epoch.current;
    setUnavailable(false);
    try {
      const value = await api<Chapter>(path + '?content_revision=' + encodeURIComponent(revision),
        {headers: {'X-Expected-Actor': actor}});
      if (value.id !== chapter || value.revision !== revision) throw new Error('旧稿修订不匹配');
      if (epoch.current === request) setSnapshot(value);
    } catch (error) {
      if (epoch.current === request) { setUnavailable(true); failed(error); }
    }
  }
  return <>
    {snapshot ? <aside aria-label="历史稿章节侧栏">
      <h5>旧稿修订 {revision}</h5>
      <pre>{snapshot.content?.content}</pre>
      {snapshot.citation_issues?.map(issue => <p key={issue.id}>{issue.description} {issue.suggestion}</p>)}
      {snapshot.review_history?.filter(review => review.content_revision === revision).map(review =>
        <section key={review.id}><h6>审查版本 {review.knowledge_version_id ?? '未记录'}</h6>
          {review.incomplete && <p>该次自审未完成。</p>}
          {review.issues.map(issue => <p key={issue.id}>{issue.description} {issue.suggestion}
            {issue.resolution === 'applied' && ' · 已应用'}{issue.resolution === 'ignored' && ' · 已忽略'}
          </p>)}
        </section>)}
      <ReviewReferences project={project} actor={actor} api={api} failed={failed}
        chapterVersion={snapshot.knowledge_version_id} chapterRevision={revision} historical
        citationFormat={snapshot.citation_format} references={snapshot.evidence} markdown={snapshot.content?.content ?? ''}/>
      <button onClick={() => { epoch.current++; setSnapshot(null); }}>关闭旧稿侧栏</button>
    </aside> : <button onClick={() => void open()}>查看这次审查的旧稿</button>}
    {unavailable && <p role="status">该修订暂时无法读取。</p>}
  </>;
}

function ChapterReviewPages({chapter,path,actor,load,failed,children}:{
  chapter:Chapter;path:string;actor:string;load:Props['historyPage'];failed:Props['failed'];
  children:(records:NonNullable<Chapter['review_history']>)=>React.ReactNode
}) {
  const [page,setPage] = useState<HistoryPage|null>(null);
  const [busy,setBusy] = useState(false);
  const epoch=useRef(0);
  useEffect(()=>()=>{epoch.current++},[]);
  const records=chapter.review_history ?? [];
  async function more(){
    if(!load || busy) return;
    const request=++epoch.current;
    setBusy(true);
    try {
      const next=await load(path+'/review-history?page_size=20'+(page?.meta.next_cursor ? '&cursor='+encodeURIComponent(page.meta.next_cursor) : ''),{headers:{'X-Expected-Actor':actor}});
      if(epoch.current===request) setPage(previous=>({...next,data:{...next.data,items:[...(previous?.data.items ?? []),...next.data.items]}}));
    }catch(reason){if(epoch.current===request){setPage(null);failed(reason);}}
    finally{if(epoch.current===request)setBusy(false);}
  }
  const total=chapter.review_count ?? records.length;
  if(!total) return null;
  const paged=!!load && total>20;
  return <section aria-label="章节审查记录"><h5>章节审查记录（{page?.data.total ?? total}）</h5>
    {children(paged ? page?.data.items ?? [] : records)}
    {paged && (!page || page.meta.next_cursor) && <button disabled={busy} onClick={more}>{page?'加载更早的审查':'查看审查历史'}</button>}
  </section>;
}

export function ReviewRuns({ project, actor, api, write, failed, historyPage }: Props) {
  const root = '/api/v1/projects/' + project.id + '/review-runs';
  const storage = `rpb-review:${actor}:${project.id}`;
  const [runs, setRuns] = useState<Run[]>([]);
  const [run, setRun] = useState<Run | null>(null);
  const [outlineEditing,setOutlineEditing] = useState(false);
  const [retained,setRetained] = useState<Chapter|null>(null);
  const [openedBrief, setOpenedBrief] = useState('');
  const [brief, setBrief] = useState<ReviewBrief | null>(null);
  const [briefDraft, setBriefDraft] = useState<BriefDraft|null>(null);
  const [briefPreview, setBriefPreview] = useState<BriefPreview|null>(null);
  const [briefRisks, setBriefRisks] = useState<string[]>([]);
  const [chapter, setChapter] = useState<Chapter | null>(null);
  const [final, setFinal] = useState<Final|null>(null);
  const [finalDraft, setFinalDraft] = useState<FinalDraft|null>(null);
  const [issueForm, setIssueForm] = useState<{id:string;note:string}|null>(null);
  const [rejectProof, setRejectProof] = useState<{id:string; revision:string; proof:Preview}|null>(null);
  const [componentProof, setComponentProof] = useState<{
    revision:string; finalId:string; model:string; scope:'abstract'|'references'|'both'; proof:Preview
  }|null>(null);
  const [finalPreview, setFinalPreview] = useState<FinalizationPreview|null>(null);
  const [draft, setDraft] = useState('');
  const [conflict, setConflict] = useState<'reload'|'compare'|null>(null);
  const [alternatives, setAlternatives] = useState<LocalChapterDraft[]>([]);
  const localDraft = useRef<LocalChapterDraft | null>(null);
  const editorId = useRef('');
  const copiedFromOtherWindow = useRef(false);
  const lease = useRef(new DraftEditor());
  function resetLease() { lease.current.close(); lease.current = new DraftEditor(); }
  const [models, setModels] = useState<Model[]>([]);
  const [model, setModel] = useState('');
  const [topic, setTopic] = useState('');
  const [scope, setScope] = useState('');
  const [requirements, setRequirements] = useState('');
  const [preview, setPreview] = useState<{ kind: PreviewKind; data: Preview; revision: string; model: string } | null>(null);
  const [acknowledged, setAcknowledged] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const pending = useRef<{ signature: string; key: string } | null>(null);
  const mounted = useRef(false);
  const generation = useRef(0);
  const header = { headers: { 'X-Expected-Actor': actor } };
  const dirty = !!chapter?.content && draft !== chapter.content.content;
  const briefDirty = !!briefDraft && Object.keys(changesToBrief(briefDraft)).length > 0;
  const finalDirty = !!finalDraft && (finalDraft.markdown !== finalDraft.initial ||
    (finalDraft.finalId === final?.id && finalDraft.base !== final.revision && finalDraft.markdown !== final.content.content));
  const active = project.status === 'active';
  const hasVersion = !!project.default_knowledge_version_id;
  const outline = run?.outline;
  const selected = outline?.chapters.find(item => item.id === chapter?.id);
  const chapterBusy = !!run?.tasks.some(task => running(task) && task.target.id === chapter?.id);
  const canWrite = active && run?.lifecycle_status !== 'succeeded';
  const runPath = run ? root + '/' + run.id : '';
  const chapterPath = chapter ? runPath + '/chapters/' + chapter.id : '';
  function readChapter(owner:Run, id:string) {
    const entry=owner.chapter_summaries?.find(value=>value.id === id) ?? owner.retained_chapters?.find(value=>value.id === id);
    const paged=historyPage && (entry?.review_count ?? 0)>20 ? '?history_mode=paged' : '';
    return api<Chapter>(root+'/'+owner.id+'/chapters/'+id+paged,header);
  }
  const draftPrefix = storage + ':draft:';
  const draftKey = draftPrefix + run?.id + ':' + chapter?.id;

  useEffect(() => {
    if (!finalDirty && !briefDirty && !outlineEditing) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [finalDirty,briefDirty,outlineEditing]);
  useEffect(() => {
    setRetained(null);setOpenedBrief('');
    setBriefDraft(null); setBriefPreview(null);
    setBrief(null);
    setFinalPreview(null);
    setFinal(null);
    setFinalDraft(null);
    setIssueForm(null);
  }, [runPath]);
  useEffect(() => {
    let current = true;
    setBrief(null);
    if (runPath && openedBrief === runPath) {
      void api<ReviewBrief>(runPath + '/brief', header).then(saved => {
        if (current) setBrief(saved);
      }).catch(async reason => {
        if (!current) return;
        if (unavailableResource(reason)) {
          try { await api<Run>(runPath, header); }
          catch (parentReason) { if (current) problem(parentReason); return; }
        } else if (reason?.status === 401) {
          problem(reason); return;
        }
        if (current) {
          setOpenedBrief('');
          setError('输入简报暂不可读，请刷新后重试。');
        }
      });
    }
    return () => { current = false; };
  }, [openedBrief, runPath, actor, outline?.revision]);
  useEffect(() => {
    if (!run?.current_final_id) {
      setFinal(null);
      return;
    }
    let live = true;
    void api<Final>(runPath + '/finals/' + run.current_final_id, header)
      .then(value => { if (live) setFinal(value); })
      .catch(async reason => {
        if (!live) return;
        if (!unavailableResource(reason)) { problem(reason); return; }
        try {
          await api<Run>(runPath, header);
          if (live) { setFinal(null); setError('当前终稿暂不可读。'); }
        } catch (parentReason) { if (live) problem(parentReason); }
      });
    return () => { live = false; };
  }, [runPath, run?.current_final_id, run?.revision]);

  function updateDraft(markdown: string, base = localDraft.current?.base ?? chapter?.revision) {
    if (!chapter || !base) return;
    setDraft(markdown);
    if (!conflict && markdown === chapter.content?.content) {
      forgetChapterDraft(draftKey, copiedFromOtherWindow.current ? null : localDraft.current); localDraft.current = null; return;
    }
    if (!editorId.current) {
      editorId.current = crypto.randomUUID();
      resetLease(); void lease.current.claim(editorId.current);
    }
    const value = {id: editorId.current, base, markdown, at: Date.now()};
    try {
      persistChapterDraft(draftKey, value);
    } catch { setError('浏览器未能保存本地草稿，本窗口仍保留当前输入。'); }
    localDraft.current = value; copiedFromOtherWindow.current = false;
  }

  function problem(reason: unknown) {
    if (!mounted.current) return;
    const item = reason as { status?: number; code?: string };
    if (item.status === 401 || item.code === 'PERMISSION_CSRF_REJECTED') failed(reason);
    if ([401,403,404].includes(item.status ?? 0)) {
      if (item.status === 404) {
        const tabRun = sessionStorage.getItem(storage);
        const id = tabRun ?? localStorage.getItem(storage);
        const part = (tabRun ? sessionStorage : localStorage).getItem(storage + ':chapter');
        if (id) purgeChapterDrafts(draftPrefix + id + ':' + (part ? part + ':' : ''));
      } else purgeChapterDrafts(draftPrefix);
      sessionStorage.removeItem(storage); sessionStorage.removeItem(storage + ':chapter');
      resetLease(); localDraft.current = null; setConflict(null); setAlternatives([]);
      generation.current++;
      setRun(null); setChapter(null); setDraft(''); setRuns([]); setPreview(null);
      localStorage.removeItem(storage); localStorage.removeItem(storage + ':chapter');
    }
    setError(item.status === 412 ? '修订已变化。已保留当前输入，请核对最新内容再保存。' :
      item.code?.startsWith('STATE_CONFIRMATION_') ? '确认依据已变化，请重新预览。' :
      '综述操作未完成。' + (item.code ? ' ' + item.code : '请重试。'));
  }

  async function perform(action: () => Promise<void>) {
    if (inFlight.current) return;
    inFlight.current = true; setBusy(true); setError(''); generation.current++;
    try { await action(); }
    catch (reason) { if (mounted.current) problem(reason); }
    finally { inFlight.current = false; if (mounted.current) setBusy(false); }
  }
  async function command<T>(path: string, body: unknown, method?:string) {
    const signature = JSON.stringify([path, method, body]);
    if (pending.current?.signature !== signature) pending.current = { signature, key: crypto.randomUUID() };
    try {
      const response = method ? await write<T>(path, body, pending.current.key, actor, method)
        : await write<T>(path, body, pending.current.key, actor);
      pending.current = null;
      return response;
    } catch (reason) {
      const status = (reason as {status?: number}).status;
      if (status && status < 500) pending.current = null;
      throw reason;
    }
  }
  function displayChapter(value: Chapter | null, owner = run) {
    resetLease(); setChapter(value); setPreview(null); setConflict(null); setAlternatives([]);
    localDraft.current = null; editorId.current = ''; copiedFromOtherWindow.current = false;
    setDraft(value?.content?.content ?? '');
    for (const cache of [sessionStorage,localStorage]) {
      if (value) cache.setItem(storage + ':chapter', value.id);
      else cache.removeItem(storage + ':chapter');
    }
    if (!value || !owner || !active || owner.lifecycle_status === 'succeeded' || !value.content) return;
    const key = draftPrefix + owner.id + ':' + value.id;
    const entries = chapterDrafts(key);
    const cached = tabChapterDraft(key);
    const selectedDraft = cached ?? (sessionStorage.getItem(key) !== 'saved' && entries.length === 1 ? entries[0] : null);
    setAlternatives(entries.filter(item => item.id !== selectedDraft?.id));
    if (selectedDraft) {
      localDraft.current = selectedDraft; copiedFromOtherWindow.current = true; setDraft(selectedDraft.markdown);
      if (cached) {
        const custodian = lease.current;
        void custodian.claim(cached.id).then(owned => {
          if (lease.current !== custodian) { custodian.close(); return; }
          if (owned && localDraft.current === selectedDraft) {
            editorId.current = cached.id; copiedFromOtherWindow.current = false;
          }
        });
      }
      if (selectedDraft.base !== value.revision) setConflict('compare');
    }
  }
  function displayRun(value: Run) {
    setRun(value); setRuns(list => [value, ...list.filter(item => item.id !== value.id)]);
    sessionStorage.setItem(storage, value.id); localStorage.setItem(storage, value.id);
  }
  useEffect(() => {
    mounted.current = true;
    let live = true;
    async function load() {
      const epoch = generation.current;
      const [options, saved] = await Promise.all([
        api<{items: Model[]}>('/api/v1/me/model-options', header),
        api<{selection: Model | null; valid: boolean}>('/api/v1/me/model-selection', header),
      ]);
      if (!live) return;
      setModels(options.items.filter(item => item.available));
      if (saved.valid && saved.selection) setModel(modelValue(saved.selection));
      if (!hasVersion) return;
      const list = await api<{items: Run[]}>(root, header);
      if (!live || generation.current !== epoch) return;
      setRuns(list.items);
      const tabRun = sessionStorage.getItem(storage);
      const id = tabRun ?? localStorage.getItem(storage);
      if (!id) return;
      const current = await api<Run>(root + '/' + id, header);
      const chapterId = (tabRun ? sessionStorage : localStorage).getItem(storage + ':chapter');
      const restored = chapterId && current.outline?.chapters.some(item => item.id === chapterId)
        ? await readChapter(current,chapterId) : null;
      if (!live || generation.current !== epoch) return;
      displayRun(current); displayChapter(restored, current);
      if (chapterId && !restored) setError('上次打开的章节已不可用，已返回大纲。');
    }
    void load().catch(reason => { if (live) problem(reason); });
    return () => { live = false; mounted.current = false; generation.current++; resetLease(); };
  }, [root, actor, hasVersion]);

  const waiting = !!run?.tasks.some(running);
  useEffect(() => {
    if (!run || !waiting) return;
    let live = true, reading = false;
    const timer = window.setInterval(async () => {
      if (inFlight.current || reading) return;
      reading = true;
      const epoch = generation.current;
      try {
        const updated = await api<Run>(runPath, header);
        const current = chapterBusy && chapter ? await readChapter(updated,chapter.id) : null;
        if (!live || epoch !== generation.current) return;
        setRun(updated);
        if (current && !dirty && (current.unverified_draft?.task_id !== chapter?.unverified_draft?.task_id || current.revision !== chapter?.revision ||
          (current.review_count ?? current.review_history?.length) !== (chapter?.review_count ?? chapter?.review_history?.length))) displayChapter(current);
      } catch (reason) { if (live && epoch === generation.current) problem(reason); }
      finally { reading = false; }
    }, 900);
    return () => { live = false; window.clearInterval(timer); };
  }, [runPath, waiting, chapterPath, chapterBusy, chapter?.unverified_draft?.task_id, chapter?.revision, chapter?.review_history?.length, chapter?.review_count, dirty]);

  function leave(leavingRun = false) {
    if (leavingRun && outlineEditing && !window.confirm('大纲编辑或预览仍在进行。保留草稿并切换综述？')) return false;
    if (leavingRun && briefDirty && !window.confirm('简报仍有未保存的修改。放弃修改并切换综述？')) return false;
    if (leavingRun && finalDirty) return window.confirm('终稿仍有未保存的修改。放弃终稿修改并切换综述？');
    if (!dirty) return true;
    return window.confirm('本窗口的输入已保留为本地草稿。切换到其他对象？');
  }
  function create() {
    if (!leave(true)) return;
    void perform(async () => {
      const data = await command<{run: Run}>(root, {topic, scope, requirements, model_selection: JSON.parse(model)});
      if (!mounted.current) return;
      displayRun(data.run); displayChapter(null); setTopic(''); setScope(''); setRequirements('');
    });
  }
  function openPreview(kind: PreviewKind) {
    const revision = kind === 'outline' ? outline?.revision : chapter?.revision;
    if (!revision) return;
    void perform(async () => {
      const path = kind === 'outline' ? runPath + '/outline' : chapterPath;
      const body = kind === 'regenerate'
        ? {action: 'generate', expected_revision: revision, proposed_changes: {model_selection: JSON.parse(model)}}
        : {action: 'confirm', expected_revision: revision};
      const data = await write<Preview>(path + '/action-preview', body, undefined, actor);
      if (mounted.current) { setPreview({kind, revision, data, model}); setAcknowledged([]); }
    });
  }
  async function editBrief(save:boolean) {
    if (!brief || !briefDraft || brief.revision !== briefDraft.base.revision || !canWrite) return;
    const changes = changesToBrief(briefDraft);
    const expected_revision = briefDraft.base.revision;
    try {
      if (!save) {
        const value = await write<BriefPreview>(runPath+'/brief/action-preview',
          {action:'edit', expected_revision, proposed_changes:changes},undefined,actor);
        if (mounted.current) {setBriefPreview(value); setBriefRisks([]);}
        return;
      }
      if (!briefPreview) return;
      const saved = await write<ReviewBrief>(runPath+'/brief',
        {...changes,expected_revision,confirmation_token:briefPreview.confirmation_token,acknowledged_risk_ids:briefRisks},undefined,actor,'PATCH');
      if (!mounted.current) return;
      setBrief(saved); setBriefDraft(null); setBriefPreview(null);
      setFinalPreview(null); setPreview(null);
      await refreshRun();
      if (chapter) {
        const detail = await api<Chapter>(chapterPath,header);
        if (mounted.current) {
          if (dirty && chapter.revision !== detail.revision) setConflict('compare');
          setChapter(detail);
        }
      }
    } catch (reason) {
      setBriefPreview(null);
      if ((reason as {status?:number}).status === 412) {
        const latest = await api<ReviewBrief>(runPath+'/brief',header);
        if (mounted.current) setBrief(latest);
      }
      throw reason;
    }
  }
  function impactLabel(item:ImpactItem) {
    const obj = item.object;
    if (!obj) return item.reason;
    const name = obj.type === 'review_chapter' ? outline?.chapters.find(ch=>ch.id===obj.id)?.title || obj.id :
      obj.type === 'review_outline' ? '大纲 '+(outline?.title || obj.id) : obj.type === 'review_brief' ? '输入简报' : obj.id;
    return [name,item.confirmation_revision || obj.revision,item.reason].filter(Boolean).join(' · ');
  }
  async function refreshRun() {
    const updated = await api<Run>(runPath, header);
    if (mounted.current) displayRun(updated);
    return updated;
  }
  async function sourceFailure(reason: unknown) {
    if (!run) return;
    const epoch = generation.current;
    setError('此引用的原版来源暂时不可读。');
    try { await api<Run>(runPath, header); }
    catch (parentReason) { if (mounted.current && epoch === generation.current) problem(parentReason); return; }
    if ((reason as {status?:number}).status === 401 && mounted.current && epoch === generation.current) problem(reason);
  }
  function generate() {
    if (!chapter || !model || dirty) return;
    if (chapter.content && (chapter.confirmed_revision === chapter.revision || chapter.content.content_state !== 'agent_draft')) { openPreview('regenerate'); return; }
    void perform(async () => {
      await command(chapterPath + '/generate', {expected_revision: chapter.revision, model_selection: JSON.parse(model), acknowledged_risk_ids: []});
      await reloadChapterAndRun();
    });
  }
  function registerChapterSource() {
    if (!chapter || dirty) return;
    void perform(async () => {
      const updated = await command<Chapter>(chapterPath + '/source', {expected_revision:chapter.revision});
      if (mounted.current) displayChapter(updated);
    });
  }
  function reviewChapter() {
    if (!chapter || !model || dirty) return;
    void perform(async () => {
      try {
        await command(chapterPath + '/review', {expected_revision:chapter.revision,
          model_selection:JSON.parse(model), acknowledged_risk_ids:[]});
        await reloadChapterAndRun();
      } catch (reason) {
        if (mounted.current && (reason as {code?:string}).code === 'STATE_OPERATION_NOT_ALLOWED') {
          setError('无法重审。请核对当前修订的资料分类和项目的 Agent 读取设置。');
          return;
        }
        throw reason;
      }
    });
  }
  async function reloadChapterAndRun() {
    const updated = await api<Run>(runPath, header);
    // Terminal status and the published text share a commit. Read the text after the status.
    const detail = await api<Chapter>(chapterPath, header);
    if (mounted.current) { displayRun(updated); displayChapter(detail); }
  }
  function confirm() {
    if (!preview) return;
    void perform(async () => {
      const body = {expected_revision: preview.revision, confirmation_token: preview.data.confirmation_token, acknowledged_risk_ids: acknowledged};
      if (preview.kind === 'outline') { await command(runPath + '/outline/confirm', body); await refreshRun(); }
      else if (preview.kind === 'confirmChapter') {
        try {
          const updated = await command<Chapter>(chapterPath + '/confirm', body);
          if (mounted.current) displayChapter(updated);
          await refreshRun();
        } catch (reason) {
          const issue = reason as {status?: number; code?: string};
          if (issue.status === 412 || issue.code === 'STATE_CONFIRMATION_STALE') {
            if (mounted.current) setPreview(null);
            await reloadChapterAndRun();
          }
          throw reason;
        }
      }
      else { await command(chapterPath + '/generate', {...body, model_selection: JSON.parse(preview.model)}); await reloadChapterAndRun(); }
      if (mounted.current) setPreview(null);
    });
  }
  function save(issue?: Issue) {
    if (!chapter || !dirty || conflict) return;
    void perform(async () => {
      try {
        const expected_revision = localDraft.current?.base ?? chapter.revision;
        const updated = issue
          ? await command<Chapter>(chapterPath + '/issues/' + issue.id + '/resolve', {
            expected_revision, issue_revision: issue.revision, action: 'apply', replacement_markdown: draft,
          })
          : await write<Chapter>(chapterPath, {expected_revision, markdown: draft}, undefined, actor, 'PATCH');
        if (mounted.current) { forgetChapterDraft(draftKey, copiedFromOtherWindow.current ? null : localDraft.current); displayChapter(updated, run); }
      } catch (reason) {
        if (mounted.current && (reason as {status?:number}).status === 412) setConflict('reload');
        throw reason;
      }
    });
  }
  function ignore(issue: Issue) {
    if (!chapter || dirty || conflict) return;
    void perform(async () => {
      try {
        const updated = await command<Chapter>(chapterPath + '/issues/' + issue.id + '/resolve', {
          expected_revision: chapter.revision, issue_revision: issue.revision, action: 'ignore',
        });
        if (mounted.current) displayChapter(updated);
      } catch (reason) {
        if ((reason as {status?:number}).status === 412) await reloadChapterAndRun();
        throw reason;
      }
    });
  }
  function readConflict() {
    void perform(async () => {
      const latest = await api<Chapter>(chapterPath, header);
      if (mounted.current) { setChapter(latest); setConflict('compare'); }
    });
  }
  function adoptServer() {
    forgetChapterDraft(draftKey, copiedFromOtherWindow.current ? null : localDraft.current);
    displayChapter(chapter, run); setError('');
  }
  function keepDraft() {
    if (!chapter) return;
    if (draft === chapter.content?.content) { adoptServer(); return; }
    updateDraft(draft, chapter.revision); setConflict(null); setError('');
  }
  const currentSection = useRef<HTMLElement>(null);
  function openChapter(id:string) {
    if (!run) return;
    if (leave()) void perform(async () => {
      const next = await readChapter(run,id);
      if (mounted.current) {
        displayChapter(next);
        requestAnimationFrame(()=>currentSection.current?.focus());
      }
    });
  }
  const locked = busy || !!preview;
  const finalBusy = waiting || locked || dirty;
  const finalWritable = canWrite && final?.acceptance === 'accepted';
  const finalConflict = !!finalDraft && (finalDraft.finalId !== final?.id || finalDraft.base !== final.revision);
  function previewFinalization() {
    void perform(async () => {
      const query = final?.content.content_state?.startsWith('manual_') && model ? '?model_selection='+encodeURIComponent(model) : '';
      const value = await api<FinalizationPreview>(runPath + '/finalization-preview'+query, header);
      if (mounted.current) setFinalPreview({...value,selectedModel:model});
    });
  }
  function finalImpact(proof:Preview) {
    const names:Record<string,string> = {body:'正文',abstract:'摘要',references:'参考文献'};
    return <ul>{proof.affected_items.map((item,i)=><li key={i}>{impactLabel(item)} · {item.content_scope?.map(s=>names[s] ?? s).join('、')}</li>)}
      {proof.retained_items?.map((item,i)=><li key={'retained'+i}>{item.reason}</li>)}</ul>;
  }
  function finalize() {
    if (!finalPreview || finalPreview.blocked_reasons.length || !model || finalPreview.selectedModel !== model) return;
    void perform(async () => {
      try {
        await command(runPath + '/finalize', {
          expected_revision:finalPreview.revision, source_revisions:finalPreview.source_revisions,
          confirmation_token:finalPreview.confirmations?.[0]?.confirmation_token,
          model_selection:JSON.parse(model), acknowledged_risk_ids:[],
        });
        setFinalPreview(null);
        await refreshRun();
      } catch (reason) {
        if (mounted.current) setFinalPreview(null);
        throw reason;
      }
    });
  }
  function regenerateComponent(scope: 'abstract'|'references'|'both', confirmed = false) {
    if (!final || !model || finalDraft) return;
    const base = runPath + '/finals/' + final.id;
    const parameters = {components:scope === 'both' ? ['abstract','references'] : [scope], model_selection:JSON.parse(model)};
    const proof = componentProof;
    void perform(async () => {
      if (!confirmed && final.content.content_state?.startsWith('manual_')) {
        const previewData = await write<Preview>(base + '/action-preview',
          {expected_revision:final.revision, action:'generate_components', proposed_changes:parameters}, undefined, actor);
        if (mounted.current) setComponentProof({revision:final.revision, finalId:final.id, model, scope, proof:previewData});
        return;
      }
      if (confirmed && (!proof || proof.model !== model || proof.finalId !== final.id ||
          proof.revision !== final.revision || proof.scope !== scope)) return;
      setComponentProof(null);
      await command(base + '/generate-components', {...parameters, expected_revision:final.revision,
        acknowledged_risk_ids:[], confirmation_token:confirmed ? proof?.proof.confirmation_token : undefined});
      await refreshRun();
    });
  }
  function rejectFinal(confirmed = false) {
    if (!final || finalDraft) return;
    const base = runPath + '/finals/' + final.id;
    void perform(async () => {
      if (!confirmed) {
        const result = await write<Preview>(base + '/action-preview',
          {action:'reject', expected_revision:final.revision}, undefined, actor);
        if (mounted.current) setRejectProof({id:final.id, revision:final.revision, proof:result});
        return;
      }
      if (rejectProof?.id !== final.id || rejectProof.revision !== final.revision) return;
      await command(base + '/reject', {expected_revision:final.revision,
        acknowledged_risk_ids:[], confirmation_token:rejectProof.proof.confirmation_token});
      setRejectProof(null);
      setFinal(null);
      await refreshRun();
    });
  }
  function reviewFinal() {
    if (!final || !model) return;
    void perform(async () => {
      await command(runPath + '/finals/' + final.id + '/review', {
        expected_revision:final.revision, model_selection:JSON.parse(model), acknowledged_risk_ids:[],
      });
      await refreshRun();
    });
  }
  async function reloadFinal() {
    const latest = await refreshRun();
    let updated = null;
    if (latest.current_final_id) {
      try { updated = await api<Final>(runPath + '/finals/' + latest.current_final_id, header); }
      catch (reason) { if (!unavailableResource(reason)) throw reason; }
    }
    if (mounted.current) setFinal(updated);
    return updated;
  }
  function saveFinal() {
    if (!final || !finalDraft || !finalWritable || finalConflict) return;
    const {base, markdown} = finalDraft;
    void perform(async () => {
      const path = runPath + '/finals/' + final.id;
      try {
        const saved = await write<Final>(path, {expected_revision:base, markdown}, undefined, actor, 'PATCH');
        if (mounted.current) { setFinal(saved); setFinalDraft(null); }
        await refreshRun();
      } catch (reason) {
        if (![404,409,412].includes((reason as {status?:number}).status ?? 0)) throw reason;
        const latest = await reloadFinal();
        if (!mounted.current) return;
        if (latest?.id === final.id && latest.content.content === markdown) setFinalDraft(null);
        else setError('终稿已变化或暂不可编辑。已保留本窗口的输入。');
      }
    });
  }
  function resolveFinalIssue(issue: Issue, action: 'handled'|'ignore') {
    if (!final || !finalWritable || issue.resolution !== 'open' || issueForm?.id !== issue.id) return;
    void perform(async () => {
      try {
        const saved = await command<Final>(runPath + '/finals/' + final.id + '/issues/' + issue.id + '/resolve', {
          expected_revision:final.revision, issue_revision:issue.revision, action,
          note:issueForm.note.trim() || null,
        });
        if (mounted.current) { setFinal(saved); setIssueForm(null); }
        await refreshRun();
      } catch (reason) {
        if (![404,409,412].includes((reason as {status?:number}).status ?? 0)) throw reason;
        await reloadFinal();
        if (mounted.current) setError('终审意见已变化，请核对最新记录。');
      }
    });
  }
  function downloadFinal() {
    if (!final) return;
    void perform(async () => {
      const path = runPath + '/finals/' + final.id + '/download';
      const query = new URLSearchParams({expected_revision:final.revision});
      const response = await fetch(path + '?' + query, {...header, credentials:'same-origin'});
      if (!response.ok) {
        const value = await response.json();
        if (response.status === 404 || response.status === 412) {
          await refreshRun();
          if (mounted.current) setError('当前终稿已变化，请核对最新修订后下载。');
          return;
        }
        throw Object.assign(new Error('暂时无法下载终稿。'), {status:response.status, code:value.error?.code});
      }
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement('a');
      link.href = url;
      link.download = 'review-' + final.id + '.md';
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    });
  }
  function completeRun() {
    if (!run?.revision || !final || briefDirty) return;
    void perform(async () => {
      try {
        const completed = await command<Run>(runPath + '/complete', {
          expected_revision:run.revision, final_id:final.id, final_revision:final.revision,
        });
        if (mounted.current) {
          setFinalPreview(null);
          displayRun(completed);
        }
      } catch (reason) {
        if ([409, 412].includes((reason as {status?:number}).status ?? 0)) await refreshRun();
        throw reason;
      }
    });
  }
  return <section aria-label="主题综述" className="panel">
    <h2>主题综述</h2>
    {error && <p role="alert">{error}</p>}
    <form onSubmit={event => { event.preventDefault(); create(); }}>
      <fieldset disabled={locked || !active || !hasVersion}>
        <label>综述模型<select aria-label="综述模型" value={model} onChange={event => setModel(event.target.value)}>
          <option value="">选择已测试模型</option>{models.map(item => <option key={modelValue(item)} value={modelValue(item)}>{item.label ?? item.model_id}</option>)}
        </select></label>
        <label>综述主题<input required maxLength={200000} value={topic} onChange={event => setTopic(event.target.value)}/></label>
        <label>综述范围<input maxLength={10000} value={scope} onChange={event => setScope(event.target.value)}/></label>
        <label>写作要求<input maxLength={10000} value={requirements} onChange={event => setRequirements(event.target.value)}/></label>
        <button disabled={!topic.trim() || !model}>生成大纲</button>
      </fieldset>
    </form>
    {!hasVersion && <p>发布项目知识版本后即可创建综述。</p>}
    {runs.length > 0 && <nav aria-label="已有综述">{runs.map(item => <button key={item.id} disabled={locked || item.id === run?.id} onClick={() => {
      if (leave(true)) void perform(async () => {
        const value = await api<Run>(root + '/' + item.id, header);
        if (mounted.current) { displayRun(value); displayChapter(null); }
      });
    }}>{item.topic}</button>)}</nav>}
    {run && <article aria-label="当前综述">
      <h3>{run.topic}</h3>
      <p>本次操作知识版本 {run.last_execution_knowledge_version_id}</p>
      {run.last_execution_knowledge_version_id !== run.latest_knowledge_version_id && <p role="status">检测到知识库版本更新</p>}
      <button aria-expanded={openedBrief === runPath} disabled={busy} onClick={() => {
        if (openedBrief === runPath && briefDirty && !window.confirm('放弃未保存的简报修改并收起？')) return;
        setBriefDraft(null); setBriefPreview(null); setOpenedBrief(openedBrief === runPath ? '' : runPath);
      }}>{openedBrief === runPath ? '收起输入简报' : '打开输入简报'}</button>
      {openedBrief === runPath && brief && <section aria-label="已保存的输入简报">
        <h4>{brief.trace?.source_action === 'Review.EditBrief' ? '当前人工修订的输入' : '用户原始输入'}</h4>
        <dl><dt>主题</dt><dd>{brief.topic}</dd><dt>范围</dt><dd>{brief.scope || '未填写'}</dd>
          <dt>写作要求</dt><dd>{brief.requirements || '未填写'}</dd></dl>
        <h4>Agent 扩写结果</h4>
        {brief.expanded_brief && brief.expanded_brief_source_revision && brief.expanded_brief_source_revision !== brief.revision &&
          <p>扩写依据较早的简报修订 {brief.expanded_brief_source_revision}</p>}
        {brief.expanded_brief ? <dl>
          <dt>扩写主题</dt><dd>{brief.expanded_brief.topic}</dd>
          <dt>扩写范围</dt><dd>{brief.expanded_brief.scope}</dd>
          <dt>研究背景</dt><dd>{brief.expanded_brief.background}</dd>
        </dl> : <p>未记录</p>}
        <p>简报修订 {brief.revision}</p><p>简报知识版本 {brief.knowledge_version_id || '未记录'}</p>
        {brief.trace && <p>简报来源 {brief.trace.source_action} · {brief.trace.actor_id} · {brief.trace.at}</p>}
        {canWrite && !briefDraft && <button disabled={locked || waiting} onClick={() => setBriefDraft({base:brief,fields:{topic:brief.topic,scope:brief.scope,requirements:brief.requirements}})}>编辑输入简报</button>}
        {canWrite && briefDraft && <section aria-label="编辑输入简报">
          {briefFields.map(key=><label key={key}>{briefLabels[key]}<textarea disabled={busy || !!briefPreview} value={briefDraft.fields[key]}
            maxLength={key === 'topic' ? 200000 : 10000} onChange={e=>setBriefDraft({...briefDraft,fields:{...briefDraft.fields,[key]:e.target.value}})}/></label>)}
          {briefDraft.base.revision !== brief.revision && <button disabled={busy} onClick={()=>{
            const changed = changesToBrief(briefDraft);
            setBriefDraft({base:brief,fields:{topic:brief.topic,scope:brief.scope,requirements:brief.requirements,...changed}});
          }}>核对已保存简报后保留修改并采用最新修订</button>}
          {!briefPreview && <button disabled={locked || waiting || !briefDirty || !briefDraft.fields.topic.trim() || briefDraft.base.revision !== brief.revision}
            onClick={()=>void perform(()=>editBrief(false))}>预览简报修改影响</button>}
          {briefPreview && <section role="dialog" aria-label="简报修改影响">
            <h5>受影响的内容及确认</h5>
            <ul>{briefPreview.affected_items.map((item,i)=><li key={i}>{impactLabel(item)}</li>)}</ul>
            {!!briefPreview.retained_items.length && <><h5>保留内容</h5><ul>{briefPreview.retained_items.map((item,i)=><li key={i}>{impactLabel(item)}</li>)}</ul></>}
            {briefPreview.risks.map(risk=><label key={risk.id}><input type="checkbox" disabled={busy} checked={briefRisks.includes(risk.id)}
              onChange={e=>setBriefRisks(e.target.checked ? [...briefRisks,risk.id] : briefRisks.filter(id=>id!==risk.id))}/>{risk.message}</label>)}
            {briefPreview.blocked_reasons.map(reason=><p key={reason}>{finalBlockers[reason] ?? reason}</p>)}
            <button disabled={busy} onClick={()=>setBriefPreview(null)}>返回修改</button>
            <button disabled={busy || waiting || !!briefPreview.blocked_reasons.length || briefPreview.risks.some(r=>!briefRisks.includes(r.id))}
              onClick={()=>void perform(()=>editBrief(true))}>确认影响并保存简报</button>
          </section>}
          <button disabled={busy} onClick={()=>{setBriefDraft(null);setBriefPreview(null);}}>取消简报编辑</button>
        </section>}
      </section>}
      {run.brief_source_id && <ResearchInputClassification key={run.brief_source_id} subject="brief" source={run.brief_source_id} project={project.id} actor={actor} disabled={busy || !canWrite} api={api} write={write} failed={problem}/>}
      <ReviewProgress tasks={run.tasks} chapters={outline?.chapters ?? []} summaries={run.chapter_summaries}
        previewTask={chapter?.unverified_draft?.task_id} selected={chapter?.id} locked={locked} open={outline?.confirmed_revision ? openChapter : undefined}
        cancel={canWrite ? task=>void perform(async()=>{
          await command(runPath+'/tasks/'+encodeURIComponent(task.task_id)+'/cancel',
            {expected_revision:task.revision,attempt_id:task.attempt_id});
          if (chapterBusy && !dirty) await reloadChapterAndRun();
          else await refreshRun();
        }) : undefined}/>
      {!outline && !waiting && canWrite && <button disabled={locked || !model} onClick={() => void perform(async () => {
        const resource = await api<Run & {revision:string}>(runPath, header);
        await command(runPath + '/outline/generate', {expected_revision: resource.revision, model_selection: JSON.parse(model), acknowledged_risk_ids: []});
        await refreshRun();
      })}>重新生成大纲</button>}
      {outline && <section aria-label="综述大纲"><h4>{outline.title}</h4><p>{outline.abstract_prompt}</p>
        {outline.trace && <details><summary>大纲修改记录</summary><dl>
          <dt>内容状态</dt><dd>{outline.content_state==='manual_edit'?'人工修改':outline.content_state==='manual_confirm'?'人工确认':'生成草稿'}</dd>
          <dt>最后修改者</dt><dd>{outline.trace.actor_id ?? 'Agent'}</dd><dt>修改时间</dt><dd>{outline.trace.at}</dd>
          <dt>来源动作</dt><dd>{outline.trace.source_action}</dd><dt>内容修订</dt><dd>{outline.revision}</dd></dl></details>}
        <ol>{outline.chapters.map(item => <li key={item.id}>
          <button disabled={locked || !outline.confirmed_revision} aria-label={'打开章节 ' + item.title} onClick={()=>openChapter(item.id)}>{item.title}</button>
          {run.chapter_summaries?.some(ch=>ch.id === item.id && ch.brief_reconfirmation_required) && <p>简报已修改，此章待重新确认。</p>}
          {run.chapter_summaries?.some(ch=>ch.id===item.id && ch.outline_reconfirmation_required) && <p>大纲已修改，此章待重新确认。</p>}
          <p>{item.key_points.join(' · ')}</p><p>{item.support_summary}</p>
          {outline.chapter_support?.[item.id] && <details><summary>查看本章大纲支撑 · {outline.support_version}</summary>
            <ReviewReferences key={item.id+outline.revision+outline.support_version+(outline.assessment_id ?? '')} label="大纲支撑证据" project={project.id} actor={actor}
              references={outline.chapter_support[item.id]} markdown="" api={api} failed={sourceFailure}/>
          </details>}
          {!!item.risk_codes.length && <p>证据支撑提示 {item.risk_codes.join('、')}</p>}
        </li>)}</ol>
        {!!run.retained_chapters?.length && <details><summary>保留的旧章正文</summary>
          {run.retained_chapters.map(ch=><button key={ch.id} disabled={busy} onClick={()=>void perform(async()=>{
            const value=await readChapter(run,ch.id);
            if (mounted.current) setRetained(value);
          })}>查看旧章 {ch.title}</button>)}
          {retained && run.retained_chapters.some(ch=>ch.id===retained.id) && <section aria-label="保留的旧章">
            <h5>{run.retained_chapters.find(ch=>ch.id===retained.id)?.title}</h5><p>正文修订 {retained.revision}</p>
            {retained.confirmed_revision && <p>原确认修订 {retained.confirmed_revision}</p>}
            <pre>{retained.content?.content}</pre>
            {<ChapterReviewPages chapter={retained} key={retained.id+retained.revision} path={runPath+'/chapters/'+retained.id} actor={actor} load={historyPage} failed={sourceFailure}>{records=>records.map(record=><section key={record.id}><h5>审查 · {record.knowledge_version_id}</h5>
              {record.content_revision !== retained.revision && <HistoricalChapterSidebar key={retained.id + record.content_revision}
                chapter={retained.id} revision={record.content_revision} path={runPath+'/chapters/'+retained.id}
                project={project.id} actor={actor} api={api} failed={sourceFailure}/>}
              {record.incomplete && <p>该次自审未完成。</p>}
              {record.issues.map(i=><p key={i.id}>{i.description} {i.suggestion}</p>)}</section>)}</ChapterReviewPages>}
            <ReviewReferences key={retained.id+retained.revision} project={project.id} actor={actor} api={api} failed={sourceFailure}
              chapterVersion={retained.knowledge_version_id} chapterRevision={retained.revision} reviews={retained.review_history} markdown={retained.content?.content ?? ''} citationFormat={retained.citation_format} references={retained.evidence}/>
          </section>}
        </details>}
        {outline.review_issues.map(issue => <p key={issue.id}>{issue.description} {issue.suggestion}</p>)}
        {canWrite && <ReviewOutlineActions key={runPath} draftKey={draftPrefix+run.id+':outline'} outline={outline} model={model}
          disabled={locked || waiting || dirty || briefDirty || finalDirty} onEditing={setOutlineEditing} perform={perform}
          refresh={async()=>{await refreshRun();displayChapter(null);setFinalPreview(null);}}
          request={async(suffix,body,method)=>{
            try {
              return suffix==='/action-preview' ? await write(runPath+'/outline'+suffix,body,undefined,actor)
                : await command(runPath+'/outline'+suffix,body,method);
            } catch (reason) {
              const problem=reason as {status?:number;code?:string};
              if (problem.status===412 || problem.code==='STATE_CONFIRMATION_STALE') await refreshRun();
              throw reason;
            }
          }}/>}
        {!!outline.review_history?.length && <details><summary>大纲审查记录（{outline.review_history.length}）</summary>
          {outline.review_history.map(entry=><section key={entry.id}><h5>{entry.content_revision===outline.revision?'当前修订':'历史修订'} · 知识版本 {entry.knowledge_version_id}</h5>
            <p>大纲修订 {entry.content_revision}</p>{entry.issues.length ? <ul>{entry.issues.map(i=><li key={i.id}>{i.description} {i.suggestion}</li>)}</ul> : <p>本次未提出审查意见。</p>}</section>)}</details>}
        {outline.review_source_id && <ResearchInputClassification key={outline.review_source_id} subject="outline" source={outline.review_source_id} project={project.id} actor={actor} disabled={busy || !canWrite} api={api} write={write} failed={problem}/>}
        {outline.assessment_required && <p role="status">此修订须先完成独立审查，才能确认大纲。</p>}
        {outline.confirmed_revision ? <p>大纲已确认</p> : <button disabled={locked || !canWrite || waiting || outlineEditing || outline.assessment_required} onClick={() => openPreview('outline')}>{outline.brief_reconfirmation_required ? '重新确认大纲' : '确认大纲'}</button>}
      </section>}
      {(outline?.confirmed_revision || (outline && final)) && <section aria-label="综述终稿">
        <h4>综述终稿</h4>
        {!!run?.rejected_finals?.length && <details><summary>终稿拒绝记录（{run.rejected_finals.length}）</summary>
          {run.rejected_finals.map(record=><p key={record.id}>已拒绝 · 稿件 {record.id} · 修订 {record.revision} · {record.actor_id} · <time dateTime={record.at}>{record.at}</time> · {record.source_action}</p>)}
        </details>}
        {canWrite && <button disabled={finalBusy || !!finalDraft} onClick={previewFinalization}>查看汇总来源</button>}
        {finalPreview && <section aria-label="终稿汇总来源">
          <p>已确认必需章节 {finalPreview.required_chapters.filter(item => item.confirmed_revision).length} / {finalPreview.required_chapters.length}</p>
          <ul>{finalPreview.source_revisions.chapters.map(item => <li key={item.chapter_id}>
            {outline.chapters.find(ch => ch.id === item.chapter_id)?.title} · {item.revision}
          </li>)}</ul>
          {finalPreview.blocked_reasons.map(reason => <p key={reason}>{finalBlockers[reason] ?? reason}</p>)}
          {finalPreview.confirmations?.map(proof=><div key={proof.confirmation_token}>{finalImpact(proof)}</div>)}
          <button disabled={finalBusy || !!finalDraft || !model || model !== finalPreview.selectedModel || !!finalPreview.blocked_reasons.length} onClick={finalize}>{finalPreview.confirmations?.length ? '确认重汇总并替换当前稿' : '汇总终稿并终审'}</button>
        </section>}
        {final && <section aria-label="已保存终稿">
          <p>当前稿已保存 · 修订 {final.revision} · 知识版本 {final.knowledge_version_id}</p>
          {run?.lifecycle_status === 'succeeded' && <p role="status">综述已完成，仅供阅读和下载。</p>}
          <button disabled={busy} onClick={downloadFinal}>下载终稿 Markdown</button>
          {finalWritable && <button disabled={finalBusy || outlineEditing || !!finalDraft || briefDirty || !run?.revision || outline.brief_reconfirmation_required || run.chapter_summaries?.some(ch=>ch.brief_reconfirmation_required || ch.outline_reconfirmation_required) || outline.assessment_required} onClick={completeRun}>完成综述</button>}
          {finalWritable && !finalDraft && <button disabled={finalBusy} onClick={() => {
            setIssueForm(null);
            setFinalDraft({finalId:final.id, base:final.revision, initial:final.content.content, markdown:final.content.content});
          }}>编辑终稿</button>}
          {finalWritable && !finalDraft && <div>
            <button disabled={finalBusy || !model} onClick={()=>regenerateComponent('abstract')}>重新生成摘要</button>
            <button disabled={finalBusy || !model} onClick={()=>regenerateComponent('references')}>重新生成参考文献</button>
            <button disabled={finalBusy || !model} onClick={()=>regenerateComponent('both')}>同时重新生成摘要和参考文献</button>
            {componentProof?.finalId === final.id && componentProof.revision === final.revision && componentProof.model === model &&
              <div role="group" aria-label="确认替换终稿组件">
                {finalImpact(componentProof.proof)}
                <button disabled={finalBusy} onClick={()=>regenerateComponent(componentProof.scope, true)}>确认替换</button>
                <button onClick={()=>setComponentProof(null)}>保留当前稿</button>
              </div>}
          </div>}
          {finalWritable && !finalDraft && <div>
            <button disabled={finalBusy} onClick={()=>rejectFinal()}>拒绝此终稿</button>
            {rejectProof?.id === final.id && rejectProof.revision === final.revision && <div role="group" aria-label="确认拒绝终稿">
              {finalImpact(rejectProof.proof)}
              <button disabled={finalBusy} onClick={()=>rejectFinal(true)}>确认拒绝此稿</button>
              <button onClick={()=>setRejectProof(null)}>保留此稿</button>
            </div>}
          </div>}
          {final.source_outline_revision && <details><summary>终稿来源与确认状态</summary>
            <p>{final.source_outline_title ?? '大纲'} · 大纲修订 {final.source_outline_revision} · {outline.confirmed_revision === final.source_outline_revision &&
              !outline.brief_reconfirmation_required ? '当前确认一致' : '当前确认已变化'}</p>
            {final.source_outline_confirmation?.revision === final.source_outline_revision && final.source_outline_confirmation
              ? <p>大纲确认人 {final.source_outline_confirmation.actor_id} · <time dateTime={final.source_outline_confirmation.at}>{final.source_outline_confirmation.at}</time> · 知识版本 {final.source_outline_confirmation.knowledge_version_id}
                {!!final.source_outline_confirmation.risks?.length && ' · 已确认风险 '+final.source_outline_confirmation.risks.join('、')}</p>
              : <p>此稿未记录汇总时的大纲确认明细。</p>}
            <ul>{final.source_chapter_revisions?.map(source=>{
              const chapterSource = run?.chapter_summaries?.find(item=>item.id === source.chapter_id);
              const consistent = chapterSource?.confirmed_revision === source.revision &&
                !chapterSource?.brief_reconfirmation_required && !chapterSource?.outline_reconfirmation_required;
              return <li key={source.chapter_id}>{final.source_chapter_titles?.[source.chapter_id] ?? (chapterSource?.revision === source.revision ? chapterSource.title : undefined) ?? source.chapter_id} · 修订 {source.revision} · {consistent ? '当前确认一致' : '当前确认已变化'}</li>;
            })}</ul>
          </details>}
          {finalWritable && final.review_source_id === final.revision && <ResearchInputClassification key={'final-source-'+final.revision}
            subject="final" source={final.revision} project={project.id} actor={actor}
            disabled={finalBusy || !!finalDraft} api={api} write={write} failed={sourceFailure}/>}
          {final.trace && <p>{final.content.content_state === 'manual_edit' ? '人工修改' : '生成草稿'} · {final.trace.actor_id ?? 'Agent'} · <time dateTime={final.trace.at}>{final.trace.at}</time> · {final.trace.source_action}</p>}
          <ReviewReferences key={final.revision} label="终稿引用" project={project.id} actor={actor}
            manuscript={!finalDraft || finalConflict ? {text:final.content.content, occurrences:final.citation_occurrences} : undefined}
            citationFormat={final.citation_format} references={final.references} markdown='' api={api} failed={sourceFailure}/>
          {final.citation_issues.map(issue => <p key={issue.id}>{issue.description} {issue.suggestion}</p>)}
          <section aria-label="终审记录">
            {final.review_history.map(entry => <div key={entry.id}>
              <h5>{entry.content_revision === final.revision ? '当前修订终审' : '对应旧稿'} · {entry.knowledge_version_id}</h5>
              {entry.issues.map(issue => <div key={issue.id}>
                <p>{issue.description} {issue.suggestion}
                  {issue.resolution === 'ignored' && <span> · 已忽略{issue.note ? '：' + issue.note : ''}</span>}
                  {issue.resolution === 'handled' && <span> · 已处理{issue.note ? '：' + issue.note : ''}</span>}
                </p>
                {finalWritable && !finalDraft && issue.resolution === 'open' && (issueForm?.id === issue.id
                  ? <div role="group" aria-label="处理终审意见">
                    <label>处理说明（可选）<input value={issueForm.note} maxLength={10000} disabled={finalBusy} onChange={event => setIssueForm({id:issue.id,note:event.target.value})}/></label>
                    <button disabled={finalBusy} onClick={() => resolveFinalIssue(issue,'handled')}>标记已处理</button>
                    <button disabled={finalBusy} onClick={() => resolveFinalIssue(issue,'ignore')}>忽略意见</button>
                    <button disabled={locked} onClick={() => setIssueForm(null)}>取消处理</button>
                  </div>
                  : <button disabled={finalBusy} onClick={() => setIssueForm({id:issue.id,note:''})}>处理意见</button>)}
              </div>)}
              {!entry.issues.length && <p>本次终审无修改建议。</p>}
            </div>)}
          </section>
          {finalWritable && <button disabled={finalBusy || !!finalDraft || !model} onClick={reviewFinal}>重新终审</button>}
        </section>}
        {finalDraft && <section aria-label="编辑终稿">
          <label>终稿 Markdown<textarea rows={14} maxLength={200000} value={finalDraft.markdown} readOnly={!finalWritable} disabled={busy} onChange={event => setFinalDraft({...finalDraft,markdown:event.target.value})}/></label>
          {finalConflict && <p>本窗口的编辑基于修订 {finalDraft.base}。请先核对最新保存稿。</p>}
          {finalConflict && finalWritable && final?.id === finalDraft.finalId &&
            <button disabled={finalBusy} onClick={() => setFinalDraft({...finalDraft,base:final.revision,initial:final.content.content})}>保留本窗口编辑并采用最新修订号</button>}
          <button disabled={finalBusy || !finalWritable || finalConflict || !finalDraft.markdown.trim() || finalDraft.markdown === final?.content.content} onClick={saveFinal}>保存终稿</button>
          <button disabled={busy} onClick={() => setFinalDraft(null)}>{finalConflict ? '放弃本窗口编辑' : '取消编辑'}</button>
        </section>}
      </section>}
      {chapter && selected && <section aria-label="当前章节" tabIndex={-1} ref={currentSection}><h4>{selected.title}</h4>
        <p>章节修订 {chapter.revision}</p>
        {chapter.unverified_draft && <UnverifiedDraft key={chapter.unverified_draft.task_id} draft={chapter.unverified_draft}>
          <ReviewReferences label="草稿引用" project={project.id} actor={actor} api={api} failed={sourceFailure}
            chapterVersion={chapter.unverified_draft.knowledge_version_id} citationFormat="paper_passage"
            references={chapter.unverified_draft.evidence} markdown={chapter.unverified_draft.markdown}/>
        </UnverifiedDraft>}
        {chapter.content ? <>
          {chapter.trace && <section aria-label="当前修改记录">
            <h5>当前修改记录</h5>
            <dl>
              <dt>内容状态</dt><dd>{chapter.content.content_state === 'manual_edit' ? '人工修改' : chapter.content.content_state === 'manual_confirm' ? '人工确认' : '生成草稿'}</dd>
              <dt>最后修改者</dt><dd>{chapter.trace.actor_id ?? 'Agent'}</dd>
              <dt>修改时间</dt><dd><time dateTime={chapter.trace.at}>{chapter.trace.at}</time></dd>
              <dt>来源动作</dt><dd>{chapter.trace.source_action}</dd>
            </dl>
          </section>}
          {chapter.confirmed_revision === chapter.revision
            ? <p>已确认修订 {chapter.confirmed_revision}</p>
            : <button disabled={locked || chapterBusy || !canWrite || dirty || !!conflict || !outline?.confirmed_revision} onClick={() => openPreview('confirmChapter')}>{chapter.brief_reconfirmation_required || chapter.outline_reconfirmation_required ? '重新确认章节' : '确认章节'}</button>}
          {selfReviewIncomplete(chapter.review_history, chapter.revision) &&
            <p role="status">章节草稿已保存，自审未完成。请核对正文和引用。{canWrite && '可点击“重审当前章节”，无需重新生成。'}</p>}
          <ChapterFragmentNotice markdown={canWrite ? draft : chapter.content.content}/>
          <label>章节正文<textarea rows={12} value={canWrite ? draft : chapter.content.content} disabled={locked || chapterBusy || !canWrite} onChange={event => updateDraft(event.target.value)}/></label>
          <button disabled={locked || chapterBusy || !canWrite || !!conflict || !dirty || !draft.trim()} onClick={() => save()}>保存人工修改</button>
          {chapter.review_source_id && <ResearchInputClassification key={chapter.review_source_id}
            subject="chapter" source={chapter.review_source_id} project={project.id} actor={actor}
            disabled={locked || chapterBusy || !canWrite || dirty || !!conflict} api={api} write={write} failed={sourceFailure}/>}
          {canWrite && chapter.content.content_state === 'manual_edit' && !chapter.review_source_id &&
            <button disabled={locked || chapterBusy || dirty || !!conflict} onClick={registerChapterSource}>为当前章节稿登记资料来源</button>}
          {canWrite && <button disabled={locked || chapterBusy || !model || dirty || !!conflict ||
            (chapter.content.content_state === 'manual_edit' && !chapter.review_source_id)} onClick={reviewChapter}>重审当前章节</button>}
          {canWrite && conflict === 'reload' && <button disabled={locked} onClick={readConflict}>读取最新保存稿</button>}
          {canWrite && conflict === 'compare' && <section aria-label="核对章节修订">
            <h5>服务端已保存稿</h5><p>修订 {chapter.revision}</p><pre style={{whiteSpace:'pre-wrap'}}>{chapter.content.content}</pre>
            <button disabled={locked} onClick={keepDraft}>保留本窗口草稿并继续编辑</button>
            <button disabled={locked} onClick={adoptServer}>采用服务端稿并放弃本窗口草稿</button>
          </section>}
          {canWrite && dirty && !conflict && <button disabled={locked} onClick={adoptServer}>放弃未提交草稿</button>}
          {canWrite && !dirty && alternatives.map(item => <button key={item.id} disabled={locked} onClick={() => {
            localDraft.current = item; editorId.current = ''; copiedFromOtherWindow.current = true; sessionStorage.setItem(draftKey, JSON.stringify(item));
            setDraft(item.markdown); setConflict(item.base === chapter.revision ? null : 'compare');
            setAlternatives(remaining => remaining.filter(other => other.id !== item.id));
          }}>恢复草稿（{new Date(item.at).toLocaleString()}）</button>)}
          {!!chapter.citation_issues?.length && <section aria-label="已保存正文的引用问题"><h5>引用问题</h5>{chapter.citation_issues.map(issue => <p key={issue.id}>{issue.description} {issue.suggestion}</p>)}</section>}
          {<ChapterReviewPages key={chapterPath+chapter.revision+":"+(chapter.review_count ?? 0)} chapter={chapter} path={chapterPath} actor={actor} load={historyPage} failed={sourceFailure}>{records=>records.map(entry => <section key={entry.id}>
            <h6>{entry.content_revision === chapter.revision ? '当前修订审查' : '对应旧稿'} · {entry.content_revision}</h6>
            {entry.knowledge_version_id && <p>审查使用知识版本 {entry.knowledge_version_id}</p>}
            {entry.content_revision !== chapter.revision && <HistoricalChapterSidebar key={chapter.id + entry.content_revision}
                chapter={chapter.id} revision={entry.content_revision} path={chapterPath}
                project={project.id} actor={actor} api={api} failed={sourceFailure}/>}
              {entry.incomplete ? <p>该次自审未完成。</p> : entry.issues.length ? entry.issues.map(issue => <div key={issue.id}>
              <p>{issue.description} {issue.suggestion}</p>
              {issue.resolution === 'applied' && <p>已应用</p>}
              {issue.resolution === 'ignored' && <p>已忽略</p>}
              {canWrite && issue.resolution === 'open' && issue.source_revision === chapter.revision && <>
                <button disabled={locked || chapterBusy || !!conflict || !dirty || !draft.trim()} onClick={() => save(issue)}>应用建议并保存编辑框正文</button>
                <button disabled={locked || chapterBusy || !!conflict || dirty} onClick={() => ignore(issue)}>忽略建议</button>
              </>}
            </div>) : <p>该次审查未提出修改建议。</p>}
          </section>)}</ChapterReviewPages>}
          <ReviewReferences key={chapter.id + chapter.revision} project={project.id} actor={actor} api={api} failed={sourceFailure} chapterVersion={chapter.knowledge_version_id} chapterRevision={chapter.revision} reviews={chapter.review_history} markdown={draft} citationFormat={chapter.citation_format} references={chapter.evidence}/>
        </> : <p>待写章节</p>}
        <button disabled={locked || chapterBusy || !model || !canWrite || dirty} onClick={generate}>{chapter.content ? '重新生成章节' : '生成章节草稿'}</button>
      </section>}
      {preview && <section role="dialog" aria-label={previewLabels[preview.kind].dialog}>
        <h4>{previewLabels[preview.kind].title}</h4>
        {preview.kind === 'confirmChapter' && <p>{selected?.title} · 章节修订 {preview.revision}</p>}
        {preview.data.affected_items.map((item, i) => <p key={i}>{item.reason}</p>)}
        {preview.data.blocked_reasons.map(reason => <p key={reason}>{reason}</p>)}
        {preview.data.risks.map(risk => <label key={risk.id}><input type="checkbox" checked={acknowledged.includes(risk.id)} disabled={busy} onChange={event => setAcknowledged(ids => event.target.checked ? [...ids, risk.id] : ids.filter(id => id !== risk.id))}/>{risk.message}</label>)}
        <button disabled={busy} onClick={() => setPreview(null)}>{previewLabels[preview.kind].cancel}</button>
        <button disabled={busy || !!preview.data.blocked_reasons.length || preview.data.risks.some(risk => !acknowledged.includes(risk.id))} onClick={confirm}>{previewLabels[preview.kind].submit}</button>
      </section>}
    </article>}
  </section>;
}
