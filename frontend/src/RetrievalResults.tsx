import { materialAvailability } from './materialSourceLabels';

type Basis = {
  search_term_id: string;
  provider_config_ref: { source?: string; config_id: string };
};
export type SourceResult = {
  term_id: string;
  source?: string;
  config_id: string;
  source_name?: string;
  provider?: string;
  kind?: 'paper' | 'material';
  status: 'succeeded' | 'failed' | 'skipped';
  count: number;
  error: string | null;
  limited?: boolean;
  skipped_date?: number;
  skipped_invalid?: number;
  diagnostics?: Record<string, number>;
};
type RejectedSource = { config_id?: string; reason_code: string; provider?: string };
type SourceRef = { source: 'user' | 'system'; config_id: string };
export type RetrievalSummary = {
  candidate_count: number;
  material_candidate_count?: number;
  material_deduplication?: { unique_count: number; duplicate_count: number; unresolved_count: number };
  sources: SourceResult[];
  resolution: {
    executable: { term_id: string; query?: string; rejected: RejectedSource[] }[];
    failed: { term_id: string; query?: string; source_refs?: SourceRef[]; resolution: { rejected: RejectedSource[]; reason_code?: string | null } }[];
  } | null;
};
export type RetrievedMaterial = {
  id: string;
  revision: string;
  title: string | null;
  title_status: 'provided' | 'needs_title';
  content_format: string | null;
  availability: string;
  source: Basis & { url: string | null };
  imported_supplement?: { id: string; processing_status: string; confirmation_status: string };
  deduplication: {
    state: 'distinct' | 'match' | 'match_existing' | 'needs_existing_resolution';
    origin?: 'human';
    history?: { reason: string }[];
  } | null;
};

const sourceState = { succeeded: '成功', failed: '失败', skipped: '跳过' };
const materialMatch = {
  distinct: '独立资料',
  match: '重复资料来源',
  match_existing: '已匹配知识库资料',
  needs_existing_resolution: '同标题对应多个已有资料，待核对',
};

function rejectedSource(reason: RejectedSource) {
  return [reason.provider, reason.config_id, reason.reason_code].filter(Boolean).join(' · ');
}

function sourceLabel(source?: SourceResult) {
  if (!source) return '';
  return [source.provider, source.source_name, source.config_id.slice(0, 8)].filter(Boolean).join(' · ');
}

export function candidateBasis(basis: Basis | { supplement_id: string; source_kind: string; url?: string | null }, terms: Map<string, string>, sources: SourceResult[]) {
  if ('supplement_id' in basis && basis.supplement_id) {
    return basis.source_kind === 'upload' ? '手动补充 · PDF 上传' : '手动补充 · ' + (basis.url ?? '论文标识');
  }
  if (!('provider_config_ref' in basis) || !basis.provider_config_ref) return '来源未记录';
  const config = basis.provider_config_ref;
  const hit = sources.find(item => item.config_id === config.config_id && item.term_id === basis.search_term_id
    && (!item.source || !config.source || item.source === config.source));
  return `来源 ${sourceLabel(hit) || config.config_id} · 检索词 ${terms.get(basis.search_term_id) ?? basis.search_term_id}`;
}

export function RetrievalResultsSidebar({ summary, terms, groups }: {
  summary: RetrievalSummary;
  terms: Map<string, string>;
  groups: { paper?: string; material?: string };
}) {
  const termLabel = (id: string, query?: string) => terms.get(id) ?? query ?? id;
  const sources = summary.sources;
  const anyFailure = sources.some(source => source.status === 'failed') ||
    !!summary.resolution?.failed.length || summary.resolution?.executable.some(term => term.rejected.length);
  return <aside aria-label="检索结果摘要" className="retrieval-results-sidebar">
    <h4>检索结果</h4>
    <p>{groups.paper ? <a href={'#' + groups.paper}>候选论文</a> : '候选论文'}：{summary.candidate_count}</p>
    <p>{groups.material ? <a href={'#' + groups.material}>候选资料</a> : '候选资料'}：{summary.material_candidate_count ?? 0}</p>
    {summary.material_deduplication && <p>
      独立资料 {summary.material_deduplication.unique_count} · 重复 {summary.material_deduplication.duplicate_count} · 待核对 {summary.material_deduplication.unresolved_count}
    </p>}
    {anyFailure && <p role="status">{sources.some(source => source.status === 'succeeded')
      ? '部分来源未完成，可继续核对成功结果。'
      : '本轮没有成功的来源。请检查来源配置或检索词，再重新运行。'}</p>}
    <ul aria-label="按来源与检索词">
      {sources.map(source => <li key={[source.source, source.config_id, source.term_id].join(':')}>
        来源 {sourceLabel(source) || source.config_id} · 检索词 {termLabel(source.term_id)}：
        {source.count} 条{source.kind === 'material' ? '资料' : '论文'} · {sourceState[source.status]}
        {source.error && ` · ${source.error}`}
        {source.limited && ' · 来源结果不完整或已达到返回上限'}
        {!!source.skipped_date && ` · ${source.skipped_date} 条日期不符或缺失`}
        {!!source.skipped_invalid && ` · ${source.skipped_invalid} 条缺少可核对的资料线索`}
        {Object.entries(source.diagnostics ?? {}).map(([state, count]) => ` · ${materialAvailability[state]} ${count} 条`)}
      </li>)}
      {summary.resolution?.executable.flatMap(term => term.rejected.map((reason, index) =>
        <li key={term.term_id + index}>检索词 {termLabel(term.term_id, term.query)} 的部分来源不可用：{rejectedSource(reason)}</li>
      ))}
      {summary.resolution?.failed.map(term =>
        <li key={term.term_id}>检索词 {termLabel(term.term_id, term.query)} 未执行：
          {term.resolution.rejected.map(rejectedSource).join('；') || term.resolution.reason_code || '没有可用来源'}
          {term.source_refs && `。本词所选来源 ${term.source_refs.map(ref =>
            `${ref.source === 'user' ? '个人' : '系统'} ${ref.config_id.slice(0, 8)}`).join('、')}`}
        </li>
      )}
    </ul>
  </aside>;
}

export function RetrievedMaterials({ items, groupId, terms, sources, onSeparate, onImport }: {
  items: RetrievedMaterial[];
  groupId: string;
  terms: Map<string, string>;
  sources: SourceResult[];
  onSeparate?: (item: RetrievedMaterial, reason: string) => void;
  onImport?: (item: RetrievedMaterial) => void;
}) {
  return <section aria-label="资料检索结果" id={groupId} tabIndex={-1}>
    <h4>资料检索结果</h4>
    <ul>{items.map(item => <li key={item.id}>
      <strong>{item.title_status === 'needs_title' ? '标题待补充' : item.title}</strong>
      <p>{candidateBasis(item.source, terms, sources)}</p>
      <p>{item.content_format?.toUpperCase() ?? '格式未提供'} · {materialAvailability[item.availability]}
        {item.deduplication && ` · ${materialMatch[item.deduplication.state]}`}</p>
      {item.source.url && <a href={item.source.url} target="_blank" rel="noreferrer">查看来源链接</a>}
      {item.imported_supplement ? <p role="status">
        {item.imported_supplement.processing_status === 'failed' ? '获取或解析失败' :
          item.imported_supplement.confirmation_status === 'confirmed' ? '资料已确认' :
          item.imported_supplement.processing_status === 'available' ? '已准备，请在补充资料中确认' : '正在获取和准备资料'}
      </p> : onImport && item.availability === 'download_hint' &&
        (!item.deduplication || item.deduplication.state === 'distinct') &&
        <button onClick={() => onImport(item)}>接收检索资料</button>}
      {item.deduplication?.origin === 'human' && item.deduplication.history?.map((decision, index) =>
        <p key={index}>人工独立保留 · {decision.reason}</p>
      )}
      {onSeparate && item.deduplication && item.deduplication.state !== 'distinct' &&
        <form onSubmit={event => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          onSeparate(item, String(data.get('reason')));
        }}>
          <label>撤销理由<input name="reason" required maxLength={10000} /></label>
          <button>撤销资料合并</button>
        </form>}
    </li>)}</ul>
  </section>;
}
