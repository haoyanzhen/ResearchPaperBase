import { render, screen, fireEvent } from '@testing-library/react';
import { afterEach, test, expect, vi } from 'vitest';
import { UnverifiedDraft } from './UnverifiedDraft';

const draft = {task_id:'job',knowledge_version_id:'v1',markdown:'<img src=x>原文',evidence:[],unverified_paragraphs:[1,3]};
afterEach(()=>vi.unstubAllGlobals());
test.each([true,false])('edited text can be copied with clipboard permission %s', async allowed=>{
  const writeText = vi.fn(async()=>{ if (!allowed) throw Error(); });
  vi.stubGlobal('navigator',Object.create(navigator,{clipboard:{value:{writeText}}}));
  const {container} = render(<UnverifiedDraft draft={draft}>来源</UnverifiedDraft>);
  expect(container.querySelector('img')).toBeNull();
  expect(screen.getByText(/第 1、3 段/)).toBeVisible();
  const editor = screen.getByLabelText('草稿文本') as HTMLTextAreaElement;
  expect(editor.value).toBe(draft.markdown);
  fireEvent.change(editor,{target:{value:'修改内容'}});
  fireEvent.click(screen.getByText('复制草稿'));
  await screen.findByText(allowed ? '已复制草稿' : /系统复制功能/);
  expect(writeText).toHaveBeenCalledWith('修改内容');
  expect(draft.markdown).toBe('<img src=x>原文');
  if (!allowed) expect(editor.value.slice(editor.selectionStart,editor.selectionEnd)).toBe('修改内容');
});
