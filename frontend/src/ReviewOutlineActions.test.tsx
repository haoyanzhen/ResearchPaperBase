import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { expect, test, vi } from 'vitest';
import { ReviewOutlineActions } from './ReviewOutlineActions';

const model = {source: 'user', config_id: 'research', model_id: 'writer'};
const chapters = [
  {id: 'intro', title: '引言', type: '背景', order: 0, required: true, key_points: ['问题界定']},
  {id: 'methods', title: '方法', type: '方法', order: 1, required: false, key_points: ['纳入标准']},
];
const outline = {
  id: 'outline', revision: 'outline-r7', title: '恒星综述', abstract_prompt: '列明观测限制',
  chapters, confirmed_revision: 'outline-r7',
};
const preview = {
  confirmation_token: 'preview-r7',
  risks: [{id: 'impact', message: '确认具体影响'}],
  affected_items: [{
    kind: 'confirmation_invalidation', object: {type: 'review_chapter', id: 'methods', revision: 'ch-r2'},
    confirmation_revision: 'ch-r2', reason: '方法章节须重新确认',
  }],
  retained_items: [{kind: 'object', object: {type: 'review_final', id: 'final', revision: 'f1'}, reason: '保留人工终稿'}],
  blocked_reasons: [] as string[],
};

function mount({disabled = false, selectedModel = JSON.stringify(model), blocked = false} = {}) {
  const request = vi.fn(async (suffix: string, _body: unknown, _method?: 'POST' | 'PATCH') => {
    return suffix.endsWith('action-preview') ? {
      ...preview, blocked_reasons: blocked ? ['OUTLINE_WRITE_CONFLICT'] : [],
    } : {};
  });
  const refresh = vi.fn(async () => {});
  const onEditing = vi.fn();
  const perform = (run: () => Promise<void>) => { void run(); };
  const props = {outline, model: selectedModel, disabled, request, refresh, perform, onEditing};
  const view = render(<ReviewOutlineActions {...props}/>);
  return {request, refresh, onEditing, setModel:(model:string)=>view.rerender(<ReviewOutlineActions {...props} model={model}/>), setRevision: (revision: string) =>
    view.rerender(<ReviewOutlineActions {...props} outline={{...outline, revision}}/>)};
}

test('独立审查仅为当前大纲修订提交审查，沿用所选模型', async () => {
  const {request, refresh} = mount();
  fireEvent.click(screen.getByRole('button', {name: '独立审查大纲'}));
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(request).toHaveBeenCalledTimes(1);
  const [route, body] = request.mock.calls[0];
  expect(route).toBe('/review');
  expect(body).toMatchObject({expected_revision: 'outline-r7', model_selection: model});
  expect(body).not.toHaveProperty('confirmation_token');
});

test('整纲再生成先显示具体影响，逐项确认后才提交绑定的参数', async () => {
  const {request, refresh} = mount();
  fireEvent.click(screen.getByRole('button', {name: '重新生成整份大纲'}));
  const submit = await screen.findByRole('button', {name: '确认重新生成整纲'});
  expect(submit).toBeDisabled();
  expect(screen.getByText(/方法章节须重新确认/)).toBeVisible();
  expect(screen.getByText(/保留人工终稿/)).toBeVisible();
  expect(request).toHaveBeenCalledTimes(1);
  expect(request.mock.calls[0][1]).toMatchObject({
    action: 'generate', expected_revision: 'outline-r7', proposed_changes: {model_selection: model},
  });
  fireEvent.click(screen.getByRole('checkbox', {name: /确认具体影响/}));
  fireEvent.click(submit);
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  const [route, body] = request.mock.calls[1];
  expect(route).toBe('/generate');
  expect(body).toMatchObject({model_selection: model, expected_revision: 'outline-r7',
    confirmation_token: 'preview-r7', acknowledged_risk_ids: ['impact']});
});

test('存在服务端阻断时不能授权整纲替换，即使已勾选风险', async () => {
  const {request, refresh} = mount({blocked: true});
  fireEvent.click(screen.getByRole('button', {name: '重新生成整份大纲'}));
  const submit = await screen.findByRole('button', {name: '确认重新生成整纲'});
  fireEvent.click(screen.getByRole('checkbox', {name: /确认具体影响/}));
  expect(submit).toBeDisabled();
  fireEvent.click(submit);
  expect(request).toHaveBeenCalledTimes(1);
  expect(refresh).not.toHaveBeenCalled();
});

test('局部修改、排序、新增和移除通过预览，提交保持已有章节身份', async () => {
  const {request, refresh} = mount();
  fireEvent.click(screen.getByRole('button', {name: '编辑大纲'}));
  const second = within(screen.getByRole('group', {name: '第 2 章'}));
  fireEvent.change(second.getByRole('textbox', {name: '章节标题'}), {target: {value: '光谱方法'}});
  fireEvent.change(second.getByRole('textbox', {name: '章节类型'}), {target: {value: '仪器'}});
  fireEvent.change(second.getByRole('textbox', {name: /章节要点/}), {target: {value: '光谱\n红移'}});
  fireEvent.click(second.getByRole('checkbox', {name: '必需章节'}));
  fireEvent.click(second.getByRole('button', {name: '上移'}));
  expect(within(screen.getByRole('group', {name: '第 1 章'})).getByLabelText('章节标题')).toHaveValue('光谱方法');
  fireEvent.click(screen.getByRole('button', {name: '新增章节'}));
  const third = within(screen.getByRole('group', {name: '第 3 章'}));
  expect(screen.getByRole('button', {name: '预览大纲修改影响'})).toBeDisabled();
  fireEvent.change(third.getByLabelText('章节标题'), {target: {value: '限制'}});
  fireEvent.change(third.getByLabelText('章节类型'), {target: {value: '结论'}});
  fireEvent.change(third.getByRole('textbox', {name: /章节要点/}), {target: {value: '不确定性'}});
  fireEvent.click(within(screen.getByRole('group', {name: '第 2 章'})).getByRole('button', {name: '移除本章'}));
  fireEvent.click(screen.getByRole('button', {name: '预览大纲修改影响'}));
  const submit = await screen.findByRole('button', {name: '确认保存大纲'});
  expect(submit).toBeDisabled();
  const params = {title: outline.title, abstract_prompt: outline.abstract_prompt, chapters: [
    {id: 'methods', title: '光谱方法', type: '仪器', order: 0, required: true, key_points: ['光谱', '红移']},
    {title: '限制', type: '结论', order: 1, required: true, key_points: ['不确定性']},
  ]};
  expect(request.mock.calls[0]).toEqual(['/action-preview', {
    action: 'edit', expected_revision: 'outline-r7', proposed_changes: params,
  }]);
  fireEvent.click(screen.getByRole('checkbox', {name: /确认具体影响/}));
  fireEvent.click(submit);
  await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
  expect(request.mock.calls[1]).toEqual(['', {...params, expected_revision: 'outline-r7',
    acknowledged_risk_ids: ['impact'], confirmation_token: 'preview-r7'}, 'PATCH']);
});

test('预览后目标修订漂移禁止保存，取消预览保留局部编辑', async () => {
  const {request, setRevision} = mount();
  fireEvent.click(screen.getByRole('button', {name: '编辑大纲'}));
  fireEvent.change(screen.getByLabelText('大纲标题'), {target: {value: '当前窗口修改'}});
  fireEvent.click(screen.getByRole('button', {name: '预览大纲修改影响'}));
  const dialog = within(await screen.findByRole('dialog', {name: '大纲变更影响'}));
  fireEvent.click(dialog.getByRole('checkbox', {name: /确认具体影响/}));
  setRevision('outline-r8');
  expect(dialog.getByRole('button', {name: '确认保存大纲'})).toBeDisabled();
  fireEvent.click(dialog.getByRole('button', {name: '取消预览'}));
  expect(screen.getByLabelText('大纲标题')).toHaveValue('当前窗口修改');
  expect(screen.getByRole('button', {name: '预览大纲修改影响'})).toBeDisabled();
  expect(request).toHaveBeenCalledTimes(1);
});

test('缺少模型允许人工编辑，禁止触发独立审查和整纲再生成', () => {
  mount({selectedModel: ''});
  expect(screen.getByRole('button', {name: '编辑大纲'})).toBeEnabled();
  expect(screen.getByRole('button', {name: '独立审查大纲'})).toBeDisabled();
  expect(screen.getByRole('button', {name: '重新生成整份大纲'})).toBeDisabled();
});

test('只读工作台禁止三个写入口', () => {
  const {request} = mount({disabled: true});
  for (const name of ['编辑大纲', '独立审查大纲', '重新生成整份大纲']) {
    const button = screen.getByRole('button', {name});
    expect(button).toBeDisabled();
    fireEvent.click(button);
  }
  expect(request).not.toHaveBeenCalled();
});

test.each(['',JSON.stringify({...model,model_id:'replacement'})])('模型选项变化使整纲预览失效',async(next)=>{
  const {request,setModel}=mount();
  fireEvent.click(screen.getByRole('button',{name:'重新生成整份大纲'}));
  await screen.findByRole('dialog',{name:'大纲变更影响'});
  setModel(next);
  expect(screen.queryByRole('dialog',{name:'大纲变更影响'})).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledTimes(1);
});
