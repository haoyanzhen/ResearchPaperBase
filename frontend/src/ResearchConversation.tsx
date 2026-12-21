import {AgentConstraint, constraintNames, type Constraint, type RecordedConstraint} from './AgentConstraint';
import { useCallback, useEffect, useRef, useState } from 'react';
import { PublishedGraph } from './PublishedGraph';
import { ResearchInputClassification } from './ResearchInputClassification';
import { followResearch, terminal, type Buffer, type Evidence, type Output, type ResearchTask } from './researchStream';

type PublishedSource = {
  id: string; project_id: string; knowledge_version_id: string; title: string;
  metadata?: {authors: string[]; abstract: string | null};
  analysis?: {one_sentence_summary?: string; methods?: string; highlights?: string[]; relevance_points?: string[]; innovations?: string[]} | null;
  document_refs: string[]; graph_refs: string[];
};
type Preview = { confirmation_token: string; risks: {id: string; message: string}[]; blocked_reasons: string[] };
type Report = { searches: number; questions: number; unresolved: number; stop: 'stop' | 'duplicate' | 'limit' };
type Attempt = { retrieval_sources?: (keyof typeof sourceNames)[]; agent_constraint?: RecordedConstraint; research_report?: Report; id: string; revision: string; status: string; accepted_text: string | null; partial_result_ref: string | null; retrieval_status: string; no_evidence: boolean; evidence: Evidence[]; error: {code?: string; message: string} | null; task: ResearchTask; confirmations: Preview[] };
type Turn = { id: string; knowledge_version_id: string; user_message: {id: string; text: string}; attempts: Attempt[] };
type Model = {source: string; config_id: string; model_id: string; label?: string; available?: boolean};
type Props = {
  project: {id: string; status: string}; session: {latest_knowledge_version_id?: string; id: string; revision: string}; actor: string;
  api: <T>(url: string, init?: RequestInit) => Promise<T>;
  envelope: <T>(url: string, init?: RequestInit) => Promise<{data: T; meta: {next_cursor: string | null; has_more: boolean}}>;
  write: <T>(url: string, body: unknown, key?: string, actor?: string) => Promise<T>;
  failed: (error: unknown) => void;
};

const stages = new Map([
  ['retrieval', '检索本轮知识版本'], ['packing', '整理原文证据'], ['planning', '分析问题与证据缺口'],
  ['followup', '在同一版本内补查'], ['synthesis', '综合证据'], ['reviewing', '核验主张与引用'],
  ['revising', '根据审读意见修订'], ['generation', '生成回答'],
]);

function ResearchReport({report}: {report: Report}) {
  const reasons = {stop: '已结束补查决策', duplicate: '查询重复，停止补查', limit: '已达到本档补查上限'};
  return <div className="research-report">
    <strong>深度研究</strong>
    <span>{report.questions} 个子问题 · {report.unresolved} 项证据不足</span>
    <span>同版补查 {report.searches} 次 · {reasons[report.stop]}</span>
  </div>;
}

const sourceNames = {vector: '向量检索', lexical: '词项匹配', graph: '关联图谱路径'};

function ResearchSources({turns, latest, open, selected, select}: {
  selected: string; select: (id: string) => void;
  turns: Turn[]; latest?: string; open: (ref: Evidence) => void;
}) {
  const turn = turns.find(t => t.id === selected) ?? turns[turns.length - 1];
  const attempt = turn.attempts[turn.attempts.length - 1];
  const refs = attempt?.status === 'succeeded' && !attempt.no_evidence ? attempt.evidence : [];
  return <aside aria-label="本轮依据" className="research-sources">
    <strong>本轮依据</strong>
    <label>查看轮次<select value={selected} onChange={e => select(e.target.value)}>
      <option value="">跟随最新轮次</option>
      {turns.map((item, i) => <option key={item.id} value={item.id}>第 {i + 1} 轮 · {item.user_message.text.slice(0, 28)}</option>)}
    </select></label>
    <p>第 {turns.indexOf(turn) + 1} 轮 · {latest && latest !== turn.knowledge_version_id ? '历史版本' : '受理版本'}<br/>
      <small>{turn.knowledge_version_id}</small></p>
    {attempt?.status === 'succeeded' ? attempt.no_evidence ? <p>无引用上下文</p> : <>
      {attempt.retrieval_sources?.length && <p>本轮检索上下文<br/>
        <strong>{attempt.retrieval_sources.map(key => sourceNames[key]).join(' · ')}</strong></p>}
      {refs.length ? <ol>{refs.map((ref, i) => <li key={ref.id}>
        <button aria-label={`打开第 ${i+1} 条来源`} onClick={() => open(ref)}>
          {ref.asset_kind === 'material' ? '项目资料' : '论文'} · {ref.text_source_kind === 'abstract_fallback' ? '摘要' : '正文'}
          {ref.locator?.start_offset != null && ref.locator.end_offset != null &&
            <span>查看原文 · {ref.locator.start_offset}–{ref.locator.end_offset}</span>}
        </button>
      </li>)}</ol> : <p>本轮没有可定位的引用。</p>}
    </> : <p>{attempt?.status === 'waiting_user' ? '没有检索结果，请选择是否继续。' :
      attempt && terminal(attempt.status) ? '本轮没有已采纳的回答。' : '回答完成后可查看来源。'}</p>}
  </aside>;
}

export function ResearchConversation({project, session, actor, api, envelope, write, failed}: Props) {
  const root = `/api/v1/projects/${project.id}/research-sessions/${session.id}`;
  const draftKey = `rpb-research-draft:${actor}:${project.id}:${session.id}`;
  const [selected, select] = useState('');
  const [turns, setTurns] = useState<Turn[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [classifications, setClassifications] = useState<Record<string, string>>({});
  const onConfirmation = useCallback((id: string, kind: string) => {
    setClassifications(old => old[id] === kind ? old : {...old, [id]: kind});
  }, []);
  const history = turns.map(t => classifications[t.user_message.id]);
  const needsConfirmation = history.indexOf('unconfirmed');
  const readingHistory = !loaded || history.some(kind => !kind);
  const firstPending = useRef<HTMLDivElement>(null);
  function showClassification() {
    const details = firstPending.current?.querySelector('details');
    if (!details) return;
    details.open = true;
    details.querySelector('select')?.focus();
    details.scrollIntoView?.({block: 'center'});
  }
  const [draft, setDraft] = useState(() => localStorage.getItem(draftKey) ?? '');
  const [models, setModels] = useState<Model[]>([]);
  const [model, setModel] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [buffers, setBuffers] = useState<Record<string, Buffer>>({});
  const [streamEpoch, setStreamEpoch] = useState(0);
  const [preview, setPreview] = useState<{attempt: Attempt; value: Preview} | null>(null);
  const [consent, setConsent] = useState(false);
  const [evidence, setEvidence] = useState<(Evidence & {resolution: {integrity: string}}) | null>(null);
  const [graph, setGraph] = useState(false);
  const [file, setFile] = useState<{download_url:string;filename:string}|null>(null);
  const [source, setSource] = useState<PublishedSource | null>(null);
  const evidenceGeneration = useRef(0);
  const mounted = useRef(true), loading = useRef(0);
  const pendingKey = draftKey + ":pending";
  const pending = useRef<{key: string; body: {agent_constraint?: RecordedConstraint; expected_revision: string; text: string; model_selection: Model}} | null>(JSON.parse(sessionStorage.getItem(pendingKey) ?? "null"));
  function savePending(value: typeof pending.current) { pending.current = value; if (value) sessionStorage.setItem(pendingKey, JSON.stringify(value)); else sessionStorage.removeItem(pendingKey); }
  const [available, setAvailable] = useState(false);
  const [level, setLevel] = useState<Constraint>(() =>
    pending.current?.body?.agent_constraint === 'strict' ? 'strict' : 'free');
  const headers = {'X-Expected-Actor': actor};
  const active = turns.flatMap(t => t.attempts).find(a => ['queued', 'running', 'waiting_user'].includes(a.status));

  function failure(error: unknown) {
    const code = (error as {code?: string}).code;
    if (code?.startsWith('AUTH_') || code === 'PERMISSION_RESOURCE_UNAVAILABLE') { evidenceGeneration.current++; loading.current++; setTurns([]); setBuffers({}); setEvidence(null); setSource(null); setFile(null); setGraph(false); setPreview(null); failed(error); }
    setMessage((error as {message?: string}).message ?? '操作未完成，草稿已保留。');
  }
  async function resourceFailure(error: unknown) {
    const generation = evidenceGeneration.current;
    const code = (error as {code?: string}).code;
    if (code?.startsWith('AUTH_')) { failure(error); return; }
    if (code === 'PERMISSION_RESOURCE_UNAVAILABLE') {
      // A missing child citation and a revoked session share a public 404.
      // Check the parent before deciding whether retained history must clear.
      try { await api(root, {headers}); }
      catch (parentError) {
        if (!mounted.current || generation !== evidenceGeneration.current) return;
        const parentCode = (parentError as {code?: string}).code;
        if (parentCode?.startsWith('AUTH_') || parentCode === 'PERMISSION_RESOURCE_UNAVAILABLE') {
          failure(parentError); return;
        }
      }
    }
    if (mounted.current && generation === evidenceGeneration.current)
      setMessage((error as {message?:string}).message ?? '原版本引用当前不可用；会话历史已保留。');
  }
  async function refresh() {
    const generation = ++loading.current;
    try {
      let cursor: string | null = null;
      const all: Turn[] = [];
      do {
        const page: {data: {items: Turn[]; agent_constraint_available?: boolean}; meta: {next_cursor: string | null}} = await envelope<{items: Turn[]; agent_constraint_available?: boolean}>(root + '/turns?page_size=100' + (cursor ? '&cursor=' + encodeURIComponent(cursor) : ''), {headers});
        if (!mounted.current || generation !== loading.current) return;
        if (!cursor) setAvailable(page.data.agent_constraint_available === true);
        all.push(...page.data.items); cursor = page.meta.next_cursor;
      } while (cursor);
      setTurns(all); setLoaded(true);
      for (const attempt of all.flatMap(t => t.attempts).filter(a => a.partial_result_ref && terminal(a.status) && !a.accepted_text)) {
        const output = await api<Output>(attempt.partial_result_ref!, {headers});
        if (!mounted.current || generation !== loading.current) return;
        if (output.attempt_id !== attempt.task.attempt_id || output.task_id !== attempt.task.task_id) throw new Error('研究快照不一致');
        setBuffers(old => ({...old, [attempt.id]: {text: output.text, status: output.execution_status, citations: output.citations, warnings: output.warnings, notices: output.material_use_notices}}));
      }
    } catch (error) { if (mounted.current && generation === loading.current) failure(error); }
  }
  useEffect(() => {
    mounted.current = true; void refresh();
    void Promise.all([api<{items: Model[]}>('/api/v1/me/model-options', {headers}), api<{selection: Model | null; valid: boolean}>('/api/v1/me/model-selection', {headers})]).then(([options, selected]) => {
      if (!mounted.current) return;
      setModels(options.items.filter(m => m.available));
      if (selected.valid && selected.selection) setModel(JSON.stringify({source: selected.selection.source, config_id: selected.selection.config_id, model_id: selected.selection.model_id}));
    }).catch(error => { if (mounted.current) failure(error); });
    return () => { mounted.current = false; loading.current++; };
  }, []);
  useEffect(() => { localStorage.setItem(draftKey, draft); }, [draft]);
  useEffect(() => {
    if (!active || active.status === 'waiting_user') return;
    const controller = new AbortController(), id = active.id;
    void followResearch(active.task, actor, api, controller.signal, value => {
      if (!controller.signal.aborted) setBuffers(old => ({...old, [id]: value}));
    }, () => { if (!controller.signal.aborted) void refresh(); }).catch(error => {
      if (!controller.signal.aborted) { setMessage('连接恢复失败，可重新读取已保存输出。'); failure(error); }
    });
    return () => controller.abort();
  }, [active?.id, active?.status === 'waiting_user', streamEpoch]);

  async function send() {
    if (busy || active || (!pending.current && (readingHistory || !draft.trim() || !model))) return;
    if (!pending.current && needsConfirmation >= 0) { showClassification(); return; }
    setBusy(true); setMessage('');
    try {
      if (!pending.current) {
        if (history.includes('private')) {
          const policy = await api<{mode: string}>(`/api/v1/projects/${project.id}/material-policy`, {headers});
          if (!mounted.current) return;
          if (policy.mode !== 'allow_private') {
            setMessage(`第 ${history.indexOf('private') + 1} 轮是私人问题。当前项目不允许 Agent 读取私人资料，请检查项目设置，或另建会话。草稿已保留。`);
            return;
          }
        }
        const current = await api<{revision: string}>(root, {headers});
        if (!mounted.current) return;
        savePending({
          key: crypto.randomUUID(),
          body: {
            expected_revision: current.revision, text: draft, model_selection: JSON.parse(model),
            ...(available ? {agent_constraint: level} : {}),
          },
        });
      }
      const command = pending.current;
      if (!command) throw new Error('发送命令未准备完成');
      await write(root + '/messages', command.body, command.key, actor);
      if (!mounted.current) return;
      savePending(null); setLoaded(false); select(''); setDraft(''); await refresh();
    } catch (error) {
      if (mounted.current) {
        const status = (error as {status?: number}).status;
        if (status && status < 500) savePending(null);
        failure(error);
      }
    } finally { if (mounted.current) setBusy(false); }
  }
  async function cancel(attempt: Attempt) {
    setBusy(true);
    try {
      const current = await api<Attempt>(root + '/attempts/' + attempt.id, {headers});
      if (!mounted.current) return;
      await write(root + '/attempts/' + attempt.id + '/cancel', {expected_revision: current.revision}, crypto.randomUUID(), actor);
      if (mounted.current) { setPreview(null); await refresh(); }
    } catch (error) { if (mounted.current) failure(error); }
    finally { if (mounted.current) setBusy(false); }
  }
  async function inspectEmpty(attempt: Attempt) {
    try {
      const current = await api<Attempt>(root + '/attempts/' + attempt.id, {headers});
      if (!mounted.current) return;
      const value = current.confirmations.find(() => true);
      if (!value) { await refresh(); return; }
      setConsent(false); setPreview({attempt: current, value});
    } catch (error) { if (mounted.current) failure(error); }
  }
  async function continueEmpty() {
    if (!preview || !consent || busy) return;
    setBusy(true);
    try {
      await write(root + '/attempts/' + preview.attempt.id + '/continue-without-evidence', {expected_revision: preview.attempt.revision, confirmation_token: preview.value.confirmation_token, acknowledged_risk_ids: preview.value.risks.map(r => r.id)}, crypto.randomUUID(), actor);
      if (mounted.current) { setPreview(null); await refresh(); }
    } catch (error) { if (mounted.current) { setPreview(null); failure(error); } }
    finally { if (mounted.current) setBusy(false); }
  }
  async function openEvidence(ref: Pick<Evidence, "id" | "knowledge_version_id">, fromGraph = false) {
    const generation = ++evidenceGeneration.current;
    if (!fromGraph) { setEvidence(null); setSource(null); setGraph(false); }
    setFile(null);
    try {
      const result = await api<Evidence & {resolution: {integrity: string}}>(`/api/v1/projects/${project.id}/evidence/${ref.id}?knowledge_version_id=${ref.knowledge_version_id}`, {headers});
      if (!mounted.current || generation !== evidenceGeneration.current) return;
      if (result.id !== ref.id || result.knowledge_version_id !== ref.knowledge_version_id ||
          (result.project_id && result.project_id !== project.id)) throw new Error('证据版本或归属不匹配');
      const collection = result.asset_kind === 'material' ? 'materials' : 'papers';
      const asset = await api<PublishedSource>(`/api/v1/projects/${project.id}/${collection}/${result.asset_id}?knowledge_version_id=${result.knowledge_version_id}`, {headers});
      if (!mounted.current || generation !== evidenceGeneration.current) return;
      if (asset.knowledge_version_id !== ref.knowledge_version_id || asset.project_id !== project.id ||
          asset.id !== result.asset_id) throw new Error('来源版本或归属不匹配');
      setEvidence(result);
      setSource(asset);
    } catch (error) { if (mounted.current && generation === evidenceGeneration.current) resourceFailure(error); }
  }

  async function openFile(document: string) {
    if (!evidence) return;
    const generation = evidenceGeneration.current;
    const collection = evidence.asset_kind === 'material' ? 'materials' : 'papers';
    const path = `/api/v1/projects/${project.id}/${collection}/${evidence.asset_id}/file-access`;
    const query = new URLSearchParams({knowledge_version_id: evidence.knowledge_version_id, document_asset_id: document});
    try {
      const result = await api<{download_url:string;filename:string}>(path + '?' + query, {headers});
      if (mounted.current && generation === evidenceGeneration.current) setFile(result);
    } catch (error) { if (mounted.current && generation === evidenceGeneration.current) resourceFailure(error); }
  }
  function graphEvidence(id: string) {
    if (evidence) void openEvidence({id, knowledge_version_id: evidence.knowledge_version_id}, true);
  }
  return <section aria-label="研究对话"><div className={turns.length ? "research-workbench has-evidence" : "research-workbench"}><div>
    {!turns.length && <p>输入研究问题，开始新的轮次。</p>}
    {turns.map((turn, index) => <article key={turn.id} aria-label="研究轮次">
      <p><small>本轮证据版本：{turn.knowledge_version_id}</small></p>
      <h5>你</h5><p style={{whiteSpace: 'pre-wrap'}}>{turn.user_message.text}</p>
      <div ref={index === needsConfirmation ? firstPending : null}>
      <ResearchInputClassification onConfirmation={onConfirmation} project={project.id} source={turn.user_message.id} actor={actor} disabled={busy || project.status !== "active"} api={api} write={write} failed={failure} />
      </div>
      {turn.attempts.map(attempt => {
        const buffer = buffers[attempt.id];
        const status = buffer && !terminal(attempt.status) ? buffer.status : attempt.status;
        const stage = stages.get(buffer?.stage ?? attempt.task.stage ?? '');
        const refs = attempt.accepted_text || !buffer ? attempt.evidence : buffer.citations;
        const inline = refs.filter(ref => ref.origin_evidence_id);
        const answer = attempt.accepted_text ?? buffer?.text ?? '';
        return <section key={attempt.id} aria-label="研究回复">
          <h5>研究助手</h5>
          {attempt.agent_constraint && !attempt.no_evidence && <small>Agent 约束 · {attempt.agent_constraint === 'guided' ? '约束（旧版）' : constraintNames[attempt.agent_constraint]}</small>}
          {attempt.status === 'succeeded' && attempt.research_report && <ResearchReport report={attempt.research_report} />}
          <p style={{whiteSpace: 'pre-wrap'}}>{inline.length ? answer.split(answer.startsWith('回答未通过科学关系核验。与本题直接相关的原文：') ? /(\[1\])$/ : /(\[[1-9]\d*\])/g).map((part, i) => {
            const ref = i % 2 ? inline[Number(part.slice(1, -1)) - 1] : undefined;
            return ref ? <button key={i} aria-label={`查看引用 ${part}`} onClick={() => void openEvidence(ref)}>{part}</button> : part;
          }) : answer}</p>
          {['failed', 'cancelled'].includes(attempt.status) && <p role="status">{attempt.status === 'cancelled' ? '已取消' : '生成失败'}；部分输出未被采纳。{attempt.error?.message}</p>}
          {attempt.status === 'failed' && <p>{attempt.error?.code === 'STATE_OPERATION_NOT_ALLOWED'
            ? '请核对历史问题的资料分类、项目读取权限和会话状态。'
            : attempt.error?.code?.startsWith('CONFIG_')
              ? '请检查所选模型的连接、凭据与上下文计数支持。'
              : '可恢复已保存状态查看记录，或调整问题后发起新一轮。'}</p>}
          {attempt.status === 'succeeded' && attempt.no_evidence && <p>无项目证据的普通回复</p>}
          {(buffer?.notices ?? attempt.task.material_use_notices).map((notice, i) => <p key={i}>{notice.message}</p>)}
          {status === 'queued' && <p role="status">等待执行…</p>}
          {status === 'running' && <div role="status" className="research-report">
            <strong>正在研究…</strong>{stage && <span>{stage}</span>}
          </div>}
          {(buffer?.warnings ?? attempt.task.warnings ?? []).map((warning, i) => <p key={i}>{warning.message}</p>)}
          {attempt.status === 'waiting_user' && attempt.retrieval_status === 'empty' && <button disabled={busy || project.status !== 'active'} onClick={() => void inspectEmpty(attempt)}>查看无证据继续说明</button>}
          {!terminal(attempt.status) && <button disabled={busy || project.status !== 'active'} onClick={() => void cancel(attempt)}>取消本次回复</button>}
          {(!inline.length ? refs : []).map((ref, index) => <button key={ref.id} onClick={() => void openEvidence(ref)}>证据 {index + 1}{ref.text_source_kind === 'abstract_fallback' ? '（摘要）' : ''}</button>)}
        </section>;
      })}
    </article>)}
    {preview && <aside aria-label="无证据继续确认">
      {preview.value.risks.map(risk => <p key={risk.id}>{risk.message}</p>)}
      <label><input type="checkbox" checked={consent} onChange={e => setConsent(e.target.checked)} />我已了解，本次按无证据普通回复继续</label>
      <button disabled={!consent || busy || !!preview.value.blocked_reasons.length} onClick={() => void continueEmpty()}>确认无证据继续</button>
      <button onClick={() => setPreview(null)}>返回</button>
    </aside>}
    <form onSubmit={event => {event.preventDefault(); void send();}}>
      <label>本轮模型<select aria-label="本轮模型" value={model} disabled={busy || !!pending.current || !!active} onChange={e => setModel(e.target.value)}><option value="">选择已测试模型</option>{models.map(m => { const value = JSON.stringify({source: m.source, config_id: m.config_id, model_id: m.model_id}); return <option key={value} value={value}>{m.label ?? m.model_id}</option>; })}</select></label>
      {pending.current?.body.agent_constraint === 'guided'
        ? <small>旧版约束档已停用。重试仅查询原请求是否已受理，不会按新档位重新发送。</small>
        : available && <AgentConstraint value={level} change={setLevel} disabled={busy || !!pending.current || !!active} />}
      {!pending.current && !active && readingHistory && <p role="status">正在核对历史问题。读取失败时，请重试相应的资料分类或恢复已保存状态。</p>}
      {!pending.current && !active && needsConfirmation >= 0 && <div className="research-reminder">
        追问会使用历史问题。请先按实际内容确认分类，私人问题还需允许 Agent 读取。
        <button type="button" onClick={showClassification}>去确认第 {needsConfirmation + 1} 轮</button>
      </div>}
      <label>研究问题<textarea aria-label="研究问题" value={draft} maxLength={200000} rows={4} disabled={busy || !!pending.current} onChange={e => setDraft(e.target.value)} /></label>
      <button disabled={busy || !!active || project.status !== 'active' || (!pending.current && (readingHistory || !draft.trim() || !model))}>{pending.current ? '重试发送同一问题' : '发送问题'}</button>
    </form>
    <button onClick={() => {void refresh(); setStreamEpoch(v => v + 1);}}>恢复已保存状态</button>
    {message && <p role="alert">{message}</p>}
    </div>{evidence === null && turns.length > 0 && <ResearchSources
      turns={turns} selected={selected} select={select} latest={session.latest_knowledge_version_id} open={ref => void openEvidence(ref)} />}
    {evidence !== null && <aside aria-label="引用定位"><h5>引用定位</h5><p>证据版本：{evidence.knowledge_version_id}</p><p>{evidence.text_source_kind === 'abstract_fallback' ? '摘要证据' : '正文证据'} · {evidence.resolution.integrity === 'verified' ? '定位已核验' : '尚未核验定位'}</p>{evidence.locator ? <p>文本范围：{evidence.locator.start_offset}–{evidence.locator.end_offset}</p> : <p>资产级依据，不表示精确文段支持。</p>}{evidence.target?.fragment_id && <p>来源片段：{evidence.target.fragment_id}</p>}{evidence.excerpt && <blockquote style={{whiteSpace:"pre-wrap"}}>{evidence.excerpt}</blockquote>}{evidence.endpoint_mentions?.map(m=><p key={m.endpoint+":"+m.mention_id}>{evidence.direction === "directed" ? (m.endpoint === "source" ? "关系起点" : "关系终点") : "关联实体"}：{m.quote}；原文位置 {m.start_offset}–{m.end_offset}。身份关联由模型提出。</p>)}<p>原版本{evidence.asset_kind === 'material' ? '资料' : '论文'}：{source?.title ?? '正在读取…'}</p>
      {source && <>
        {source.metadata && <>
          <p>{source.metadata.authors.join('、')}</p>
          <p style={{whiteSpace:'pre-wrap'}}>{source.metadata.abstract}</p>
        </>}
        {evidence.asset_kind !== 'material' && source.analysis && <section aria-label="原版本论文分析">
          <h5>原版本论文分析</h5><p>{source.analysis.one_sentence_summary}</p><p>{source.analysis.methods}</p>
          {(['highlights','relevance_points','innovations'] as const).map(key=><div key={key}>
            <h6>{{highlights:'亮点',relevance_points:'相关性',innovations:'创新点'}[key]}</h6>
            <ul>{source.analysis?.[key]?.map((text,i)=><li key={i}>{text}</li>)}</ul>
          </div>)}
        </section>}
        {source.document_refs.map(id=><button key={id} onClick={()=>void openFile(id)}>读取原版文件</button>)}
        {!source.document_refs.length && <p>该版本没有可下载的全文文件。</p>}
        {file && <a href={file.download_url} download={file.filename}>下载已授权原版文件</a>}
        {source.graph_refs.length > 0 && <button onClick={()=>setGraph(true)}>查看原版图谱</button>}
        {graph && source.graph_refs[0] && <PublishedGraph key={evidence.knowledge_version_id + ':' + evidence.asset_id}
          project={project.id} version={evidence.knowledge_version_id} focus={source.graph_refs[0]}
          focusKind={evidence.asset_kind === 'material' ? 'material' : 'paper'}
          actor={actor} envelope={envelope} evidence={id=>void graphEvidence(id)} failed={resourceFailure}/>}
      </>}<button onClick={() => {evidenceGeneration.current++; setEvidence(null); setSource(null);}}>关闭引用</button></aside>}
  </div></section>;
}
