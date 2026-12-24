import { expect, test } from 'vitest';
import { unfinishedParagraphs } from './ChapterFragmentNotice';

test('finds interrupted prose with citations, CRLF and blank lines',()=>{
  expect(unfinishedParagraphs('完整。 [1 p1]\r\n \r\n条纹跟踪的功能在于 [1 p2][1 p3]\n\n试验表明，\n\nThis depends on the [1]')).toEqual([2,3,4]);
  expect(unfinishedParagraphs('完整。\n\n'+'较长的叙述'.repeat(12))).toEqual([2]);
});

test('avoids warnings on complete quotations, headings, lists, code and tables',()=>{
  expect(unfinishedParagraphs('“结论成立。” [1 p1]\n\n# 观测的目的\n\n- 功能在于\n\n~~~\n示例\n\n的\n~~~\n\n|包括|\n\n无异常。')).toEqual([]);
});
