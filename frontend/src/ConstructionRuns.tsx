import { useEffect, useRef, useState } from 'react';
import { AssociationRemoval } from './AssociationRemoval';
import { TableReviewNotice, type TableReview } from './TableReviewNotice';
import type { PaperSupplement } from './PaperSupplements';
import { PaperProcessingRecovery } from './PaperProcessingRecovery';
import { PaperAnalysis, type Analysis } from './PaperAnalysis';
import { candidateBasis, RetrievalResultsSidebar, RetrievedMaterials, type RetrievalSummary, type RetrievedMaterial } from './RetrievalResults';

type Term = { id: string; revision: string; confirmed_revision: string | null; query: string };
type Model = { source: string; config_id: string; model_id: string };
type Processing = { cleanup?: { output_tokens: number; output_defaulted: boolean; raw_text_preview: string }; source_attempts: { source_id: string; state: string }[]; status: string; text_source_kind: string | null; failure_reason: string | null; selected_source_id: string | null; source_ids: string[]; text_preview: string | null; text_length_chars?: number; diagnostics: { source_id: string | null; reason: string }[]; basis: { confirmed_revision: string | null; document_asset_id: string | null }; material_classification?: Classification; replacement_classification?: Classification };
type MaterialAnalysis = {important_summary:string; relevance_points:string[]; tags?:string[]};
type MaterialCandidate = {id:string; revision:string; title:string; state:string; supplement_ids:string[]; source_supplement_id:string|null; analysis:MaterialAnalysis | null; analysis_confirmed_revision:string|null; analysis_state?:string; analysis_error?:string|null};
type MaterialInput = { processing_basis:{document_asset_id:string}; supplement_id: string; title: string; processing: { status: string; failure_reason: string | null } };
type MaterialOption = {processing: {status: string}; id: string; title: string; confirmation_status: string; inclusion_status: string};
type Run = { effective_selected_terms?: { term_id: string; content: { query: string } }[]; available_actions?: { action: string; enabled: boolean }[]; material_candidates?:MaterialCandidate[]; material_inputs?: MaterialInput[]; temporary_cleanup?: { state: 'queued' | 'failed' | 'completed'; attempts: number; reclaimed_objects: number; retained_objects: number; error: string | null }; completion?: {outcome: "published" | "no_change"; verified_knowledge_version_id: string | null; checked_at: string; checked_scope: {selected_terms:{content:{query:string}}[];retrieval_range:{published_from:string|null;published_until:string|null};result_limit_per_source:number}} | null; baseline_match_preview?: {base_knowledge_version_id: string; candidate_count: number; matched_paper_count: number; excluded_paper_count?: number}; published_knowledge_version_id?: string; rerun_of?: string; base_knowledge_version_id?: string | null; analysis_tasks?: { task_id: string; execution_status: string; error: { code: string } | null }[]; candidate_revision: string; scoring_tasks: { task_id: string; execution_status: string; error: { code: string } | null }[]; phase: string; waiting_items: { allowed_actions?: string[]; id: string; revision: string; confirmation: { blocked_reasons?:string[]; subject_revision: string; candidate_revision: string; confirmation_token: string } | null }[]; id: string; revision: string; status: string; created_at: string; input_snapshot: { graph_mode?: string; selected_terms: { term_id: string; content: { query: string } }[]; retrieval_range: { published_from: string | null; published_until: string | null }; result_limit_per_source: number; frozen_at: string } | null; config_snapshot: { pdf_cleanup?: { context_window_tokens: number; output_tokens: number; output_defaulted: boolean }; model_selection: Model; parameters: Record<string, unknown> } | null; task: { attempt_id: string }; steps: { kind?: string; result_summary: RetrievalSummary & { table_structure_review?: TableReview; analysis?: { completed: number; failed: number; pending: number; manual: number; confirmed: boolean; busy: boolean }; processing?: { available: number; degraded: number; failed: number; pending: number; excluded: number; confirmed: boolean } | null; screening: { valid_count: number; invalid_count: number; pending_count: number; failed_count: number } | null; deduplication: { unique_count: number; duplicate_count: number; unresolved_count: number } | null }; error: { code: string } | null }[] };
type Classification = { revision: string; source: { source_id: string; content_revision: string }; confirmation_status: string; classification: string };
type ScorePreview = { confirmation_token: string; risks: { id: string; message: string }[]; affected_items: { object: { id: string }; reason: string }[] };
type IngestionPreview = { base_knowledge_version_id: string | null; valid_papers: string[]; valid_materials: string[]; skipped: { candidate_id?: string; term_id?: string; config_id?: string | null; reason: string }[]; failed: { candidate_id?: string; term_id?: string; config_id?: string | null; reason: string }[]; degraded: { candidate_id?: string; reason: string }[]; risks: { id: string; message: string }[] };
type PaperReimportTarget = { asset_id: string; asset_revision: string; removal_id: string; removed_in_version_id: string; title: string };
type Candidate = { replacement_supplement_id?: string; reimport_targets?: PaperReimportTarget[]; reimport_confirmation?: { target: PaperReimportTarget }; analysis?: Analysis; retained_analysis?: Analysis; analysis_current?: boolean; analysis_state?: string; analysis_error?: string | null; analysis_modified_by?: string; analysis_modified_at?: string; cleanup_pending?: { document_asset_id: string; source_id: string; material_classification: Classification }; processing_stale?: boolean; processing_history?: Processing[]; processing?: Processing; document_refs?: string[]; material_classification?: Classification; screening: { score: number | null; valid: boolean | null; reason: string | null; threshold_source: string | null }; screening_modified_by?: string; screening_modified_at?: string; screening_history?: { screening: { score: number | null; valid: boolean | null; reason: string | null }; state: string; actor_id: string; at: string }[]; screening_state?: string; screening_stale?: boolean; screening_error?: string | null; screening_basis?: { threshold: number; reasons: { theoretical: string; technical: string; relevance: string }; model_selection: Model }; revision: string; deduplication?: { state: string; group_id: string | null; origin: string; matched_candidate_id: string | null; matched_project_asset_id?: string | null; baseline_matches?: { project_paper_id: string; paper_revision_id: string; normalized_title: string }[]; history: { decision: string; reason: string; at: string }[] }; id: string; metadata: { title: string; authors: string[]; year: number | null; abstract: string | null }; source: { search_term_id: string; provider_config_ref: { config_id: string } } | { supplement_id: string; source_kind: string; url?: string | null } };
type Props = {
  project: { id: string; status: string }; actor: string;
  envelope: <T>(path: string, init?: RequestInit) => Promise<{ data: T; meta: { next_cursor: string | null; has_more: boolean } }>;
  api: <T>(path: string, init?: RequestInit) => Promise<T>;
  write: <T>(path: string, body: unknown, key?: string, actor?: string, method?: string) => Promise<T>;
  onAuthFailure: (e: unknown) => void;
};
const labels: Record<string, string> = { queued: '排队中', running: '检索中', waiting_user: '检索结果待确认', failed: '失败', cancelled: '已取消', succeeded: '已发布' };
function runLabel(run: Run) {
  if (run.steps.some(step => step.result_summary.table_structure_review?.status === 'pending')) return '表格结构待核验（未发布）';
  if (run.completion?.outcome === 'no_change') return '检查成功，无知识变化';
  if (run.steps.some(step => step.kind === 'paper_supplement')) {
    if (run.status === 'running') return run.phase === 'processing' ? '论文处理中' : '知识版本构建中';
    if (run.status === 'waiting_user') return ({
      screening: '补充论文待筛选', processing: '处理待确认',
      analysis: '分析待确认', ingestion_preview: '入库待确认',
    } as Record<string, string>)[run.phase] ?? '补充论文待确认';
  }
  return labels[run.status] ?? run.status;
}
export function ConstructionRuns({ project, actor, api, envelope, write, onAuthFailure }: Props) {
  const base = `/api/v1/projects/${project.id}`;
  const [cleanupReview, setCleanupReview] = useState<string | null>(null);
  const [graphMode, setGraphMode] = useState('incremental');
  const [extractionEngine, setExtractionEngine] = useState('pypdf');
  const [comparison, setComparison] = useState<Record<string, { raw_text: string; text: string }>>({});
  const [terms, setTerms] = useState<Term[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
  const [materials, setMaterials] = useState<MaterialOption[]>([]);
  const [rebuildSupplements, setRebuildSupplements] = useState(false);
  const [chosenMaterials, setChosenMaterials] = useState<string[]>([]);
  const [model, setModel] = useState<Model | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [current, setCurrent] = useState<Run | null>(null);
  const [candidatePage, setCandidates] = useState<(Candidate | MaterialCandidate | RetrievedMaterial)[]>([]);
  const candidates = candidatePage.filter((item): item is Candidate => 'metadata' in item);
  const retrieved = candidatePage.filter((item): item is RetrievedMaterial => 'availability' in item);
  const [published, setPublished] = useState<{version: string; papers: {title: string; processing?: {text_source_kind: string}; analysis?: {one_sentence_summary?: string}}[]; materials: {id:string; title:string; analysis:MaterialAnalysis}[]} | null>(null);
  const [ingestionPreview, setIngestionPreview] = useState<IngestionPreview | null>(null);
  const [from, setFrom] = useState(''); const [until, setUntil] = useState(''); const [limit, setLimit] = useState(100);
  const [error, setError] = useState(''); const [busy, setBusy] = useState(false);
  const [paperSupplements, setPaperSupplements] = useState<PaperSupplement[]>([]);
  const [chosenPaper, setChosenPaper] = useState('');
  const [scorePreview, setScorePreview] = useState<{ proof: ScorePreview; path: string; body: Record<string, unknown> } | null>(null);
  const [pending, setPending] = useState<{ path: string; key: string; body: unknown; method?: string } | null>(null);
  const epoch = useRef(0); const mounted = useRef(true);
  const headers = { 'X-Expected-Actor': actor };
  async function all<T>(path: string): Promise<{ items: T[] }> {
    let cursor: string | null = null; const items: T[] = [];
    do {
      const query: string = (path.includes('?') ? '&' : '?') + 'page_size=100' + (cursor ? '&cursor=' + encodeURIComponent(cursor) : '');
      const result: { data: { items: T[] }; meta: { next_cursor: string | null } } = await envelope<{ items: T[] }>(path + query, { headers });
      items.push(...result.data.items); cursor = result.meta.next_cursor;
    } while (cursor && mounted.current);
    return { items };
  }

  async function availablePapers() {
    const list = await all<PaperSupplement>(base + '/construction-workspace/supplements?kind=paper');
    return list.items.filter(item => item.confirmation_status === 'confirmed' && item.inclusion_status === 'pending');
  }

  function failed(e: unknown) {
    const value = e as { status?: number; code?: string; reason?: string };
    if ([401, 403, 404].includes(value.status ?? 0)) { setTerms([]); setRuns([]); setCurrent(null); setCandidates([]); setIngestionPreview(null); setPending(null); onAuthFailure(e); }
    else setError(value.reason === 'replacement_title_mismatch' ? '替换 PDF 的已确认标题与当前论文不一致。请核对论文元数据。' : value.reason === 'replacement_identifier_mismatch' ? '替换 PDF 的标识与当前论文冲突。请核对文件和元数据。' : value.reason === 'material_already_published' ? '当前知识版本已包含这份资料。如需重新导入，请先移除已有资料。' : value.code === 'LOCK_CONSTRUCTION_OCCUPIED' ? '当前构建占用项目，请查看或取消该运行。' : value.status === 412 ? '运行或检索词已变化，请刷新并核对后提交。' : '操作未完成，请检查输入、模型和数据源。若提交结果未知，可用原请求核查重试。');
  }
  async function refresh() {
    const version = ++epoch.current;
    try {
      const [list, ts, choice] = await Promise.all([
        all<Run>(base + '/construction-runs'),
        all<Term>(base + '/construction-workspace/search-terms'),
        api<{ selection: Model | null; valid: boolean }>('/api/v1/me/model-selection', { headers }),
      ]);
      if (!mounted.current || epoch.current !== version) return;
      setRuns(list.items); setCandidates([]); setIngestionPreview(null); setTerms(ts.items); setModel(choice.valid ? choice.selection : null);
      setCurrent(old => list.items.find(r => r.id === old?.id) ?? null);
    } catch (e) { if (mounted.current && epoch.current === version) failed(e); }
  }
  useEffect(() => { mounted.current = true; void refresh(); return () => { mounted.current = false; epoch.current++; }; }, [project.id, actor]); // eslint-disable-line react-hooks/exhaustive-deps
  async function inspect(run: Run) {
    const version = ++epoch.current; setComparison({}); setCleanupReview(null); setError(''); setScorePreview(null); setCandidates([]); setIngestionPreview(null); setCurrent(run);
    try {
      const [detail, list] = await Promise.all([api<Run>(base + '/construction-runs/' + run.id, { headers }), all<Candidate | MaterialCandidate | RetrievedMaterial>(base + '/construction-runs/' + run.id + '/candidates')]);
      const preview = detail.status === 'waiting_user' && detail.phase === 'ingestion_preview' ? await api<IngestionPreview>(base + '/construction-runs/' + run.id + '/ingestion-preview', { headers }) : null;
      if (mounted.current && epoch.current === version) { setCurrent(detail); setCandidates(list.items); setIngestionPreview(preview); }
    } catch (e) { if (mounted.current && epoch.current === version) failed(e); }
  }
  async function submit(command: { path: string; key: string; body: unknown; method?: string }) {
    setBusy(true); setError(''); setPending(command);
    try {
      const result = await write<{ run?: Run }>(command.path, command.body, command.key, actor, command.method);
      if (!mounted.current) return;
      setPending(null); setScorePreview(null); setCandidates([]); await refresh(); if (result.run ?? current) await inspect((result.run ?? current)!);
    } catch (e) {
      if (mounted.current) { const status = (e as { status?: number }).status; if (status && status >= 400 && status < 500 && status !== 408) setPending(null); failed(e); }
    } finally { if (mounted.current) setBusy(false); }
  }
  async function prepareScore(candidate: Candidate) {
    if (!current) return;
    const path = base + '/construction-runs/' + current.id + '/screening';
    const body = { expected_revision: current.candidate_revision, candidate_ids: [candidate.id] };
    setBusy(true); setError('');
    try {
      const proof = await write<ScorePreview>(path + '/action-preview', { ...body, action: 'score' }, crypto.randomUUID(), actor);
      if (mounted.current) setScorePreview({ proof, path: path + '/score', body });
    } catch (e) { if (mounted.current) failed(e); }
    finally { if (mounted.current) setBusy(false); }
  }
  async function prepareAnalysis(candidate: Pick<Candidate, "id" | "revision">) {
    if (!current) return;
    const path = base + '/construction-runs/' + current.id + '/candidates/' + candidate.id + '/analysis';
    const body = { expected_revision: candidate.revision };
    setBusy(true); setError('');
    try { const proof = await write<ScorePreview>(path + '/action-preview', { ...body, action: 'generate' }, crypto.randomUUID(), actor); if (mounted.current) setScorePreview({ proof, path: path + '/generate', body }); }
    catch (e) { if (mounted.current) failed(e); }
    finally { if (mounted.current) setBusy(false); }
  }
  const analyzing = current?.analysis_tasks?.some(t => ['queued', 'running'].includes(t.execution_status)) ?? false;
  const rebuild = current?.input_snapshot?.graph_mode === 'rebuild';
  const materialRun = current?.steps.some(step => step.kind === "material_processing");
  const paperRun = current?.steps.some(step => step.kind === "paper_supplement");
  const removing = current?.phase === 'association_removal';
  const retrievalStep = current?.steps[0];
  const retrievalSummary = retrievalStep?.result_summary;
  const effectiveTerms = current?.effective_selected_terms ?? current?.input_snapshot?.selected_terms;
  const frozenTerms = new Map(effectiveTerms?.map(term => [term.term_id, term.content.query]));
  const appendableTerms = terms.filter(term => term.confirmed_revision === term.revision && !frozenTerms.has(term.id));
  const paperGroup = current && candidates.length ? `retrieval-papers-${current.id}` : undefined;
  const materialGroup = current && retrieved.length ? `retrieval-materials-${current.id}` : undefined;
  const processingStats = retrievalSummary?.processing;
  const analysisStats = current && ['analysis', 'ingestion_preview', 'knowledge_build'].includes(current.phase)
    ? retrievalSummary?.analysis : null;
  const recoverable = candidates.filter(candidate => candidate.deduplication?.state === 'distinct'
    && !candidate.processing_stale && ['failed', 'unsupported', 'degraded'].includes(candidate.processing?.status ?? ''));
  const materialFailures = ingestionPreview?.failed.filter(item =>
    current?.material_candidates?.some(candidate => candidate.id === item.candidate_id)
  ) ?? [];
  const otherIssues = ingestionPreview ? [
    ...ingestionPreview.skipped,
    ...ingestionPreview.failed.filter(item => !materialFailures.includes(item)),
  ] : [];
  const jointPreview = Boolean(ingestionPreview?.valid_papers.length && ingestionPreview.valid_materials.length);
  const recoveryPhase = current?.status === 'waiting_user'
    && ['processing', 'analysis', 'ingestion_preview'].includes(current.phase);
  const active = project.status === 'active';
  const scoring = analyzing || current?.scoring_tasks.some(t => ['queued', 'running'].includes(t.execution_status)) || false;
  return <section aria-label="构建运行" className="maintenance" aria-busy={busy}>
    <h2>构建运行</h2>
    <p>选择已确认的检索词和模型，在同一轮检索论文和资料。核对各来源的命中和失败后，确认进入去重。</p>
    {error && <p role="alert" className="error">{error}</p>}
    <button disabled={busy} onClick={() => { void refresh(); }}>刷新运行与配置</button>
    {pending && <button disabled={busy || !active} onClick={() => { void submit(pending); }}>用原请求核查重试</button>}
    <form onSubmit={event => { event.preventDefault(); if (!model) return; const body = { graph_mode: graphMode, pdf_extraction_engine: extractionEngine, selected_terms: terms.filter(t => selected.includes(t.id)).map(t => ({ term_id: t.id, confirmed_revision: t.confirmed_revision })), model_selection: model, retrieval_range: { published_from: from ? from + 'T00:00:00Z' : null, published_until: until ? until + 'T00:00:00Z' : null }, result_limit_per_source: limit }; void submit({ path: base + '/construction-runs', key: crypto.randomUUID(), body }); }}>
      <fieldset disabled={busy || !active || !!pending}>
        <legend>启动论文与资料检索</legend>
        <p>{model ? `模型：${model.source} / ${model.model_id}` : '请先在模型设置中显式选择已验证模型，然后刷新。'}</p>
        <p>未确认的词不能用于启动；每次最多选择100条。</p>
        <label>PDF提取引擎<select aria-label="PDF提取引擎" value={extractionEngine} onChange={e => setExtractionEngine(e.target.value)}><option value="pypdf">pypdf 静态文字提取</option><option value="llm_text_cleanup">LLM 文本整理</option></select></label>
        {extractionEngine === 'llm_text_cleanup' && <p>使用本轮所选模型，先静态提取，再仅调整换行。仅整理已有文字层，图片中的文字未识别。输出上限未填写时，本引擎默认4096 tokens；显式设置保持不变。保存实际PDF分类后自动继续原作业。更换引擎需新建运行。</p>}
        <label>知识构建方式<select value={graphMode} onChange={e => setGraphMode(e.target.value)}>
          <option value="incremental">增量构建</option><option value="rebuild">按当前配置与依赖重建</option>
        </select></label>
        {terms.map(term => <label key={term.id}><input type="checkbox" checked={selected.includes(term.id)} disabled={!term.confirmed_revision} onChange={e => setSelected(ids => e.target.checked ? [...ids, term.id] : ids.filter(id => id !== term.id))} />{term.query}{!term.confirmed_revision && '（未确认）'}</label>)}
        <label>开始日期（UTC，含当日）<input type="date" value={from} onChange={e => setFrom(e.target.value)} /></label>
        <label>结束日期（UTC，不含当日）<input type="date" value={until} onChange={e => setUntil(e.target.value)} /></label>
        <label>每个来源返回上限<input type="number" min={1} max={1000} required value={limit} onChange={e => setLimit(Number(e.target.value))} /></label>
        <button disabled={!model || !selected.length || selected.length > 100 || selected.some(id => !terms.some(t => t.id === id && t.confirmed_revision))}>启动检索</button>
      </fieldset>
    </form>
    <fieldset disabled={busy || !active || !!pending}><legend>从已确认资料启动构建</legend>
      <button type="button" onClick={async () => {
        try {
          const list = await all<MaterialOption>(base + '/construction-workspace/supplements?kind=material');
          if (!mounted.current) return;
          const available = list.items.filter(i => i.confirmation_status === 'confirmed' && i.inclusion_status === 'pending');
          setMaterials(available); setChosenMaterials(ids => ids.filter(id => available.some(i => i.id === id)));
        } catch (e) { if (mounted.current) failed(e); }
      }}>加载可选资料</button>
      {materials.map(i => <label key={i.id}><input type="checkbox" checked={chosenMaterials.includes(i.id)} onChange={e => setChosenMaterials(ids => e.target.checked ? [...ids, i.id] : ids.filter(id => id !== i.id))} />{i.title}</label>)}
      <label><input type="checkbox" checked={rebuildSupplements} onChange={event => setRebuildSupplements(event.target.checked)} />按当前规则重建已有知识并纳入本次补充</label>
      <button disabled={(!model && rebuildSupplements) || !chosenMaterials.length || (!model && materials.some(i => chosenMaterials.includes(i.id) && i.processing.status === "available"))} onClick={() => void submit({path: base + '/construction-runs', key: crypto.randomUUID(), body: {mode: 'revision_only', supplement_ids: chosenMaterials, ...(rebuildSupplements ? {graph_mode: 'rebuild'} : {}), ...(model ? {model_selection: model} : {})}})}>启动资料构建</button>
    </fieldset>
    <fieldset disabled={busy || !active || !!pending}>
      <legend>从已确认的补充论文启动构建</legend>
      <button type="button" onClick={async () => {
        try {
          const items = await availablePapers();
          if (mounted.current) {
            setPaperSupplements(items);
            setChosenPaper(id => items.some(item => item.id === id) ? id : '');
          }
        } catch (error) { if (mounted.current) failed(error); }
      }}>加载可选论文</button>
      <label>待纳入论文<select value={chosenPaper} onChange={event => setChosenPaper(event.target.value)}>
        <option value="">选择论文</option>
        {paperSupplements.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
      </select></label>
      <button disabled={!chosenPaper || !model} onClick={() => void submit({
        path: base + '/construction-runs', key: crypto.randomUUID(),
        body: { mode: 'revision_only', supplement_ids: [chosenPaper], model_selection: model, ...(rebuildSupplements ? {graph_mode: 'rebuild'} : {}) },
      })}>启动补充论文构建</button>
      <button disabled={!chosenPaper || !chosenMaterials.length || !model} onClick={() => void submit({
        path: base + '/construction-runs', key: crypto.randomUUID(),
        body: { mode: 'revision_only', supplement_ids: [chosenPaper, ...chosenMaterials], model_selection: model, ...(rebuildSupplements ? {graph_mode: 'rebuild'} : {}) },
      })}>启动论文与资料构建</button>
    </fieldset>
    <AssociationRemoval key={project.id + actor} disabled={busy || !active || !!pending || !runs.some(run => run.published_knowledge_version_id)}
      load={async kind => {
        const head = await api<{ default_knowledge_version_id: string }>(base, { headers });
        const version = head.default_knowledge_version_id;
        const query = '?knowledge_version_id=' + encodeURIComponent(version);
        type Member = { id: string; title: string };
        const [papers, materials] = await Promise.all([
          all<Member>(base + '/papers' + query),
          kind === 'all' ? all<Member>(base + '/materials' + query) : { items: [] },
        ]);
        return { version, items: [
          ...papers.items.map(item => ({ ...item, kind: 'paper' as const })),
          ...materials.items.map(item => ({ ...item, kind: 'material' as const })),
        ] };
      }}
      preview={async selection => {
        const path = base + '/construction-workspace';
        const ws = await api<{ revision: string }>(path, { headers });
        return write(path + '/association-clear-preview', { expected_revision: ws.revision, selection }, crypto.randomUUID(), actor);
      }}
      confirm={proof => void submit({ path: base + '/construction-workspace/association-clear-confirm',
        key: crypto.randomUUID(), body: { expected_revision: proof.subject_revision,
          confirmation_token: proof.confirmation_token, acknowledged_risk_ids: proof.risks.map(r => r.id) } })}
      onError={failed} />
    <h3>历史运行</h3>
    <ul>{runs.map(run => <li key={run.id}><button disabled={busy} onClick={() => { void inspect(run); }}>{run.created_at} · {runLabel(run)}</button></li>)}</ul>
    {current && <div aria-label="运行详情">
      <h3>{['cancelled', 'failed', 'succeeded'].includes(current.status) ? runLabel(current) : removing ? '等待发布移除结果' : current.status === 'queued' ? '排队中' : current.status === 'waiting_user' && current.phase === 'screening' ? '去重结果待核对' : current.phase === 'processing' ? current.status === 'running' ? '正在下载解析' : '下载解析结果待确认' : current.phase === 'analysis' ? (current.material_inputs ? (candidates.length ? '论文与资料分析' : '资料分析') : '论文AI分析') : current.phase === 'knowledge_build' ? (current.steps[0]?.result_summary.analysis?.confirmed === false ? '正在核验既有版本' : '正在构建知识版本') : current.phase === 'ingestion_preview' ? (rebuild ? '重建范围待确认' : jointPreview ? '等待确认论文与资料入库' : ingestionPreview?.valid_materials.length ? '资料分析已确认，等待入库确认' : ingestionPreview?.valid_papers.length === 0 ? '检索范围已确认，等待核验基线' : '分析已确认，等待入库确认') : labels[current.status] ?? current.status}</h3>
      {current.status === 'waiting_user' && <p>{current.phase === 'screening' ? '可检查来源、评分并调整有效性。评分使用本轮冻结模型；先在检索词面板确认主题资料分类，再确认本页各来源分类。' : current.phase === 'processing' && current.material_inputs ? '请核对所选资料的正文准备结果和失败项。' : current.phase === 'processing' ? '按固定来源顺序选取首个可用全文；无全文时使用真实摘要。请逐项核对最终来源与失败项。' : current.phase === 'analysis' ? '分析使用本轮冻结模型及已确认文本；失败可重试或人工补全。修改筛选结果会使处理确认失效。' : current.phase === 'ingestion_preview' ? '请核对本次入库范围和已列出的风险。' : '检索已完成，确认后进行标题去重。'}该运行仍占用构建槽，可查看结果或取消。</p>}
      {current.status === 'running' && current.steps.some(step => step.error?.code === 'PROVIDER_RESULT_UNKNOWN') && <p role="alert">来源请求结果未知，系统没有自动重发。此运行仍占用构建槽；可取消后按需要新建运行。</p>}
      {current.baseline_match_preview && <section aria-label="零新增预览"><h4>本轮拟新增论文：0</h4>{current.baseline_match_preview.candidate_count === 0 ? <p>本轮所有来源均已完成检索，共返回 0 条。将核验既有版本 {current.baseline_match_preview.base_knowledge_version_id}。</p> : current.baseline_match_preview.excluded_paper_count ? <p>共返回 {current.baseline_match_preview.candidate_count} 条，去重后待筛选的 {current.baseline_match_preview.excluded_paper_count} 篇论文均已排除，匹配既有论文 {current.baseline_match_preview.matched_paper_count} 篇。请核对排除理由；将核验基线版本 {current.baseline_match_preview.base_knowledge_version_id}。</p> : <><p>{current.baseline_match_preview.candidate_count} 条检索结果全部匹配到基线版本 {current.baseline_match_preview.base_knowledge_version_id} 中的 {current.baseline_match_preview.matched_paper_count} 篇论文。</p><p>可以继续核对并修正匹配。</p></>}<p>版本内容、向量和图谱仍待核验。</p></section>}
      {ingestionPreview && current.status === 'waiting_user' && current.phase === 'ingestion_preview' &&
        <section aria-label="入库预览">
          <h4>入库预览</h4>
          {rebuild && <p>本轮已选择重建。构建将核对保留论文和资料的依赖，并按当前配置生成所需的向量和图谱。</p>}
          {ingestionPreview.base_knowledge_version_id && <p>保留基线版本 {ingestionPreview.base_knowledge_version_id} 的论文和资料。</p>}
          {(!current.material_candidates || candidates.length > 0) &&
            <section aria-label="论文入库预览">
              <p>{ingestionPreview.base_knowledge_version_id ? '本轮拟新增论文' : '拟纳入论文'}：{ingestionPreview.valid_papers.length}；摘要降级：{ingestionPreview.degraded.length}。</p>
              <ul>{ingestionPreview.valid_papers.map(id =>
                <li key={id}>{candidates.find(c => c.id === id)?.metadata.title ?? id}</li>
              )}</ul>
            </section>}
          {current.material_candidates &&
            <section aria-label="资料入库预览">
              <h4>拟纳入资料</h4>
              <p>资料：{ingestionPreview.valid_materials.length}</p>
              <ul>{current.material_candidates.filter(c => ingestionPreview.valid_materials.includes(c.id)).map(c =>
                <li key={c.id}>{c.title}</li>
              )}</ul>
              {materialFailures.length > 0 && <>
                <h4>未纳入的资料来源</h4>
                <ul>{materialFailures.map((failure, index) =>
                  <li key={index}>{current.material_candidates?.find(c => c.id === failure.candidate_id)?.title} · {failure.reason}</li>
                )}</ul>
              </>}
            </section>}
          {ingestionPreview.risks.map(r => <p key={r.id}>{r.message}</p>)}
          {otherIssues.length > 0 && <>
            <p>跳过：{ingestionPreview.skipped.length}；失败：{ingestionPreview.failed.length}。</p>
            {otherIssues.map((item, index) =>
              <p key={index}>{candidates.find(c => c.id === item.candidate_id)?.metadata.title ??
                retrieved.find(c => c.id === item.candidate_id)?.title ?? item.term_id ?? item.candidate_id}
              {item.config_id && ` / 来源 ${item.config_id}`}：{item.reason}</p>
            )}
          </>}
        </section>}
      {current.phase === 'ingestion_preview' && current.waiting_items.flatMap(w => w.confirmation?.blocked_reasons ?? []).map(reason => <p key={reason}>{reason}</p>)}
      {ingestionPreview && current.phase === 'ingestion_preview' && current.waiting_items.map(w => w.allowed_actions?.includes('confirm_ingestion_preview') && w.confirmation && <button key={w.id} disabled={busy || !active || !!pending} onClick={() => void submit({ path: base + '/construction-runs/' + current.id + '/waiting-items/' + w.id + '/confirm', key: crypto.randomUUID(), body: { expected_revision: w.revision, subject_revision: w.confirmation!.subject_revision, candidate_revision: w.confirmation!.candidate_revision, confirmation_token: w.confirmation!.confirmation_token, acknowledged_risk_ids: ingestionPreview.risks.map(r => r.id) } })}>{rebuild ? '确认按当前配置核验并构建版本' : jointPreview ? (ingestionPreview.risks.length ? '接受上述风险并确认论文与资料入库' : '确认论文与资料入库') : ingestionPreview.valid_materials.length ? '确认资料入库' : ingestionPreview.valid_papers.length === 0 ? '确认核验既有版本' : ingestionPreview.risks.length ? '接受上述风险并确认入库' : '确认入库'}</button>)}
      {current.completion?.outcome === "no_change" && <section aria-label="核验结果"><p>已核验既有知识版本 {current.completion.verified_knowledge_version_id}。</p><p>核验时间：{new Date(current.completion.checked_at).toLocaleString()}。检索词：{current.completion.checked_scope.selected_terms.map(t => t.content.query).join("、")}。</p><p>发表日期范围：{current.completion.checked_scope.retrieval_range.published_from ?? "不限起点"} 至 {current.completion.checked_scope.retrieval_range.published_until ?? "不限终点"}，每个来源最多 {current.completion.checked_scope.result_limit_per_source} 条。</p></section>}
      {current.published_knowledge_version_id && <button onClick={async () => {
        const version = current.published_knowledge_version_id!;
        try {
          const query = '?knowledge_version_id=' + encodeURIComponent(version);
          const [papers, materials] = await Promise.all([
            all<{title: string; processing?: {text_source_kind: string}; analysis?: {one_sentence_summary?: string}}>(base + '/papers' + query),
            all<{id: string; title: string; analysis: MaterialAnalysis}>(base + '/materials' + query),
          ]);
          if (mounted.current) setPublished({version, papers: papers.items, materials: materials.items});
        } catch(e) { if (mounted.current) failed(e); }
      }}>查看已发布版本</button>}
      {published && published.version === current.published_knowledge_version_id && <section aria-label="已发布版本">
        <h4>知识版本 {published.version}</h4>
        {published.papers.length === 0 && <p>此版本没有论文证据。</p>}
        {published.papers.map((p,i) => <p key={i}>{p.title} {p.processing?.text_source_kind === 'abstract_fallback' && <strong>摘要降级</strong>} {p.analysis?.one_sentence_summary}</p>)}
        {published.materials.map(item => <details key={item.id}>
          <summary>{item.title}</summary>
          <p>{item.analysis.important_summary}</p>
          {!!item.analysis.relevance_points.length && <ul aria-label="项目相关性要点">
            {item.analysis.relevance_points.map((point, index) => <li key={index}>{point}</li>)}
          </ul>}
          {!!item.analysis.tags?.length && <p>标签 {item.analysis.tags.join('、')}</p>}
        </details>)}
      </section>}
      {current.material_candidates?.map(candidate => {
        const primary = current.material_inputs?.find(input => input.supplement_id === candidate.source_supplement_id);
        return <section key={candidate.id} aria-label={'资料候选 ' + candidate.title}>
          <h4>{candidate.title}</h4><p>{candidate.supplement_ids.length} 份上传归入此候选</p>
          {primary && <a href={base + '/construction-workspace/supplements/' + primary.supplement_id + '/files/' + primary.processing_basis.document_asset_id + '/download'}>下载本候选采用的原件</a>}
          {candidate.state !== 'available' && <p>{candidate.state === 'title_conflict' ? '同标题资料正文不同，请修正标题。' : candidate.state === 'missing_title' ? '格式化后的标题为空。' : '没有可用正文。'}</p>}
          {current.status === 'waiting_user' && ['analysis','ingestion_preview'].includes(current.phase) && candidate.state === 'available' && <form key={candidate.revision} onSubmit={event => {
            event.preventDefault(); const fields = new FormData(event.currentTarget);
            const list = (key: string) => String(fields.get(key)).split('\n').map(value => value.trim()).filter(Boolean);
            const tags = list('tags');
            void submit({path: base + '/construction-runs/' + current.id + '/candidates/' + candidate.id, key:crypto.randomUUID(),method:'PATCH',body:{
              expected_revision:candidate.revision,analysis:{important_summary:String(fields.get('summary')), relevance_points:list('points'), ...(tags.length ? {tags} : {})}
            }});
          }}><fieldset disabled={busy || !active || !!pending || analyzing}><legend>资料分析</legend>
            <label>重要信息摘要<textarea name="summary" required maxLength={10000} defaultValue={candidate.analysis?.important_summary ?? ''}/></label>
            <label>项目相关性要点（每行一条）<textarea name="points" defaultValue={candidate.analysis?.relevance_points.join('\n') ?? ''}/></label>
            <label>可选标签（每行一条）<textarea name="tags" defaultValue={candidate.analysis?.tags?.join('\n') ?? ''}/></label>
            <button>保存资料分析</button>
            <button type="button" onClick={() => void prepareAnalysis(candidate)}>{candidate.analysis ? '重新生成资料分析' : '生成资料分析'}</button>
          </fieldset></form>}
          {candidate.analysis_state === 'agent_draft' && <p>AI 草稿，待人工确认</p>}
          {candidate.analysis_state === 'manual_edit' && <p>已人工修改</p>}
          {candidate.analysis_error && <p role="status">生成未完成，可重试或人工补全 · {candidate.analysis_error}</p>}
          {candidate.analysis_confirmed_revision && <p>已确认分析：{candidate.analysis?.important_summary}</p>}
        </section>;
      })}
      {current.material_inputs && <ul>{current.material_inputs.map(input => <li key={input.supplement_id}>{input.title} · {input.processing.status === 'available' ? '正文可用' : '准备失败'} {input.processing.failure_reason}</li>)}</ul>}
      {current.status === 'waiting_user' && current.phase !== 'ingestion_preview' && current.waiting_items.map(wait => wait.confirmation && <button key={wait.id} disabled={busy || !active || !!pending} onClick={() => { void submit({ path: base + '/construction-runs/' + current.id + '/waiting-items/' + wait.id + '/confirm', key: crypto.randomUUID(), body: { expected_revision: wait.revision, subject_revision: wait.confirmation!.subject_revision, candidate_revision: wait.confirmation!.candidate_revision, confirmation_token: wait.confirmation!.confirmation_token, acknowledged_risk_ids: [] } }); }}>{current.phase === 'screening' ? (current.baseline_match_preview?.candidate_count === 0 ? '确认检索零条，查看核验范围' : current.baseline_match_preview?.excluded_paper_count ? '确认筛选排除，查看核验范围' : current.baseline_match_preview ? '确认全部匹配，查看核验范围' : candidates.some(candidate => candidate.processing_stale && candidate.replacement_supplement_id) ? '确认替换并重新处理' : '确认筛选并下载解析') : current.phase === 'processing' ? '确认处理结果' : current.phase === 'analysis' ? '确认有效分析（失败项不纳入）' : '确认检索并去重'}</button>)}
      <button disabled={busy} onClick={() => { void inspect(current); }}>刷新本次结果</button>
      {current.available_actions?.some(action => action.action === 'append_search_terms' && action.enabled) && appendableTerms.length > 0 &&
        <form onSubmit={event => {
          event.preventDefault();
          const fields = new FormData(event.currentTarget);
          const ids = fields.getAll('append_terms');
          if (!ids.length) { setError('请选择要追加的已确认检索词。'); return; }
          void submit({
            path: base + '/construction-runs/' + current.id + '/append-search-terms',
            key: crypto.randomUUID(),
            body: {
              expected_revision: current.revision,
              selected_terms: appendableTerms.filter(term => ids.includes(term.id)).map(term => ({
                term_id: term.id, confirmed_revision: term.confirmed_revision,
              })),
              reason: String(fields.get('append_reason')),
            },
          });
        }}>
          <fieldset disabled={busy || !active || !!pending}>
            <legend>追加本轮检索词</legend>
            <p>沿用本轮冻结来源、时间范围和剩余额度。</p>
            {appendableTerms.map(term => <label key={term.id}>
              <input type="checkbox" name="append_terms" value={term.id} />{term.query}
            </label>)}
            <label>追加理由<input name="append_reason" required maxLength={10000} /></label>
            <button>追加并检索</button>
          </fieldset>
        </form>}
      {!removing && current.status === 'failed' && <button disabled={busy || !active || !!pending} onClick={() => { void submit({ path: base + '/construction-runs', key: crypto.randomUUID(), body: { rerun_of: current.id, expected_revision: current.revision } }); }}>重新运行</button>}
      {current.temporary_cleanup && <p role="status">临时资产清理：{{ queued: '等待回收', completed: '已完成', failed: '失败' }[current.temporary_cleanup.state]} · 已尝试 {current.temporary_cleanup.attempts} 次 · 已回收暂存文件 {current.temporary_cleanup.reclaimed_objects} 个 · 仍受保护的文件 {current.temporary_cleanup.retained_objects} 个 {current.temporary_cleanup.error}</p>}
      {((current.status === 'failed' && !current.temporary_cleanup) || current.temporary_cleanup?.state === 'failed') &&
        (cleanupReview === current.revision ? <section aria-label="清理范围确认">
          <p>清理后将放弃本次构建的恢复机会。运行记录、人工稿、诊断和已发布版本仍可查阅。</p>
          <button disabled={!active || busy || !!pending} onClick={() => void submit({
            path: base + '/construction-runs/' + current.id + '/temporary-cleanup',
            key: crypto.randomUUID(), body: { expected_revision: current.revision, explicit_confirmation: true }
          })}>确认清理可释放的临时资产</button>
          <button onClick={() => setCleanupReview(null)}>保留临时资产</button>
        </section> : <button disabled={!active || busy || !!pending} onClick={() => setCleanupReview(current.revision)}>清理临时资产</button>)}
      {current.rerun_of && <p>来源构建：{current.rerun_of} · 本次基线：{current.input_snapshot ? current.base_knowledge_version_id ?? '首次构建' : '取得构建槽后确定'}</p>}
      {(materialRun || current.material_inputs || retrieved.some(item => item.imported_supplement)) &&
        ['queued', 'running', 'waiting_user'].includes(current.status) &&
        <p>取消后会删除本次选中且尚未入库的资料。</p>}
      {['queued', 'running', 'waiting_user'].includes(current.status) && <button disabled={busy || !active || !!pending} onClick={() => { void submit({ path: base + '/construction-runs/' + current.id + '/cancel', key: crypto.randomUUID(), body: { expected_revision: current.revision, attempt_id: current.task.attempt_id } }); }}>取消本次构建</button>}
      {!removing && !materialRun && retrievalSummary?.deduplication && <p>不同论文：{retrievalSummary.deduplication.unique_count} · 重复来源：{retrievalSummary.deduplication.duplicate_count} · 身份待补充：{retrievalSummary.deduplication.unresolved_count}</p>}
      {!removing && !materialRun && retrievalStep && <>
        <TableReviewNotice review={retrievalSummary?.table_structure_review} />
        {retrievalStep.error && !retrievalSummary?.table_structure_review && <p role="alert">{retrievalStep.error.code}</p>}
      </>}
      {current.phase === 'screening' && <p>仅处理本轮有效且依据未失效的论文；重复、无效、未判定或失败项保留在列表中，不会作为有效论文下载。</p>}
      {current.status === 'running' && current.phase === 'processing' && <p role="status">正在获取并解析论文。处理期间不能修改候选；可刷新结果或取消。</p>}
      {current.steps[0]?.result_summary.screening && <p aria-label="筛选统计">有效 {current.steps[0].result_summary.screening.valid_count} · 无效 {current.steps[0].result_summary.screening.invalid_count} · 待判定 {current.steps[0].result_summary.screening.pending_count} · 评分失败 {current.steps[0].result_summary.screening.failed_count}</p>}
      {materialRun && analysisStats && <p aria-label="分析统计">有效分析 {analysisStats.completed} · 失败 {analysisStats.failed} · 待完成 {analysisStats.pending} · 人工修改 {analysisStats.manual}</p>}
      {current.analysis_tasks?.map(t => <p key={t.task_id}>分析任务：{t.execution_status}{t.error && ` · ${t.error.code}`}</p>)}
      {scoring && <p role="status">{analyzing ? '分析任务处理中，可刷新查看进度；此时不能修改候选。' : '评分任务处理中，可刷新查看进度；此时不能修改候选。'}</p>}
      {current.scoring_tasks.map(t => <p key={t.task_id}>评分任务：{t.execution_status}{t.error && ` · ${t.error.code}`}</p>)}
      {scorePreview && <section aria-label="评分确认"><h4>{scorePreview.path.endsWith('/generate') ? '分析生成范围确认' : '评分范围确认'}</h4><p>{scorePreview.path.endsWith('/generate') ? (current.material_inputs ? '使用本轮模型和已确认正文生成重要摘要、相关性要点和可选标签。失败保留原稿。' : '使用本轮模型及已确认最终文本生成五字段分析；失败保留原稿。') : '使用本轮模型和各来源原始内容评分，默认有效阈值为7/10。失败保留原判断。'}</p>{scorePreview.proof.risks.map(r => <p key={r.id}>{r.message}</p>)}<ul>{scorePreview.proof.affected_items.map(i => <li key={i.object.id}>{i.object.id}：{i.reason}</li>)}</ul><button disabled={busy || !active || scoring} onClick={() => void submit({ path: scorePreview.path, key: crypto.randomUUID(), body: { ...scorePreview.body, confirmation_token: scorePreview.proof.confirmation_token, acknowledged_risk_ids: scorePreview.proof.risks.map(r => r.id) } })}>{scorePreview.path.endsWith('/generate') ? '确认生成分析' : '确认评分'}</button><button disabled={busy} onClick={() => setScorePreview(null)}>{scorePreview.path.endsWith('/generate') ? '取消分析确认' : '取消评分确认'}</button></section>}
      <details><summary>本轮输入与模型</summary>
        {current.config_snapshot?.pdf_cleanup && <p>引擎：LLM文本整理 · 冻结上下文容量 {current.config_snapshot.pdf_cleanup.context_window_tokens} tokens · 输出上限 {current.config_snapshot.pdf_cleanup.output_tokens} tokens（{current.config_snapshot.pdf_cleanup.output_defaulted ? '整理引擎默认' : '用户显式设置'}）</p>}
        {current.material_inputs ? <p>资料输入已于 {current.input_snapshot?.frozen_at} 冻结。</p> : paperRun && current.input_snapshot ? <p>补充论文输入已于 {current.input_snapshot.frozen_at} 冻结。</p> : removing ? <p>仅移除已确认的知识成员。成功发布后生效，历史版本仍可读取。</p> : current.input_snapshot ? <><p>冻结于 {current.input_snapshot.frozen_at}；每源上限 {current.input_snapshot.result_limit_per_source}</p><p>时间范围：{current.input_snapshot.retrieval_range.published_from ?? '不限'} 至 {current.input_snapshot.retrieval_range.published_until ?? '不限'}（不含结束时刻）</p><ul>{effectiveTerms?.map(t => <li key={t.term_id}>{t.content.query}</li>)}</ul></> : <p>尚未取得构建资格，输入未冻结。</p>}
        {!removing && current.config_snapshot?.model_selection && <><p>本轮模型：{current.config_snapshot.model_selection.source} / {current.config_snapshot.model_selection.model_id}</p><dl>{Object.entries(current.config_snapshot.parameters).map(([name, value]) => <div key={name}><dt>{name}</dt><dd>{JSON.stringify(value)}</dd></div>)}</dl></>}
      </details>
      {!removing && !materialRun && retrievalSummary && <div className="retrieval-results-layout">
          {(!paperRun && !processingStats && !analysisStats) && <RetrievalResultsSidebar summary={retrievalSummary} terms={frozenTerms} groups={{ paper: paperGroup, material: materialGroup }} />}
          {(processingStats || analysisStats) && <aside aria-label="处理与分析侧栏" className="retrieval-results-sidebar">
            {processingStats && <section aria-label="处理统计">
              <h4>文件获取与文本解析</h4>
              <p>全文 {processingStats.available} · 摘要降级 {processingStats.degraded} · 失败 {processingStats.failed}</p>
              <p>待处理 {processingStats.pending} · 未纳入处理 {processingStats.excluded} · 可重试 {recoveryPhase ? recoverable.length : 0}</p>
              {recoveryPhase && !!recoverable.length && <ul>{recoverable.map(candidate =>
                <li key={candidate.id}><a href={'#paper-processing-' + candidate.id}>{candidate.metadata.title}</a></li>
              )}</ul>}
            </section>}
            {analysisStats && <section aria-label="分析统计">
              <h4>论文分析</h4>
              <p>有效 {analysisStats.completed} · 失败 {analysisStats.failed} · 待完成 {analysisStats.pending} · 人工修改 {analysisStats.manual}</p>
              <p>{analysisStats.confirmed ? '已确认分析范围' : '待确认分析范围'}</p>
            </section>}
          </aside>}
        <div>
        {materialGroup && <RetrievedMaterials items={retrieved} groupId={materialGroup} terms={frozenTerms} sources={retrievalSummary.sources}
          onImport={active && !busy && !pending && !scoring && !rebuild && current.status === 'waiting_user' && current.phase === 'screening'
            ? item => void submit({ path: base + '/construction-runs/' + current.id + '/candidates/' + item.id + '/import-material',
                key: crypto.randomUUID(), body: { expected_revision: item.revision, explicit_confirmation: true } })
            : undefined}
          onSeparate={active && !busy && !pending && !scoring && current.status === 'waiting_user' && ['screening', 'processing', 'analysis', 'ingestion_preview'].includes(current.phase)
            ? (item, reason) => void submit({ path: base + '/construction-runs/' + current.id + '/candidates/' + item.id + '/deduplication-decision',
                key: crypto.randomUUID(), body: { expected_revision: item.revision, decision: 'distinct', reason } })
            : undefined} />}
        {paperGroup && <section id={paperGroup} tabIndex={-1} aria-label={paperRun ? '补充论文候选' : '论文检索结果'}>
        <h4>{paperRun ? '补充论文候选' : '论文检索结果'}</h4>
        <ul>{candidates.map(candidate => <li key={candidate.id}><strong>{candidate.metadata.title}</strong><p>{candidate.metadata.authors.join('、')} · {candidate.metadata.year ?? '年份未知'}</p><p>{candidate.metadata.abstract}</p><p>{candidateBasis(candidate.source, frozenTerms, retrievalSummary.sources)}</p>
        {candidate.cleanup_pending && <section aria-label={'全文分类等待 ' + candidate.id}><p>待整理全文来源：{candidate.cleanup_pending.source_id}。摘要公开不代表此文件公开；保存分类后自动继续原作业。</p><a href={base + '/construction-runs/' + current.id + '/candidates/' + candidate.id + '/files/' + candidate.cleanup_pending.document_asset_id + '/download'}>核对待整理的PDF</a>
          {candidate.cleanup_pending.material_classification.confirmation_status === 'confirmed' ? <p>全文分类已保存，原作业将自动重验权限和预算后继续。</p> : <form aria-label={'全文分类 ' + candidate.id} onSubmit={event => { event.preventDefault(); const form = new FormData(event.currentTarget); const v = candidate.cleanup_pending!.material_classification; void submit({ path: base + '/material-sources/' + v.source.source_id + '/classification/confirm', key: crypto.randomUUID(), body: { expected_revision: v.revision, content_revision: v.source.content_revision, classification: String(form.get('classification')), basis: String(form.get('basis')), explicit_confirmation: true } }); }}><fieldset disabled={busy || !active || !!pending || current.status !== 'waiting_user'}><legend>实际PDF文件分类</legend><label>全文分类<select aria-label="全文分类" name="classification" defaultValue="private"><option value="private">私人</option><option value="public">公开</option></select></label><label>全文分类依据<input name="basis" required maxLength={2000} /></label><button>保存全文分类并继续</button></fieldset></form>}
        </section>}
        {candidate.processing && <section id={'paper-processing-' + candidate.id} aria-label={'论文处理 ' + candidate.id}>
          <p>{candidate.processing_stale ? '此前处理结果，当前依据已变化，需重新处理确认' : '当前处理结果'}</p><h4>{candidate.processing.status === 'available' ? '全文解析' : candidate.processing.status === 'degraded' ? '摘要降级（不是全文）' : '处理失败'}</h4>
          {candidate.processing.cleanup && <><p>仅整理已有文字层，图片中的文字未识别。模型仅建议换行，原始文件和提取文本均保留。</p><button disabled={busy} onClick={async () => { const version = epoch.current; try { const result = await api<{raw_text: string; text: string}>(base + '/construction-runs/' + current.id + '/candidates/' + candidate.id + '/processing-text', { headers }); if (mounted.current && epoch.current === version) setComparison(old => ({ ...old, [candidate.id]: result })); } catch (e) { if (mounted.current && epoch.current === version) failed(e); } }}>核对原始与整理全文</button>{comparison[candidate.id] && <div><h5>原始提取全文</h5><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{comparison[candidate.id].raw_text}</pre><h5>整理后全文</h5><pre style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{comparison[candidate.id].text}</pre></div>}</>}
          <p>{candidate.processing.failure_reason} · {candidate.processing.basis.confirmed_revision ? '已确认处理结果' : '处理结果未确认'}</p>
          <p>本轮所用来源：{candidate.processing.selected_source_id
            ? (candidate.processing.selected_source_id === candidate.replacement_supplement_id ? '替换 PDF · ' : '') + candidate.processing.selected_source_id
            : '无可用来源'}。选择顺序：{candidate.processing.source_ids.join(' → ')}。不表示所选版本最新或其他来源无效。</p>
          {candidate.processing.text_preview && <details><summary>查看所用文本节选（前2000字符，共{candidate.processing.text_length_chars}字符）</summary><p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{candidate.processing.text_preview}</p></details>}
          <ul>{candidate.processing.source_attempts.map(a => <li key={a.source_id}>{a.source_id}：{{ selected_full_text: '已选择全文', selected_abstract: '已选择摘要降级', failed: '未取得可用全文', not_attempted: '未尝试（请结合最终来源和预算状态核对）' }[a.state]}</li>)}</ul><ul>{candidate.processing.diagnostics.map((d, i) => <li key={i}>来源 {d.source_id ?? '未知'}：{{ source_unavailable: '文件不可获取', corrupt_content: '文件不可解析', encrypted_content: '文件已加密', no_usable_text: '没有可提取文字', safety_limit: '超过安全解析限制', parser_unavailable: '解析能力不可用', cleanup_failed: '模型整理未产生完整可用结果', capacity_exceeded: '文本超出当前容量或调用次数限制', budget_exhausted: '整理预算耗尽' }[d.reason] ?? '处理失败'}</li>)}</ul>
          {candidate.document_refs?.map(id => <a key={id} href={base + '/construction-runs/' + current.id + '/candidates/' + candidate.id + '/files/' + id + '/download'}>下载本轮保存的PDF（实际使用文本以上方来源为准）</a>)}
          {recoveryPhase && candidate.deduplication?.state === 'distinct' && !candidate.processing_stale
            && ['failed', 'unsupported', 'degraded'].includes(candidate.processing.status)
            && <PaperProcessingRecovery key={candidate.revision} title={candidate.metadata.title}
              disabled={busy || !active || !!pending || scoring} load={availablePapers}
              retry={() => void submit({
                path: base + '/construction-runs/' + current.id + '/candidates/' + candidate.id + '/retry-processing',
                key: crypto.randomUUID(), body: { expected_revision: candidate.revision },
              })}
              replace={item => void submit({
                path: base + '/construction-runs/' + current.id + '/candidates/' + candidate.id + '/replace-source',
                key: crypto.randomUUID(), body: { expected_revision: candidate.revision,
                  supplement_id: item.id, supplement_confirmed_revision: item.confirmed_revision },
              })} />}
          {candidate.processing.replacement_classification && <form onSubmit={event => {
            event.preventDefault();
            const values = new FormData(event.currentTarget);
            const classification = candidate.processing!.replacement_classification!;
            void submit({
              path: base + '/material-sources/' + classification.source.source_id + '/classification/'
                + (classification.confirmation_status === 'confirmed' ? 'correct' : 'confirm'),
              key: crypto.randomUUID(),
              body: { expected_revision: classification.revision, content_revision: classification.source.content_revision,
                classification: values.get('classification'), basis: values.get('basis'), explicit_confirmation: true },
            });
          }}><fieldset disabled={busy || !active || !!pending}>
            <legend>替换 PDF 来源分类</legend>
            <label>分类<select name="classification" defaultValue={candidate.processing.replacement_classification.classification}>
              <option value="private">私人</option><option value="public">公开</option>
            </select></label>
            <label>分类依据<input name="basis" required maxLength={2000} /></label>
            <button>保存替换来源分类</button>
          </fieldset></form>}
          {candidate.processing.material_classification && <form aria-label={'解析全文分类 ' + candidate.id} onSubmit={event => { event.preventDefault(); const form = new FormData(event.currentTarget); const v = candidate.processing!.material_classification!; void submit({ path: base + '/material-sources/' + v.source.source_id + '/classification/' + (v.confirmation_status === 'confirmed' ? 'correct' : 'confirm'), key: crypto.randomUUID(), body: { expected_revision: v.revision, content_revision: v.source.content_revision, classification: String(form.get('classification')), basis: String(form.get('basis')), explicit_confirmation: true } }); }}><fieldset disabled={busy || !active || !!pending}><legend>实际解析全文分类</legend><label>文件分类<select name="classification" defaultValue="private"><option value="private">私人</option><option value="public">公开</option></select></label><label>文件分类依据<input name="basis" required maxLength={2000} /></label><button>保存解析全文分类</button></fieldset></form>}
          {candidate.processing.material_classification && <p>全文分类：{candidate.processing.material_classification.confirmation_status === 'confirmed' ? candidate.processing.material_classification.classification : '尚未确认；摘要公开不代表全文公开'}。后续AI使用前仍须确认全文分类及当前权限。</p>}
        </section>}
        {(candidate.analysis || candidate.retained_analysis || (candidate.deduplication?.state === 'distinct' && candidate.processing?.basis.confirmed_revision)) && <PaperAnalysis key={candidate.id + candidate.revision} candidate={candidate} abstractFallback={!candidate.processing_stale && candidate.processing?.text_source_kind === 'abstract_fallback'} disabled={busy || !active || !!pending || scoring || current.status !== 'waiting_user' || !['analysis', 'ingestion_preview'].includes(current.phase) || !candidate.processing?.basis.confirmed_revision || !!candidate.processing_stale} generate={() => void prepareAnalysis(candidate)} save={analysis => void submit({ path: base + '/construction-runs/' + current.id + '/candidates/' + candidate.id, method: 'PATCH', key: crypto.randomUUID(), body: { expected_revision: candidate.revision, analysis } })} />}
        {!!candidate.processing_history?.length && <details><summary>保留的处理记录</summary><ul>{candidate.processing_history.map((entry, index) => <li key={index}>来源 {entry.selected_source_id ?? '无'} · {entry.text_source_kind === 'abstract_fallback' ? '摘要降级' : entry.text_source_kind === 'full_text' ? '全文' : '无可用文本'} · {entry.basis.confirmed_revision ? '曾确认' : '未确认'}<p style={{ whiteSpace: 'pre-wrap' }}>{entry.text_preview}</p></li>)}</ul></details>}
        {candidate.material_classification && <form aria-label={'来源分类 ' + candidate.id} onSubmit={event => { event.preventDefault(); const form = new FormData(event.currentTarget); const v = candidate.material_classification!; void submit({ path: base + '/material-sources/' + v.source.source_id + '/classification/' + (v.confirmation_status === 'confirmed' ? 'correct' : 'confirm'), key: crypto.randomUUID(), body: { expected_revision: v.revision, content_revision: v.source.content_revision, classification: String(form.get('classification')), basis: String(form.get('basis')), explicit_confirmation: true } }); }}><fieldset disabled={busy || !active || !!pending}><legend>本来源标题与摘要分类</legend><p>{candidate.material_classification.confirmation_status === 'confirmed' ? '已确认：' + candidate.material_classification.classification : '建议' + (candidate.material_classification.classification === 'private' ? '私人' : '公开') + '，尚未确认'}</p><label>分类<select name="classification" defaultValue={candidate.material_classification.classification}><option value="public">公开</option><option value="private">私人</option></select></label><label>实际内容依据<input name="basis" required maxLength={2000} /></label><button>确认来源分类</button></fieldset></form>}
        {candidate.deduplication && <section aria-label={'论文评分 ' + candidate.id}><p>评分：{candidate.screening.score ?? '未判定'} / 10 · {candidate.screening_stale ? '依据已变化，待复核' : candidate.screening.valid === null ? '待判定' : candidate.screening.valid ? '有效' : '无效'} · {candidate.screening_state === 'manual_edit' ? '人工修改' : candidate.screening_state === 'manual_confirm' ? '人工确认' : candidate.screening.score === null && candidate.screening.valid === null ? '尚无判断' : '模型草稿'}</p>{candidate.screening.reason && <p>{candidate.screening.reason}</p>}<p>默认评分阈值：7 / 10（系统默认）</p>{candidate.screening_modified_at && <p>最后人工修改：{candidate.screening_modified_by} · {candidate.screening_modified_at}</p>}{!!candidate.screening_history?.length && <details><summary>保留的判断记录</summary><ul>{candidate.screening_history.map((entry, index) => <li key={index}>{entry.at} · {entry.actor_id} · {entry.state === 'manual_edit' ? '人工修改' : entry.state === 'manual_confirm' ? '人工确认' : '模型草稿'} · 评分 {entry.screening.score ?? '未判定'} · {entry.screening.valid === null ? '待判定' : entry.screening.valid ? '有效' : '无效'} · {entry.screening.reason}</li>)}</ul></details>}{candidate.screening_error && <p role="alert">评分失败：{candidate.screening_error}；已有判断保留。</p>}{candidate.screening_basis && <details><summary>{candidate.screening_state === 'manual_edit' ? '原机器评分依据（当前以人工判断为准）' : '评分依据'}</summary><p>阈值：{candidate.screening_basis.threshold}（系统默认）；模型：{candidate.screening_basis.model_selection.model_id}</p><p>理论价值：{candidate.screening_basis.reasons.theoretical}</p><p>技术价值：{candidate.screening_basis.reasons.technical}</p><p>Project相关性：{candidate.screening_basis.reasons.relevance}</p></details>}
          {candidate.deduplication.state === 'distinct' && <><button disabled={busy || !active || !!pending || scoring || current.status !== 'waiting_user'} onClick={() => void prepareScore(candidate)}>评分或重新评分</button>
          <form aria-label={'调整评分 ' + candidate.id} onSubmit={event => { event.preventDefault(); const form = new FormData(event.currentTarget); const score = String(form.get('score') ?? '').trim(); const valid = String(form.get('valid') ?? ''); if (!score && !valid) { setError('请填写评分或选择有效性。'); return; } void submit({ path: base + '/construction-runs/' + current.id + '/candidates/' + candidate.id, method: 'PATCH', key: crypto.randomUUID(), body: { expected_revision: candidate.revision, screening: { ...(score ? { score: Number(score) } : {}), ...(valid ? { valid: valid === 'true' } : {}), reason: String(form.get('reason')) } } }); }}><fieldset disabled={busy || !active || !!pending || scoring || current.status !== 'waiting_user'}><legend>人工调整评分和有效性</legend><label>评分<input name="score" type="number" min={0} max={10} step="any" placeholder="留空则不修改评分" /></label><label>有效性<select name="valid" aria-label="有效性" defaultValue=""><option value="">随新评分判断；无新评分则保持</option><option value="true">有效</option><option value="false">无效</option></select></label><label>判断理由<input name="reason" required maxLength={10000} /></label><button>保存人工评分</button></fieldset></form></>}
        </section>}
        {candidate.reimport_confirmation && <p>已确认重新导入：{candidate.reimport_confirmation.target.title}。请继续完成本轮筛选、处理与分析。</p>}
        {!candidate.reimport_confirmation && !!candidate.reimport_targets?.length && current.phase === 'screening' &&
          <section aria-label="已移除论文">
            <p>同标题论文曾被移除。重新导入将在成功发布后纳入新版，历史版本保留原修订。</p>
            {candidate.reimport_targets.map(target =>
              <button key={target.removal_id} type="button"
                disabled={!active || busy || !!pending || scoring || current.status !== 'waiting_user'}
                onClick={() => void submit({
                  path: base + '/construction-runs/' + current.id + '/candidates/' + candidate.id + '/deduplication-decision',
                  key: crypto.randomUUID(), body: { expected_revision: candidate.revision, decision: 'reimport', target, explicit_confirmation: true },
                })}>确认重新导入 {target.title} · {target.asset_id.slice(0, 8)}</button>
            )}
          </section>}
        {candidate.deduplication && <><p>{candidate.deduplication.state === 'match' ? `重复来源，归入候选 ${candidate.deduplication.matched_candidate_id}` : candidate.deduplication.state === 'match_existing' ? `已存在于当前知识版本：${candidate.deduplication.matched_project_asset_id}` : candidate.deduplication.state === 'needs_existing_resolution' ? '同标题对应多个已有身份，请人工核对' : candidate.deduplication.state === 'needs_title' ? '标题无有效身份，请人工核对' : '独立论文'} · {candidate.deduplication.origin === 'human' ? '人工决定' : '标题自动判断'}</p>
        <ul>{candidate.deduplication.history.map((entry, index) => <li key={index}>{entry.at} · {entry.decision} · {entry.reason}</li>)}</ul>
        {current.status === 'waiting_user' && <form aria-label={'纠正去重 ' + candidate.id} onSubmit={event => { event.preventDefault(); const form = new FormData(event.currentTarget); const selectedTarget = String(form.get('target') ?? ''); const existingId = String(form.get('existing_asset') ?? '').trim(); if (existingId && selectedTarget) { setError('请选择一个合并目标。'); return; } const target = existingId ? 'asset:' + existingId : selectedTarget; void submit({ path: base + '/construction-runs/' + current.id + '/candidates/' + candidate.id + '/deduplication-decision', key: crypto.randomUUID(), body: { expected_revision: candidate.revision, decision: target ? 'match' : 'distinct', ...(target.startsWith('asset:') ? { matched_project_asset_id: target.slice(6) } : target ? { matched_candidate_id: target, matched_candidate_revision: candidates.find(item => item.id === target)!.revision } : {}), reason: String(form.get('reason')) } }); }}>
          <fieldset disabled={busy || !active || !!pending || scoring}><legend>纠正合并结果</legend><label>处理方式<select name="target"><option value="">独立保留（撤销误合并）</option>{(candidate.deduplication?.baseline_matches ?? []).map(item => <option key={item.project_paper_id} value={'asset:' + item.project_paper_id}>合并到已有论文：{item.project_paper_id.slice(0, 8)}</option>)}{candidates.filter(other => other.id !== candidate.id && other.deduplication?.group_id).map(other => <option key={other.id} value={other.id}>合并到：{other.metadata.title} · {other.id.slice(0, 8)}</option>)}</select></label><label>其他已有论文 ID（可选）<input name="existing_asset" /></label><label>纠正理由<input name="reason" required maxLength={10000} /></label><button>保存去重决定</button></fieldset>
        </form>}</>}
      </li>)}</ul>
        </section>}
        </div>
      </div>}
    </div>}
  </section>;
}
