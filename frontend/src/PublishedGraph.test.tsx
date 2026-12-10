import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { PublishedGraph } from './PublishedGraph';

test('graph pagination preserves original version, merges unique edges and opens supporting evidence',async()=>{
 const nodes=[{id:'n1',label:'First',kind:'topic',evidence_ids:[]},{id:'n2',label:'Second',kind:'topic',evidence_ids:[]}];
 const edge={id:'e1',source:'n1',target:'n2',label:'supports',evidence_ids:['source1']};
 const envelope=vi.fn(async(url:string)=>({data:{project_id:'p',knowledge_version_id:'v1',nodes,edges:url.includes('cursor=')?[edge,{...edge,id:'e2',label:'compares',evidence_ids:['source2']}]:[edge]},meta:{next_cursor:url.includes('cursor=')?null:'next+page',has_more:!url.includes('cursor=')}}));
 const evidence=vi.fn(),failed=vi.fn();
 render(<PublishedGraph project="p" version="v1" focus="n1" actor="a" envelope={envelope as never} evidence={evidence} failed={failed}/>);
 fireEvent.click(await screen.findByRole('button',{name:'加载更多关系'}));
 await waitFor(()=>expect(screen.queryByRole('button',{name:'加载更多关系'})).not.toBeInTheDocument());
 expect(screen.getAllByRole('listitem')).toHaveLength(2);
 expect(envelope.mock.calls[1][0]).toContain('knowledge_version_id=v1&focus_node_id=n1&cursor=next%2Bpage');
 fireEvent.click(screen.getAllByRole('button',{name:'关系依据 1'})[1]);
 expect(evidence).toHaveBeenCalledWith('source2');
 expect(failed).not.toHaveBeenCalled();
});

test('partial graph warns about missing items even when the focused node has no edges',async()=>{
 const envelope=vi.fn(async()=>({data:{project_id:'p',knowledge_version_id:'v',nodes:[],edges:[],quality:{status:'partial',affected_chunks:2,legacy_chunks:0,accepted_entities:3,accepted_claims:1,rejected_entities:1,rejected_claims:2}},meta:{next_cursor:null,has_more:false}}));
 render(<PublishedGraph project="p" version="v" focus="n" actor="a" envelope={envelope as never} evidence={vi.fn()} failed={vi.fn()}/>);
 expect(await screen.findByRole('status')).toHaveTextContent('图谱部分完成');
 expect(screen.getByRole('status')).toHaveTextContent('拒绝 1 个实体和 2 条关系');
 expect(screen.getByRole('status')).toHaveTextContent('关联检索可能遗漏');
 expect(screen.getByText('此节点没有已保存的关联边，不代表原文不存在相关信息。')).toBeInTheDocument();
});


test('relation displays its own endpoint locations and model asserted identity',async()=>{
 const mentions=[{endpoint:'source',entity_id:'a',mention_id:'m1',identity_status:'model_asserted_local',quote:'RAG',start_offset:0,end_offset:3},{endpoint:'target',entity_id:'b',mention_id:'m2',identity_status:'model_asserted_local',quote:'RAG',start_offset:11,end_offset:14}];
 const envelope=vi.fn(async()=>({data:{project_id:'p',knowledge_version_id:'v',nodes:[{id:'a',label:'RAG',kind:'concept',evidence_ids:[]},{id:'b',label:'RAG',kind:'concept',evidence_ids:[]}],edges:[{id:'e',source:'a',target:'b',label:'related_to',evidence_ids:['proof'],endpoint_mentions:mentions}]},meta:{next_cursor:null,has_more:false}}));
 const evidence=vi.fn();render(<PublishedGraph project="p" version="v" focus="a" actor="actor" envelope={envelope as never} evidence={evidence} failed={vi.fn()}/>);
 const locations=await screen.findAllByText(/关联实体原文/);
 expect(locations[0]).toHaveTextContent('0–3');
 expect(locations[1]).toHaveTextContent('11–14');
 expect(locations[1]).toHaveTextContent('身份关联由模型提出');
 expect(screen.getByRole('listitem')).not.toHaveTextContent(/→|起点|终点/);
 fireEvent.click(screen.getByRole('button',{name:'关系依据 1'}));expect(evidence).toHaveBeenCalledWith('proof');
});

test('ordinary associations retain both fragment links while qualified directed assertions keep their roles', async () => {
  const nodes = ['instrument', 'signal'].map(label => ({id: label, label, kind: 'concept', evidence_ids: []}));
  const ordinary = {
    id: 'a', source: 'instrument', target: 'signal', label: 'related_to', direction: 'undirected',
    sealed_edge_ids: ['a', 'b'], evidence_ids: ['fragment-support-a', 'fragment-support-b']
  };
  const directed = {
    id: 'd', source: 'signal', target: 'instrument', label: 'related_to', direction: 'directed',
    scientific_assertion: {
      predicate: 'achieves', assertion_mode: 'necessary_only', attributed_to: 'Adorf',
      negative: false, condition: 'only under ideal conditions'
    },
    evidence_ids: ['qualified-proof']
  };
  const negative = {
    ...directed, id: 'n', scientific_assertion: {
      predicate: 'estimates', assertion_mode: 'asserted', attributed_to: null, negative: true, condition: null
    }, evidence_ids: ['negative-proof']
  };
  const envelope=vi.fn(async()=>({
    data:{project_id:'p',knowledge_version_id:'v1',nodes,edges:[ordinary,directed,negative]},
    meta:{next_cursor:null,has_more:false}
  }));
  const evidence = vi.fn();
  render(<PublishedGraph project="p" version="v1" focus="instrument" actor="reader" envelope={envelope as never} evidence={evidence} failed={vi.fn()}/>);
  const [association, required, denied] = await screen.findAllByRole('listitem');
  expect(association).toHaveTextContent('instrument 与 signal 相关');
  expect(association).not.toHaveTextContent(/→|起点|终点/);
  expect(association).toHaveTextContent('同一处原文，合并显示 2 条关联记录');
  fireEvent.click(within(association).getByRole('button', {name:'查看片段来源 1'}));
  fireEvent.click(within(association).getByRole('button', {name:'查看片段来源 2'}));
  expect(evidence.mock.calls).toEqual([['fragment-support-a'], ['fragment-support-b']]);
  expect(required).toHaveTextContent('据 Adorf 报告');
  expect(required).toHaveTextContent('仅给出必要条件');
  expect(required).toHaveTextContent('signal → 达到 → instrument');
  expect(required).toHaveTextContent('only under ideal conditions');
  expect(denied).toHaveTextContent('signal → 不估计 → instrument');
});

test.each([['paper','论文'],['material','资料']] as const)(
  'version overview can reach disconnected associations and restore the %s focus', async(kind,label)=>{
  const nodes = [{id:'asset',label:'Planet',kind,evidence_ids:[]}];
  const envelope = vi.fn(async (url: string) => ({
    data:{project_id:'p',knowledge_version_id:'v',nodes,edges:[]},
    meta:{next_cursor:null,has_more:false}
  }));
  render(<PublishedGraph project="p" version="v" focus="asset" focusKind={kind} actor="a" envelope={envelope as never} evidence={vi.fn()} failed={vi.fn()}/>);
  await screen.findByText('此节点没有已保存的关联边，不代表原文不存在相关信息。');
  fireEvent.click(screen.getByRole('button',{name:'查看本版全部关系'}));
  await screen.findByText('此版本没有已保存的关系。');
  expect(envelope.mock.calls[1][0]).toBe('/api/v1/projects/p/graph?knowledge_version_id=v');
  fireEvent.click(screen.getByRole('button',{name:`返回${label}节点`}));
  await screen.findByText('此节点没有已保存的关联边，不代表原文不存在相关信息。');
  expect(envelope.mock.calls[2][0]).toBe('/api/v1/projects/p/graph?knowledge_version_id=v&focus_node_id=asset');
});
