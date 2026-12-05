import { test, expect } from '@playwright/test';

test('打开另一份资料时只显示并保存新原件的分类', async ({ page }) => {
  const root = '/api/v1/projects/p';
  const supplements = root + '/construction-workspace/supplements';
  const first = { id: 'a', title: '第一份资料', document_refs: ['file-a'], inclusion_status: 'pending', confirmations: [] };
  const second = { ...first, id: 'b', title: '第二份资料', document_refs: ['file-b'] };
  const firstClassification = { revision: 'ca', classification: 'public', confirmation_status: 'confirmed', source: { content_revision: 'ra' } };
  const secondClassification = { revision: 'cb', classification: 'private', confirmation_status: 'unconfirmed', source: { content_revision: 'rb' } };
  const secondPath = root + '/material-sources/file-b/classification';
  let finishOpening!: () => void;
  const opened = new Promise<void>(resolve => { finishOpening = resolve; });
  let finishClassification!: () => void;
  const classificationLoaded = new Promise<void>(resolve => { finishClassification = resolve; });
  const writes: unknown[] = [];

  await page.route('**/api/v1/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    let data: unknown;
    if (path === '/api/v1/me') data = { id: 'owner', username: 'tester', is_admin: false };
    else if (path === '/api/v1/auth/csrf') data = { csrf_token: 'token' };
    else if (path === root) data = { id: 'p', revision: 'pr', status: 'active', name: '测试项目' };
    else if (path === supplements) data = { items: [first, second] };
    else if (path === supplements + '/a') data = first;
    else if (path === supplements + '/b') { await opened; data = second; }
    else if (path === root + '/material-sources/file-a/classification') data = firstClassification;
    else if (path === secondPath) { await classificationLoaded; data = secondClassification; }
    else if (path === secondPath + '/confirm') {
      writes.push(request.postDataJSON());
      data = { ...secondClassification, revision: 'cb2', classification: 'public', confirmation_status: 'confirmed' };
    } else {
      await route.fulfill({ status: 503, json: { error: { message: '模块不可用' } } });
      return;
    }
    await route.fulfill({ json: { data, meta: { has_more: false, next_cursor: null } } });
  });

  await page.goto('/workspace?project=p');
  const panel = page.getByRole('region', { name: '文本补充资料' });
  const form = panel.getByRole('group', { name: '资料文件分类' });
  await panel.getByRole('button', { name: first.title }).click();
  await expect(form.getByLabel('文件分类')).toHaveValue('public');
  try {
    await panel.getByRole('button', { name: second.title }).click();
    await expect(form).toHaveCount(0);
    finishOpening();
    await expect(panel.getByLabel('资料标题')).toHaveValue(second.title);
    await expect(form).toHaveCount(0);
  } finally {
    finishOpening();
    finishClassification();
  }
  await expect(form.getByLabel('文件分类')).toHaveValue('private');
  await form.getByLabel('文件分类').selectOption('public');
  await form.getByLabel('分类依据').fill('已核对第二份资料');
  await form.getByRole('button', { name: '保存资料文件分类' }).click();
  await expect(form.getByText('当前分类已确认')).toBeVisible();
  await expect(form.getByLabel('文件分类')).toHaveValue('public');
  expect(writes).toEqual([{
    expected_revision: 'cb', content_revision: 'rb', classification: 'public',
    basis: '已核对第二份资料', explicit_confirmation: true,
  }]);
});
