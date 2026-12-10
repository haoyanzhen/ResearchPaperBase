import { useState } from 'react';
import type { PaperSupplement } from './PaperSupplements';

type Props = {
  title: string; disabled: boolean;
  load: () => Promise<PaperSupplement[]>;
  retry: () => void;
  replace: (item: PaperSupplement) => void;
};

export function PaperProcessingRecovery({ title, disabled, load, retry, replace }: Props) {
  const [options, setOptions] = useState<PaperSupplement[] | null>(null);
  const [selected, setSelected] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const item = options?.find(value => value.id === selected);
  const titleKey = (value: string) => value.replace(/\p{P}/gu, '').toLowerCase();
  return <fieldset disabled={disabled || loading}>
    <legend>恢复论文处理</legend>
    <button type="button" onClick={retry}>重新处理当前来源</button>
    <p>可在<a href="#paper-supplements">单篇论文补充</a>上传 PDF，并用当前论文标题核对及确认元数据。</p>
    <button type="button" onClick={async () => {
      setLoading(true); setError(false);
      try {
        const items = await load();
        setOptions(items.filter(value => value.document_refs.length > 0 && titleKey(value.title ?? '') === titleKey(title)));
        setSelected('');
      } catch { setError(true); }
      finally { setLoading(false); }
    }}>加载已确认的 PDF</button>
    {error && <p role="alert">未能读取可替换的 PDF，请重试。</p>}
    {options?.length === 0 && <p>当前没有标题匹配的已确认 PDF。</p>}
    {!!options?.length && <>
      <label>替换 PDF<select aria-label="替换 PDF" value={selected} onChange={event => setSelected(event.target.value)}>
        <option value="">选择同一篇论文的 PDF</option>
        {options.map(value => <option key={value.id} value={value.id}>{value.title} · {new Date(value.created_at).toLocaleString()} · {value.id.slice(0, 8)}</option>)}
      </select></label>
      <button type="button" disabled={!item} onClick={() => item && replace(item)}>为「{title}」替换 PDF</button>
    </>}
  </fieldset>;
}
