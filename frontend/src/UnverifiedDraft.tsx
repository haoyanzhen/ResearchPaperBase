import { useRef, useState, type ReactNode } from 'react';
import type { Evidence } from './researchStream';

export type RecoveredDraft = {
  task_id: string;
  knowledge_version_id: string;
  markdown: string;
  evidence: Evidence[];
  unverified_paragraphs: number[];
};

export function UnverifiedDraft({ draft, children }: {draft: RecoveredDraft; children: ReactNode}) {
  const [text, setText] = useState(draft.markdown);
  const [notice, setNotice] = useState('');
  const editor = useRef<HTMLTextAreaElement>(null);
  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setNotice('已复制草稿');
    } catch {
      editor.current?.focus();
      editor.current?.select();
      setNotice('请使用系统复制功能复制已选中的文字。');
    }
  }
  return <section className="unverified-draft" aria-label="未核验草稿">
    <h5>未核验草稿</h5>
    <p>写作中断或内容不完整。已保留可读文字，未经过自审，也未写入章节或终稿。</p>
    {!!draft.unverified_paragraphs.length &&
      <p>第 {draft.unverified_paragraphs.join('、')} 段有缺失或无法核验的引用。仅提供可定位的原文链接。</p>}
    <small>知识版本 {draft.knowledge_version_id}</small>
    <label>草稿文本<textarea ref={editor} rows={10} value={text}
      onChange={event => { setText(event.target.value); setNotice(''); }}/></label>
    <p>修改仅在当前窗口有效，离开前请复制。下方引用对应生成时的原文。</p>
    <button disabled={!text.trim()} onClick={copy}>复制草稿</button>
    <span role="status">{notice}</span>
    {children}
  </section>;
}
