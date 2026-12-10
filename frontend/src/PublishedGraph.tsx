import type { EndpointMention } from './researchStream';
import { useEffect, useRef, useState } from 'react';
type Node = {id:string;label:string;kind:string;evidence_ids:string[]};
type ScientificAssertion = {
  predicate: 'achieves' | 'estimates' | 'computed_from';
  assertion_mode: 'asserted' | 'necessary_only';
  negative: boolean;
  attributed_to: string | null;
  condition: string | null;
};
type Edge = {
  id: string;
  source: string;
  target: string;
  label: string;
  evidence_ids: string[];
  endpoint_mentions?: EndpointMention[];
  direction?: 'directed' | 'undirected';
  sealed_edge_ids?: string[];
  scientific_assertion?: ScientificAssertion;
};
type Quality = {accepted_mentions?:number;rejected_mentions?:number;status:"complete"|"partial"|"legacy";affected_chunks:number;legacy_chunks:number;accepted_entities:number;accepted_claims:number;rejected_entities:number;rejected_claims:number};
type Graph = {quality?:Quality;project_id:string;knowledge_version_id:string;nodes:Node[];edges:Edge[]};
type Page = {data:Graph;meta:{next_cursor:string|null}};
type Props = {project:string;version:string;focus:string;focusKind?:'paper'|'material';actor:string;envelope:<T>(url:string,init?:RequestInit)=>Promise<{data:T;meta:{next_cursor:string|null;has_more:boolean}}>;evidence:(id:string)=>void;failed:(e:unknown)=>void};
function GraphRelation({edge, nodes, evidence}: {edge: Edge; nodes: Node[]; evidence: Props['evidence']}) {
  const source = nodes.find(n => n.id === edge.source)?.label;
  const target = nodes.find(n => n.id === edge.target)?.label;
  const assertion = edge.scientific_assertion;
  const undirected = edge.direction === 'undirected' || (
    edge.direction === undefined && edge.label === 'related_to' && !assertion
  );
  const merged = (edge.sealed_edge_ids?.length ?? 0) > 1;
  const predicates = {achieves: '达到', estimates: '估计', computed_from: '计算依据'};
  const predicate = assertion
    ? (assertion.negative ? '不' : '') + predicates[assertion.predicate]
    : edge.label;

  return <li>
    {assertion?.attributed_to && <span>据 {assertion.attributed_to} 报告，</span>}
    {assertion?.assertion_mode === 'necessary_only' && <span>仅给出必要条件 · </span>}
    {undirected
      ? <span>{source} 与 {target} 相关</span>
      : <span>{source} → {predicate} → {target}</span>}
    {assertion?.condition && <p>原文条件：{assertion.condition}</p>}
    {edge.endpoint_mentions?.map(m => <p key={m.endpoint + ':' + m.mention_id}>
      {undirected ? '关联实体' : m.endpoint === 'source' ? '起点' : '终点'}原文：{m.quote}（{m.start_offset}–{m.end_offset}）；身份关联由模型提出。
    </p>)}
    {merged && <p>同一处原文，合并显示 {edge.sealed_edge_ids?.length} 条关联记录。</p>}
    {edge.evidence_ids.map((id, i) => <button key={id} onClick={() => evidence(id)}>
      {merged ? '查看片段来源' : '关系依据'} {i + 1}
    </button>)}
  </li>;
}

export function PublishedGraph({project, version, focus, focusKind = 'paper', actor, envelope, evidence, failed}: Props) {
  const [node, setNode] = useState<string | null>(focus);
  const [value, setValue] = useState<Graph | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const epoch = useRef(0);
  const params = new URLSearchParams({knowledge_version_id: version});
  if (node !== null) params.set('focus_node_id', node);
  const root = `/api/v1/projects/${project}/graph?${params}`;

  async function read(next: string | null = null) {
    const generation = ++epoch.current;
    setBusy(true);
    try {
      const url = root + (next ? '&cursor=' + encodeURIComponent(next) : '');
      const result: Page = await envelope<Graph>(url, {headers: {'X-Expected-Actor': actor}});
      if (generation !== epoch.current) return;
      if (result.data.project_id !== project || result.data.knowledge_version_id !== version) {
        throw new Error('图谱版本不匹配');
      }
      setValue(old => !next || !old ? result.data : {
        ...result.data,
        nodes: [...new Map([...old.nodes, ...result.data.nodes].map(n => [n.id, n])).values()],
        edges: [...new Map([...old.edges, ...result.data.edges].map(e => [e.id, e])).values()]
      });
      setCursor(result.meta.next_cursor);
    } catch (error) {
      if (generation === epoch.current) failed(error);
    } finally {
      if (generation === epoch.current) setBusy(false);
    }
  }

  useEffect(() => {
    setValue(null);
    setCursor(null);
    void read();
    return () => { epoch.current++; };
  }, [root, actor]);

  const quality = value?.quality;
  return <section aria-label="原版本图谱">
    <h5>原版本图谱</h5>
    <p>版本：{version}；仅展示已发布关系，不代表论断已获支持。</p>
    {quality?.status === 'partial' && <p role="status">图谱部分完成：{quality.affected_chunks} 个片段存在缺失，拒绝 {quality.rejected_entities} 个实体和 {quality.rejected_claims} 条关系。原文及向量仍可检索；图谱未显示不代表原文未提及，关联检索可能遗漏。</p>}
    {!!quality?.rejected_mentions && <p>另有 {quality.rejected_mentions} 处实体出现位置未通过校验。</p>}
    {!!quality?.legacy_chunks && <p>部分旧片段未记录逐项校验统计。</p>}
    {node !== null
      ? <button disabled={busy} onClick={() => setNode(null)}>查看本版全部关系</button>
      : <button disabled={busy} onClick={() => setNode(focus)}>返回{focusKind === 'material' ? '资料' : '论文'}节点</button>}
    {value?.nodes.map(n => <button key={n.id} onClick={() => setNode(n.id)} disabled={busy || node === n.id}>
      {n.label}（{n.kind}）
    </button>)}
    <ul>{value?.edges.map(edge => <GraphRelation key={edge.id} edge={edge} nodes={value.nodes} evidence={evidence}/>)}</ul>
    {value && !value.edges.length && <p>{node === null ? '此版本没有已保存的关系。' : '此节点没有已保存的关联边，不代表原文不存在相关信息。'}</p>}
    {cursor && <button disabled={busy} onClick={() => void read(cursor)}>加载更多关系</button>}
    <button disabled={busy} onClick={() => void read()}>重新读取原版图谱</button>
  </section>;
}
