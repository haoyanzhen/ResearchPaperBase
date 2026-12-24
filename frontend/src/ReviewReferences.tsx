import { useEffect, useRef, useState } from 'react';
import type { Evidence } from './researchStream';

export type ChapterReviewRecord = {
  incomplete?: boolean;
  id: string; content_revision: string; knowledge_version_id?: string;
  issues: {id: string; source_revision: string; description: string; omitted_evidence?: Evidence[]}[];
};
export function selfReviewIncomplete(records: ChapterReviewRecord[] | undefined, revision?: string) {
  const latest = records?.at(-1);
  return latest?.incomplete && latest.content_revision === revision;
}

export type CitationOccurrence = {start:number; end:number; evidence_ids:string[]};
export type ReviewCitationFormat = 'paper_passage';
function referenceGroups(references: Evidence[]) {
  const sources = new Map<string, Map<string, Evidence>>();
  for (const ref of references) {
    const identity = JSON.stringify([ref.asset_kind, ref.asset_id]);
    let passages = sources.get(identity);
    if (!passages) {
      passages = new Map();
      sources.set(identity, passages);
    }
    if (!passages.has(ref.id)) passages.set(ref.id, ref);
  }
  return Array.from(sources.values(), passages => Array.from(passages.values()));
}
type Props = {
  citationFormat?: ReviewCitationFormat | null;
  manuscript?: {text:string; occurrences?: CitationOccurrence[]};
  label?:'草稿引用'|'章节引用'|'大纲支撑证据'|'终稿引用'; historical?: boolean; chapterVersion?: string | null; chapterRevision?: string; reviews?: ChapterReviewRecord[];
  project: string; actor: string; references: Evidence[]; markdown: string;
  api: <T>(url: string, init?: RequestInit) => Promise<T>;
  failed: (reason: unknown) => void;
};

export function ReviewReferences({ project, actor, references, markdown, api, failed, historical, citationFormat, manuscript, label = '章节引用', chapterVersion, chapterRevision, reviews = [] }: Props) {
  type Resolved = Evidence & { asset_kind: string; resolution: { integrity: string } };
  const [selected, setSelected] = useState<{ ref: Resolved; title: string; files: string[]; sourceNodes: string[] } | null>(null);
  const [download, setDownload] = useState<{filename:string; download_url:string} | null>(null);
  type GraphNode = {id: string; label: string; kind: string};
  const [node, setNode] = useState<GraphNode | null>(null);
  const [occurrence, setOccurrence] = useState<CitationOccurrence | null>(null);
  const sequence = useRef(0);
  const markerButton = useRef<HTMLButtonElement>(null);
  const passagePanel = useRef<HTMLElement>(null);
  const originalPanel = useRef<HTMLElement>(null);
  useEffect(() => {
    if (markerButton.current) {
      if (selected) originalPanel.current?.focus();
      else if (occurrence) passagePanel.current?.focus();
    }
  }, [selected, occurrence]);
  useEffect(() => () => { sequence.current++; }, []);
  async function open(ref: Evidence) {
    const serial = ++sequence.current;
    setSelected(null); setDownload(null); setNode(null);
    const path = '/api/v1/projects/' + project;
    const version = '?knowledge_version_id=' + encodeURIComponent(ref.knowledge_version_id);
    const options = { headers: { 'X-Expected-Actor': actor } };
    try {
      const result = await api<Resolved>(path + '/evidence/' + ref.id + version, options);
      if (result.project_id !== project || result.knowledge_version_id !== ref.knowledge_version_id ||
          result.id !== ref.id || result.asset_id !== ref.asset_id ||
          (ref.asset_kind && result.asset_kind !== ref.asset_kind)) throw new Error('引用定位失配');
      const collection = result.asset_kind === 'material' ? 'materials' : 'papers';
      const source = await api<{title: string; knowledge_version_id: string; id: string; project_id: string; graph_refs?: string[]; document_refs?: string[]}>(path + '/' + collection + '/' + result.asset_id + version, options);
      if (source.knowledge_version_id !== ref.knowledge_version_id || source.project_id !== project || source.id !== ref.asset_id) throw new Error('来源版本失配');
      if (serial === sequence.current) setSelected({ ref: result, title: source.title, sourceNodes: source.graph_refs ?? [], files: source.document_refs ?? [] });
    } catch (error) { if (serial === sequence.current) failed(error); }
  }
  async function openNode(id: string) {
    if (!selected) return;
    const serial = ++sequence.current;
    const version = selected.ref.knowledge_version_id;
    setNode(null);
    try {
      const query = new URLSearchParams({knowledge_version_id: version, focus_node_id: id});
      const graph = await api<{project_id: string; knowledge_version_id: string; nodes: GraphNode[]}>(
        `/api/v1/projects/${project}/graph?${query}`, {headers: {'X-Expected-Actor': actor}});
      const target = graph.nodes.find(item => item.id === id);
      if (graph.project_id !== project || graph.knowledge_version_id !== version || !target) {
        throw new Error('图谱节点与引用版本不匹配');
      }
      if (serial === sequence.current) setNode(target);
    } catch (error) { if (serial === sequence.current) failed(error); }
  }
  async function openFile(id: string) {
    if (!selected) return;
    const serial = ++sequence.current;
    setDownload(null);
    try {
      const collection = selected.ref.asset_kind === 'material' ? 'materials' : 'papers';
      const path = `/api/v1/projects/${project}/${collection}/${selected.ref.asset_id}/file-access`;
      const query = new URLSearchParams({ knowledge_version_id: selected.ref.knowledge_version_id, document_asset_id: id });
      const value = await api<{filename: string; download_url: string}>(path + '?' + query, {headers:{'X-Expected-Actor':actor}});
      if (serial === sequence.current) setDownload(value);
    } catch (error) { if (serial === sequence.current) failed(error); }
  }
  const omissions = new Map<string, Map<string, { ref: Evidence; reason: string }>>();
  for (const review of reviews) {
    if (review.content_revision !== chapterRevision) continue;
    for (const issue of review.issues) {
      if (issue.source_revision !== chapterRevision) continue;
      for (const ref of issue.omitted_evidence ?? []) {
        if (ref.project_id !== project || ref.knowledge_version_id !== review.knowledge_version_id) continue;
        const key = JSON.stringify([ref.asset_kind, ref.asset_id]);
        const entry = omissions.get(key) ?? new Map<string, { ref: Evidence; reason: string }>();
        entry.set(JSON.stringify([review.id, issue.id, ref.id]), {ref, reason: issue.description});
        omissions.set(key, entry);
      }
    }
  }
  const grouped = citationFormat === 'paper_passage';
  const groups = grouped ? referenceGroups(references) : [];
  // Saved paper/passage diagnostics come from the Markdown-aware validation on the revision.
  const markers = grouped ? [] : Array.from(markdown.matchAll(/\[(\d+)\]/g), match => Number(match[1]));
  const unknown = [...new Set(markers)].filter(number => number < 1 || number > references.length);
  const passageIndex = new Map<string, {ref:Evidence; marker:string; paper:number}>();
  groups.forEach((passages, paper) => passages.forEach((ref, index) => {
    passageIndex.set(ref.id, {ref, marker:`[${paper + 1} p${index + 1}]`, paper:paper + 1});
  }));
  function manuscriptText(text: string, occurrences: CitationOccurrence[]) {
    const parts = [];
    let cursor = 0;
    for (const item of occurrences) {
      const token = text.slice(item.start, item.end);
      if (!Number.isInteger(item.start) || !Number.isInteger(item.end) || item.start < cursor ||
          item.end > text.length || !/^\[\d+\]$/.test(token) || !item.evidence_ids.length ||
          item.evidence_ids.some(id => `[${passageIndex.get(id)?.paper}]` !== token)) continue;
      parts.push(text.slice(cursor, item.start));
      parts.push(<button type="button" className="review-citation-marker" key={item.start}
        aria-label={`查看正文此处引用 ${token}`} onClick={event => {
          markerButton.current = event.currentTarget;
          ++sequence.current;
          setSelected(null); setDownload(null); setNode(null);
          setOccurrence(item);
          if (item.evidence_ids.length === 1) void open(passageIndex.get(item.evidence_ids[0])!.ref);
        }}>{token}</button>);
      cursor = item.end;
    }
    parts.push(text.slice(cursor));
    return parts;
  }
  return <>
    {manuscript && <pre style={{whiteSpace:'pre-wrap'}} aria-label="已保存的终稿正文">
      {grouped && manuscript.occurrences ? manuscriptText(manuscript.text, manuscript.occurrences) : manuscript.text}</pre>}
    <section aria-label={label}>
    <h4>{label}</h4>
    {chapterRevision && <p>章节知识版本 {chapterVersion ?? "尚未绑定"}</p>}
    {unknown.length > 0 && <p role="status">正文中的 {unknown.map(number => '[' + number + ']').join('、')} 没有对应的已登记证据。</p>}
    {occurrence && occurrence.evidence_ids.length > 1 && <aside aria-label="此处引用的片段" ref={passagePanel} tabIndex={-1}>
      <h5>此处引用的片段</h5>
      {occurrence.evidence_ids.map(id => {
        const entry = passageIndex.get(id);
        return entry && <button key={id} onClick={() => void open(entry.ref)}>{entry.marker} 查看此处原文</button>;
      })}
      <button onClick={() => { ++sequence.current; setSelected(null); setOccurrence(null); markerButton.current?.focus(); }}>关闭此处片段</button>
    </aside>}
    {references.length === 0 ? <p>{label === '章节引用' ? '本章尚无已登记的项目引用。' : '当前修订没有已登记的定位。'}</p>
      : grouped ? groups.map((passages, sourceIndex) => {
        const number = sourceIndex + 1;
        const title = `[${number}] ${passages[0].asset_kind === 'material' ? '资料' : '论文'}`;
        return <div key={title} role="group" aria-label={title}>
          <strong>{title}</strong>
          {passages.map((ref, passageIndex) => {
            const marker = `[${number} p${passageIndex + 1}]`;
            return <button key={ref.id} aria-label={`查看${label} ${marker}`} onClick={() => { markerButton.current = null; setOccurrence(null); void open(ref); }}>{marker} 查看原文</button>;
          })}
        </div>;
      }) : references.map((ref, index) =>
        <button key={ref.id} aria-label={`查看${label} [${index + 1}]`} onClick={() => void open(ref)}>[{index + 1}] 查看原文</button>)}
    {chapterRevision && !historical && <aside aria-label="未引用的重要知识资产">
      <h5>未引用的重要知识资产</h5>
      {omissions.size === 0 && <p>{selfReviewIncomplete(reviews, chapterRevision)
        ? '自审未完成，尚无法判断是否有遗漏资产。'
        : '当前修订的审查没有指出可定位的遗漏资产。'}</p>}
      {Array.from(omissions, ([key, findings]) => <div key={key}>
        {Array.from(findings, ([id, {ref, reason}]) => <div key={id}>
          <p>{reason}</p>
          <p>审查知识版本 {ref.knowledge_version_id}</p>
          <button onClick={() => void open(ref)}>查看遗漏{ref.asset_kind === 'material' ? '资料' : '论文'}原文</button>
        </div>)}
      </div>)}
    </aside>}
    {selected && <aside aria-label={label+"原文"} ref={originalPanel} tabIndex={-1}>
      <h5>{selected.title}</h5>
      <p>证据版本 {selected.ref.knowledge_version_id}</p>
      <p>{selected.ref.text_source_kind === 'abstract_fallback' ? '摘要证据' : '正文证据'} · {selected.ref.resolution.integrity === 'verified' ? '定位已核验' : '尚未核验定位'}</p>
      {selected.ref.source_pages?.length ? <p>PDF 原页 {selected.ref.source_pages.join('、')}</p> : null}
      {selected.ref.source_slides?.length ? <p>原幻灯片 {selected.ref.source_slides.join('、')}</p> : null}
      {selected.ref.locator?.start_offset != null && <p>字符范围 {selected.ref.locator.start_offset}–{selected.ref.locator.end_offset}</p>}
      {selected.ref.excerpt && <blockquote style={{whiteSpace:'pre-wrap'}}>{selected.ref.excerpt}</blockquote>}
      {<>
        {selected.ref.endpoint_mentions?.map(mention => <div key={mention.endpoint + mention.mention_id}>
          <p>{mention.quote} · 原文位置 {mention.start_offset}–{mention.end_offset}</p>
          <button onClick={() => void openNode(mention.entity_id)}>查看关联节点 {mention.quote}</button>
        </div>)}
        {selected.sourceNodes.map(id => <button key={id} onClick={() => void openNode(id)}>查看来源资产节点 {id}</button>)}
        {node && <p aria-label="原版节点摘要">{node.label} · {node.kind}</p>}
      </>}
      {selected.files.map(id => <button key={id} onClick={() => void openFile(id)}>读取{label}原版文件</button>)}
      {download && <a href={download.download_url} download={download.filename}>下载{label}原版文件</a>}
      <button onClick={() => { sequence.current++; setSelected(null); markerButton.current?.focus(); }}>关闭{label}</button>
    </aside>}
  </section></>;
}
