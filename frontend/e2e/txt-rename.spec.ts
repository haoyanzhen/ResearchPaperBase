import { test, expect } from '@playwright/test';

test('同标题冲突保留原稿，保存新标题后使用新凭据确认', async ({ page }) => {
  const root = '/api/v1/projects/p';
  const path = root + '/construction-workspace/supplements';
  let item = { id: 's', title: '实验记录', revision: 'r1', confirmation_status: 'unconfirmed', inclusion_status: 'pending', confirmations: [{ confirmation_token: 't1' }] };
  let uploaded = false;
  const writes: unknown[] = [];
  await page.route('**/api/v1/**', async route => {
    const request = route.request();
    const url = new URL(request.url()).pathname;
    let data: unknown;
    if (url === '/api/v1/me') data = { id: 'a', username: 'tester', is_admin: false };
    else if (url === '/api/v1/auth/csrf') data = { csrf_token: 'token' };
    else if (url === root) data = { id: 'p', revision: 'pr', status: 'active', name: '测试项目' };
    else if (url === path + '/upload') {
      expect(request.headers()['content-type']).toContain('multipart/form-data; boundary=');
      expect(request.headers()['x-expected-actor']).toBe('a');
      expect(request.headers()['x-csrf-token']).toBe('token');
      expect(request.headers()['idempotency-key']).toBeTruthy();
      const body = request.postDataBuffer()?.toString();
      expect(body).toContain('filename="notes.txt"');
      expect(body).toContain('second body');
      expect(body).toContain('实验记录');
      uploaded = true;
      data = {supplement: item};
    }
    else if (url === path) data = { items: uploaded ? [item] : [] };
    else if (url === path + '/s' && request.method() === 'GET') data = item;
    else if (url.startsWith(path + '/s') && request.method() !== 'GET') {
      const body = request.postDataJSON(); writes.push(body);
      if (url.endsWith('/confirm') && body.expected_revision === 'r1') {
        await route.fulfill({ status: 409, json: { error: { code: 'STATE_OPERATION_NOT_ALLOWED', message: '项目中已有相同标题的资料，但正文不同。请修改标题后重新确认。' } } });
        return;
      }
      item = request.method() === 'PATCH'
        ? { ...item, title: body.title, revision: 'r2', confirmations: [{ confirmation_token: 't2' }] }
        : { ...item, confirmation_status: 'confirmed', confirmations: [] };
      data = item;
    } else { await route.fulfill({ status: 503, json: {error: {message: '模块不可用'}} }); return; }
    await route.fulfill({json: {data, meta: {has_more: false, next_cursor: null}}});
  });
  await page.goto('/workspace?project=p');
  const panel = page.getByRole('region', {name: 'TXT 与 Markdown 补充资料'});
  await panel.getByLabel('文件', {exact: true}).setInputFiles({name: 'notes.txt', mimeType: 'text/plain', buffer: Buffer.from('second body')});
  await panel.getByLabel('上传标题').fill('实验记录');
  await panel.getByRole('button', {name: '上传资料'}).click();
  await panel.getByRole('button', {name: '实验记录'}).click();
  await panel.getByRole('button', {name: '确认资料'}).click();
  await expect(panel.getByRole('status')).toContainText('请修改标题后重新确认');
  await expect(panel.getByLabel('资料标题')).toHaveValue('实验记录');
  await panel.getByLabel('资料标题').fill('实验记录二');
  await panel.getByRole('button', {name: '实验记录', exact: true}).click();
  await expect(panel.getByRole('group', {name: '未保存的标题'})).toBeVisible();
  await panel.getByRole('button', {name: '继续编辑'}).click();
  await expect(panel.getByLabel('资料标题')).toHaveValue('实验记录二');
  await expect(panel.getByRole('button', {name: '确认资料'})).toBeDisabled();
  await panel.getByRole('button', {name: '保存标题'}).click();
  await panel.getByRole('button', {name: '确认资料'}).click();
  await expect(panel.getByRole('status')).toHaveText('资料已确认。');
  expect(writes).toEqual([
    {expected_revision: 'r1', acknowledged_risk_ids: [], confirmation_token: 't1'},
    {expected_revision: 'r1', title: '实验记录二'},
    {expected_revision: 'r2', acknowledged_risk_ids: [], confirmation_token: 't2'},
  ]);
});
