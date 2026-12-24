import { useMemo } from 'react';

// Look at prose, not the reference labels appended by render_chapter.
export function unfinishedParagraphs(markdown: string): number[] {
  const flagged: number[] = [];
  let fenced = '';
  const blocks = markdown.split(/\r?\n[ \t]*\r?\n/).map(s => s.trim()).filter(Boolean);
  blocks.forEach((block, index) => {
    const inCode = !!fenced;
    for (const line of block.split('\n')) {
      const fence = line.trimStart().match(/^(`{3,}|~{3,})/)?.[0];
      if (fence) fenced = !fenced ? fence : fence.startsWith(fenced) ? '' : fenced;
    }
    if (inCode || fenced || /^(?:#|>|\||\$\$|`{3}|~{3}|[-*+]\s|\d+[.)]\s)/.test(block)) return;
    const prose = block.replace(/\[\d+(?: p\d+)?\]/g, '').trimEnd();
    if (/[。！？.!?…][”’」』"'）)]*$/.test(prose)) return;
    if (/(?:[，、,]|在于|同时存在|的|以及|由于|包括|从而|但是|\b(?:and|or|because|including|of|the))$/i.test(prose)
        || (prose.length >= 40 && /[\p{L}]$/u.test(prose))) {
      flagged.push(index + 1);
    }
  });
  return flagged;
}

export function ChapterFragmentNotice({markdown}: {markdown:string}) {
  const positions = useMemo(() => unfinishedParagraphs(markdown), [markdown]);
  if (!positions.length) return null;
  return <p role="status">第 {positions.join('、')} 段可能未写完，请核对句尾。此提示不影响保存或确认。</p>;
}
