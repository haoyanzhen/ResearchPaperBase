import { useEffect, useRef, useState } from 'react';
import type { Evidence } from './researchStream';

type Props = {
  project: string; actor: string; references: Evidence[]; markdown: string;
  api: <T>(url: string, init?: RequestInit) => Promise<T>;
  failed: (reason: unknown) => void;
};

export function ReviewReferences({ project, actor, references, markdown, api, failed }: Props) {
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
  const markers = new Set(Array.from(markdown.matchAll(/\[(\d+)\]/g), match => Number(match[1])));
  const unknown = [...markers].filter(number => number < 1 || number > references.length);
  return <section aria-label="章节引用">
    <h4>章节引用</h4>
    {unknown.length > 0 && <p role="status">正文中的 {unknown.map(number => '[' + number + ']').join('、')} 没有对应的已登记证据。</p>}
    {references.length === 0 ? <p>本章尚无已登记的项目引用。</p> : references.map((ref, index) =>
      <button key={ref.id} aria-label={`查看章节引用 [${index + 1}]`} onClick={() => void open(ref)}>[{index + 1}] 查看原文</button>)}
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
