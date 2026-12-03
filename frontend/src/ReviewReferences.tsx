import { useEffect, useRef, useState } from 'react';
import type { Evidence } from './researchStream';

export type ChapterReviewRecord = {
  id: string; content_revision: string; knowledge_version_id?: string;
  issues: {id: string; source_revision: string; description: string; omitted_evidence?: Evidence[]}[];
};
type Props = {
  chapterRevision?: string; reviews?: ChapterReviewRecord[];
  project: string; actor: string; references: Evidence[]; markdown: string;
  api: <T>(url: string, init?: RequestInit) => Promise<T>;
  failed: (reason: unknown) => void;
};

export function ReviewReferences({ project, actor, references, markdown, api, failed, chapterRevision, reviews = [] }: Props) {
  type Resolved = Evidence & { asset_kind: string; resolution: { integrity: string } };
  const [selected, setSelected] = useState<{ ref: Resolved; title: string; files: string[] } | null>(null);
  const [download, setDownload] = useState<{filename:string; download_url:string} | null>(null);
  const sequence = useRef(0);
  useEffect(() => () => { sequence.current++; }, []);
  async function open(ref: Evidence) {
    const serial = ++sequence.current;
    setSelected(null); setDownload(null);
    const path = '/api/v1/projects/' + project;
    const version = '?knowledge_version_id=' + encodeURIComponent(ref.knowledge_version_id);
    const options = { headers: { 'X-Expected-Actor': actor } };
    try {
      const result = await api<Resolved>(path + '/evidence/' + ref.id + version, options);
      if (result.project_id !== project || result.knowledge_version_id !== ref.knowledge_version_id ||
          result.id !== ref.id || result.asset_id !== ref.asset_id) throw new Error('引用定位失配');
      const collection = result.asset_kind === 'material' ? 'materials' : 'papers';
      const source = await api<{title: string; knowledge_version_id: string; id: string; project_id: string; document_refs?: string[]}>(path + '/' + collection + '/' + result.asset_id + version, options);
      if (source.knowledge_version_id !== ref.knowledge_version_id || source.project_id !== project || source.id !== ref.asset_id) throw new Error('来源版本失配');
      if (serial === sequence.current) setSelected({ ref: result, title: source.title, files: result.asset_kind === 'paper' ? source.document_refs ?? [] : [] });
    } catch (error) { if (serial === sequence.current) failed(error); }
  }
  async function openFile(id: string) {
    if (!selected) return;
    const serial = ++sequence.current;
    setDownload(null);
    try {
      const path = `/api/v1/projects/${project}/papers/${selected.ref.asset_id}/file-access`;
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
  const markers = new Set(Array.from(markdown.matchAll(/\[(\d+)\]/g), match => Number(match[1])));
  const unknown = [...markers].filter(number => number < 1 || number > references.length);
  return <section aria-label="章节引用">
    <h4>章节引用</h4>
    {unknown.length > 0 && <p role="status">正文中的 {unknown.map(number => '[' + number + ']').join('、')} 没有对应的已登记证据。</p>}
    {references.length === 0 ? <p>本章尚无已登记的项目引用。</p> : references.map((ref, index) =>
      <button key={ref.id} aria-label={`查看章节引用 [${index + 1}]`} onClick={() => void open(ref)}>[{index + 1}] 查看原文</button>)}
    {chapterRevision && <aside aria-label="未引用的重要知识资产">
      <h5>未引用的重要知识资产</h5>
      {omissions.size === 0 && <p>当前修订的审查没有指出可定位的遗漏资产。</p>}
      {Array.from(omissions, ([key, findings]) => <div key={key}>
        {Array.from(findings, ([id, {ref, reason}]) => <div key={id}>
          <p>{reason}</p>
          <p>审查知识版本 {ref.knowledge_version_id}</p>
          <button onClick={() => void open(ref)}>查看遗漏{ref.asset_kind === 'material' ? '资料' : '论文'}原文</button>
        </div>)}
      </div>)}
    </aside>}
    {selected && <aside aria-label="章节引用原文">
      <h5>{selected.title}</h5>
      <p>证据版本 {selected.ref.knowledge_version_id}</p>
      <p>{selected.ref.text_source_kind === 'abstract_fallback' ? '摘要证据' : '正文证据'} · {selected.ref.resolution.integrity === 'verified' ? '定位已核验' : '尚未核验定位'}</p>
      {selected.ref.locator?.start_offset != null && <p>字符范围 {selected.ref.locator.start_offset}–{selected.ref.locator.end_offset}</p>}
      {selected.ref.excerpt && <blockquote style={{whiteSpace:'pre-wrap'}}>{selected.ref.excerpt}</blockquote>}
      {selected.files.map(id => <button key={id} onClick={() => void openFile(id)}>读取章节引用原版文件</button>)}
      {download && <a href={download.download_url} download={download.filename}>下载章节引用原版文件</a>}
      <button onClick={() => { sequence.current++; setSelected(null); }}>关闭章节引用</button>
    </aside>}
  </section>;
}
