import { fireEvent, render, screen, within } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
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
