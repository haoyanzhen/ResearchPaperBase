import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { HistoricalChapterSidebar } from './ReviewRuns';
import { ReviewReferences } from './ReviewReferences';

test('current omissions follow saved assessment and open the original version', async () => {
  const ref = {id:'e', asset_kind:'paper', asset_id:'a', project_id:'p', knowledge_version_id:'v2',
    text_source_kind:'full_text', locator:null};
  const issue = {id:'i', source_revision:'r', description:'遗漏太阳观测结果', omitted_evidence:[ref]};
  const record = {id:'review', content_revision:'r', knowledge_version_id:'v2', issues:[issue]};
  const api = vi.fn().mockResolvedValueOnce({...ref, resolution:{integrity:'verified'}})
    .mockResolvedValueOnce({id:'a', project_id:'p', knowledge_version_id:'v2', title:'太阳观测'});
  const props = {project:'p', actor:'u', api, failed:vi.fn(), markdown:'未保存的 [1]', references:[ref]};
  const {rerender} = render(<ReviewReferences {...props} chapterRevision="r" reviews={[
    record, record, {...record, content_revision:'old'},
    {...record, knowledge_version_id:'wrong'}]}/>);
  const side = within(screen.getByRole('complementary', {name:'未引用的重要知识资产'}));
  expect(side.getAllByText(issue.description)).toHaveLength(1);
  fireEvent.click(side.getByRole('button'));
  expect(await screen.findByText('太阳观测')).toBeInTheDocument();
  expect(api.mock.calls.map(call=>call[0])).toEqual([
    '/api/v1/projects/p/evidence/e?knowledge_version_id=v2',
    '/api/v1/projects/p/papers/a?knowledge_version_id=v2',
  ]);
  rerender(<ReviewReferences {...props} chapterRevision="new-r" reviews={[record]}/>);
  expect(side.queryByRole('button')).toBeNull();
  expect(side.getByText(/没有指出可定位/)).toBeInTheDocument();
});

test('each finding opens its own evidence even for the same asset', async () => {
  const ref = {id:'e1', asset_kind:'material', asset_id:'a', project_id:'p', knowledge_version_id:'v',
    text_source_kind:'full_text', locator:null};
  const issues = ['第一处遗漏','第二处遗漏'].map((description, i)=>({
    id:String(i), source_revision:'saved', description, omitted_evidence:[{...ref,id:'e'+(i+1)}],
  }));
  const api = vi.fn().mockResolvedValueOnce({...ref, id:'e2', resolution:{integrity:'verified'}})
    .mockResolvedValueOnce({id:'a', project_id:'p', knowledge_version_id:'v', title:'资料原文'});
  render(<ReviewReferences project="p" actor="u" api={api} failed={vi.fn()} references={[]}
    markdown="" chapterRevision="saved" reviews={[{id:'review', content_revision:'saved', knowledge_version_id:'v', issues}]}/>);
  fireEvent.click(screen.getAllByRole('button', {name:'查看遗漏资料原文'})[1]);
  expect(await screen.findByText('资料原文')).toBeInTheDocument();
  expect(api.mock.calls.map(call=>call[0])).toEqual([
    '/api/v1/projects/p/evidence/e2?knowledge_version_id=v', '/api/v1/projects/p/materials/a?knowledge_version_id=v',
  ]);
});

test.each(['valid', 'wrong-version', 'missing', 'wrong-project', 'denied'])('chapter node navigation checks the original identity (%s)', async (scenario) => {
  const ref = {id:'e', project_id:'p', knowledge_version_id:'v1', asset_id:'a', text_source_kind:'full_text', locator:null};
  const api = vi.fn().mockResolvedValueOnce({...ref, resolution:{integrity:'verified'}, excerpt:'原文段落', endpoint_mentions:[
    {endpoint:'target', entity_id:'n', mention_id:'m', quote:'月球', start_offset:5, end_offset:7},
  ]}).mockResolvedValueOnce({id:'a', project_id:'p', knowledge_version_id:'v1', title:'来源'});
  if (scenario === 'denied') api.mockRejectedValueOnce(new Error('无权读取'));
  else api.mockResolvedValueOnce({project_id:scenario === 'wrong-project' ? 'other' : 'p', knowledge_version_id:scenario === 'wrong-version' ? 'v2' : 'v1',
    nodes: scenario === 'missing' ? [] : [{id:'n', label:'月球表面', kind:'concept'}]});
  const failed = vi.fn();
  render(<ReviewReferences project="p" actor="u" api={api} failed={failed} references={[ref]}
    markdown="[1]" chapterVersion="v1" chapterRevision="r"/>);
  expect(screen.getByText('章节知识版本 v1')).toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', {name:'查看章节引用 [1]'}));
  fireEvent.click(await screen.findByRole('button', {name:'查看关联节点 月球'}));
  expect(api.mock.calls[2]).toEqual(['/api/v1/projects/p/graph?knowledge_version_id=v1&focus_node_id=n', {headers:{'X-Expected-Actor':'u'}}]);
  if (scenario === 'valid') expect(await screen.findByLabelText('原版节点摘要')).toHaveTextContent('月球表面');
  else {
    await vi.waitFor(() => expect(failed).toHaveBeenCalledOnce());
    expect(screen.queryByLabelText('原版节点摘要')).toBeNull();
  }
  expect(screen.getByText('原文段落')).toBeInTheDocument();
  expect(screen.getByText(/原文位置 5–7/)).toBeInTheDocument();
});

test.each([['close', 'success'], ['close', 'denial'], ['switch', 'success'], ['switch', 'denial']])('%s discards a late graph %s', async (action, outcome) => {
  const ref = {id:'e', project_id:'p', knowledge_version_id:'v', asset_id:'a', text_source_kind:'full_text', locator:null};
  let resolve!: (value: unknown) => void;
  let reject!: (error: Error) => void;
  const late = new Promise((done, fail) => { resolve = done; reject = fail; });
  const api = vi.fn().mockResolvedValueOnce({...ref, resolution:{integrity:'verified'}})
    .mockResolvedValueOnce({id:'a', project_id:'p', knowledge_version_id:'v', title:'原版来源', graph_refs:['n']})
    .mockReturnValueOnce(late)
    .mockResolvedValueOnce({...ref, id:'e2', resolution:{integrity:'verified'}})
    .mockResolvedValueOnce({id:'a', project_id:'p', knowledge_version_id:'v', title:'另一处引用'});
  const failed = vi.fn();
  render(<ReviewReferences project="p" actor="u" api={api} failed={failed} references={[ref, {...ref, id:"e2"}]}
    markdown="[1]" chapterVersion="v" chapterRevision="r"/>);
  fireEvent.click(screen.getByRole('button', {name:'查看章节引用 [1]'}));
  fireEvent.click(await screen.findByRole('button', {name:/查看来源资产节点/}));
  if (action === 'close') fireEvent.click(screen.getByRole('button', {name:'关闭章节引用'}));
  else {
    fireEvent.click(screen.getByRole('button', {name:'查看章节引用 [2]'}));
    await screen.findByText('另一处引用');
  }
  await act(async () => {
    if (outcome === 'success') resolve({project_id:'p', knowledge_version_id:'v', nodes:[{id:'n', label:'旧来源', kind:'paper'}]});
    else reject(new Error('旧请求拒绝'));
  });
  expect(failed).not.toHaveBeenCalled();
  expect(screen.queryByLabelText('原版节点摘要')).toBeNull();
});

test.each(['late-success', 'late-denial'])('leaving historical review discards %s', async outcome => {
  let resolve!: (value: unknown) => void;
  let reject!: (error: Error) => void;
  const pending = new Promise((ok, error) => { resolve = ok; reject = error; });
  const api = vi.fn().mockReturnValueOnce(pending);
  const failed = vi.fn();
  const props = {chapter:'c', revision:'old/A', path:'/chapters/c', project:'p', actor:'u', api, failed};
  const {rerender} = render(<HistoricalChapterSidebar key="old" {...props}/>);
  fireEvent.click(screen.getByRole('button', {name:'查看这次审查的旧稿'}));
  expect(api.mock.calls[0][0]).toBe('/chapters/c?content_revision=old%2FA');
  rerender(<HistoricalChapterSidebar {...props} revision="new" key="new"/>);
  await act(async () => {
    if (outcome === 'late-success') resolve({id:'c', revision:'old/A'});
    else reject(new Error('旧请求无权'));
  });
  expect(screen.queryByLabelText('历史稿章节侧栏')).toBeNull();
  expect(failed).not.toHaveBeenCalled();
});

test('outline material opens its original graph and requests the material file separately', async () => {
  const ref = {id:'e',asset_kind:'material',asset_id:'m',project_id:'p',knowledge_version_id:'old',
    text_source_kind:'full_text',locator:null};
  const failed=vi.fn();
  const api=vi.fn().mockResolvedValueOnce({...ref,resolution:{integrity:'verified'}})
    .mockResolvedValueOnce({id:'m',project_id:'p',knowledge_version_id:'old',title:'原版资料',graph_refs:['n'],document_refs:['d']})
    .mockResolvedValueOnce({project_id:'p',knowledge_version_id:'old',nodes:[{id:'n',label:'旧版节点',kind:'material'}]})
    .mockRejectedValueOnce(Object.assign(new Error('权限已撤销'),{status:404}));
  render(<ReviewReferences label="大纲支撑证据" project="p" actor="u" api={api} failed={failed} references={[ref]} markdown=""/>);
  fireEvent.click(screen.getByRole('button',{name:'查看大纲支撑证据 [1]'}));
  fireEvent.click(await screen.findByRole('button',{name:'查看来源资产节点 n'}));
  expect(await screen.findByLabelText('原版节点摘要')).toHaveTextContent('旧版节点');
  fireEvent.click(screen.getByRole('button',{name:'读取大纲支撑证据原版文件'}));
  await act(async()=>{});
  expect(api.mock.calls.at(-1)?.[0]).toBe('/api/v1/projects/p/materials/m/file-access?knowledge_version_id=old&document_asset_id=d');
  expect(failed).toHaveBeenCalledOnce();
  expect(screen.queryByRole('link')).toBeNull();
});

test('a completed paper citation selects only the passages used at that occurrence', async () => {
  const ref = {id:'first', asset_kind:'paper', asset_id:'a', project_id:'p',
    knowledge_version_id:'v1', text_source_kind:'full_text', locator:null};
  const other = {...ref, id:'material', asset_kind:'material'};
  const second = {...ref, id:'second', knowledge_version_id:'v2'};
  const text = '🌠 旧结果 [1] 对照 [2]；复核 [1]。';
  const firstAt = text.indexOf('[1]');
  const lastAt = text.lastIndexOf('[1]');
  const occurrences = [
    {start:firstAt, end:firstAt+3, evidence_ids:[ref.id, second.id]},
    {start:lastAt, end:lastAt+3, evidence_ids:[second.id]},
  ];
  const api = vi.fn().mockResolvedValueOnce({...second, excerpt:'另一版本原句', resolution:{integrity:'verified'}})
    .mockResolvedValueOnce({id:'a',project_id:'p',knowledge_version_id:'v2',title:'论文原版'});
  render(<ReviewReferences label="终稿引用" project="p" actor="u" references={[ref,other,second,ref]}
    citationFormat="paper_passage" manuscript={{text,occurrences}} markdown="" api={api} failed={vi.fn()}/>);
  expect(screen.getByLabelText('已保存的终稿正文').textContent).toBe(text);
  expect(within(screen.getByRole('group',{name:'[1] 论文'})).getAllByRole('button')).toHaveLength(2);
  expect(within(screen.getByRole('group',{name:'[2] 资料'})).getByText('[2 p1] 查看原文')).toBeVisible();
  const links = screen.getAllByRole('button',{name:'查看正文此处引用 [1]'});
  fireEvent.click(links[0]);
  expect(within(screen.getByLabelText('此处引用的片段')).getByText('[1 p1] 查看此处原文')).toBeVisible();
  expect(within(screen.getByLabelText('此处引用的片段')).getByText('[1 p2] 查看此处原文')).toBeVisible();
  fireEvent.click(links[1]);
  expect(screen.queryByLabelText('此处引用的片段')).toBeNull();
  expect(await screen.findByText('另一版本原句')).toBeVisible();
  expect(api.mock.calls.map(call=>call[0])).toEqual([
    '/api/v1/projects/p/evidence/second?knowledge_version_id=v2',
    '/api/v1/projects/p/papers/a?knowledge_version_id=v2',
  ]);
});

test('history uses the stored citation format of the requested revision', async () => {
  const ref = {id:'original', asset_kind:'paper', asset_id:'a', project_id:'p',
    knowledge_version_id:'v1', text_source_kind:'full_text', locator:null};
  const api = vi.fn().mockResolvedValueOnce({id:'ch',revision:'old',citation_format:'paper_passage',
    knowledge_version_id:'v1',content:{content:'历史原文 [1 p1]'},evidence:[ref]})
    .mockResolvedValueOnce({...ref,excerpt:'原版文献',resolution:{integrity:'verified'}})
    .mockResolvedValueOnce({id:'a',project_id:'p',knowledge_version_id:'v1',title:'原稿来源'});
  render(<HistoricalChapterSidebar chapter="ch" revision="old" path="/chapters/ch" project="p" actor="u" api={api} failed={vi.fn()}/>);
  fireEvent.click(screen.getByRole('button',{name:'查看这次审查的旧稿'}));
  fireEvent.click(await screen.findByLabelText('查看章节引用 [1 p1]'));
  expect(await screen.findByText('原版文献')).toBeVisible();
});

test('opening a paper refuses an evidence response for a material with the same id', async () => {
  const ref = {id:'e', asset_kind:'paper', asset_id:'same', project_id:'p', knowledge_version_id:'v1',
    text_source_kind:'full_text', locator:null};
  const failed = vi.fn();
  const api = vi.fn().mockResolvedValue({...ref,asset_kind:'material',excerpt:'其他来源',resolution:{integrity:'verified'}});
  render(<ReviewReferences citationFormat="paper_passage" project="p" actor="u" references={[ref]}
    markdown="[1 p1]" api={api} failed={failed}/>);
  fireEvent.click(screen.getByRole('button',{name:'查看章节引用 [1 p1]'}));
  await vi.waitFor(()=>expect(failed).toHaveBeenCalledOnce());
  expect(api).toHaveBeenCalledTimes(1);
  expect(screen.queryByText('其他来源')).toBeNull();
});
