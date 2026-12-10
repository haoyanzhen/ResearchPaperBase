import { useEffect, useRef, useState } from 'react';

type Metadata = {
  title: string | null; authors: string[]; doi: string | null; arxiv_id: string | null;
  year: number | null; abstract: string | null; url: string | null;
};

export type PaperSupplement = {
  id: string; revision: string; created_at: string; title: string | null; document_refs: string[];
  confirmation_status: string; confirmed_revision?: string; inclusion_status: string;
  resolution_status: string; metadata: Metadata | null;
  metadata_candidates: { id: string; metadata: Metadata }[];
  preparation_notices: { reason: string; message: string }[];
  confirmations: { confirmation_token: string }[];
  error: { message: string } | null;
};

type Props = {
  root: string; actor: string; readonly: boolean;
  api: <T>(url: string, init?: RequestInit) => Promise<T>;
  envelope: <T>(url: string, init?: RequestInit) => Promise<{ data: T; meta: { next_cursor: string | null } }>;
  write: <T>(url: string, body: unknown, key?: string, actor?: string, method?: string) => Promise<T>;
  onAuthFailure: (error: unknown) => void;
};

function status(item: PaperSupplement) {
  if (item.inclusion_status === 'published') return '已入库';
  if (item.inclusion_status === 'duplicate') return '已记录重复来源';
  if (item.inclusion_status === 'processing') return '构建处理中';
  if (item.confirmation_status === 'confirmed') return '待纳入构建';
  if (item.error) return '准备失败';
  if (item.resolution_status === 'pending') return '正在准备元数据';
  if (item.resolution_status === 'ambiguous') return '元数据冲突待核对';
  if (!item.metadata) return '准备已结束';
  return item.title ? '元数据待确认' : '待补充标题';
}

export function PaperSupplements({ root, actor, readonly, api, envelope, write, onAuthFailure }: Props) {
  const path = root + '/construction-workspace/supplements';
  const headers = { 'X-Expected-Actor': actor };
  const [items, setItems] = useState<PaperSupplement[]>([]);
  const [selected, setSelected] = useState<PaperSupplement | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [mode, setMode] = useState('doi');
  const [identifier, setIdentifier] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const generation = useRef(0);
  const uploadInput = useRef<HTMLInputElement>(null);
  const submitKey = useRef<string | undefined>(undefined);

  async function load(after?: string) {
    const epoch = generation.current;
    const page = await envelope<{ items: PaperSupplement[] }>(
      path + '?kind=paper' + (after ? '&cursor=' + encodeURIComponent(after) : ''), { headers },
    );
    if (generation.current !== epoch) return;
    setItems(current => after ? [...current, ...page.data.items] : page.data.items);
    setCursor(page.meta.next_cursor);
  }

  async function run(action: (current: () => boolean) => Promise<void>) {
    const epoch = generation.current;
    const current = () => epoch === generation.current;
    setBusy(true);
    setMessage('');
    try { await action(current); }
    catch (error) {
      if (!current()) return;
      const value = error as Error & { status?: number };
      if (value.status === 401 || value.status === 403 || value.status === 404) {
        setItems([]); setSelected(null); onAuthFailure(error);
      }
      setMessage(value.status === 412 ? '论文补充已更新，请刷新详情后核对。' : value.message || '操作未完成。');
    } finally { if (current()) setBusy(false); }
  }

  useEffect(() => {
    void run(() => load());
    return () => { generation.current++; };
  }, [path, actor]);

  function show(item: PaperSupplement) {
    setSelected(item); setDirty(false);
  }

  function open(item: PaperSupplement) {
    void run(async current => {
      const detail = await api<PaperSupplement>(path + '/' + item.id, { headers });
      if (current()) show(detail);
    });
  }

  const label = { doi: 'DOI', arxiv_id: 'arXiv ID', url: '论文 URL', pdf: 'PDF 文件' }[mode];
  const draft = selected?.metadata;
  const editable = selected?.inclusion_status === 'pending' && !!draft && !selected.error;
  return <section id="paper-supplements" aria-label="单篇论文补充">
    <h3>单篇论文补充</h3>
    <form onSubmit={event => {
      event.preventDefault();
      void run(async current => {
        let body: unknown = { kind: 'paper', source: { type: mode, value: identifier.trim() } };
        if (mode === 'pdf') {
          if (!file) return;
          const form = new FormData();
          form.set('kind', 'paper'); form.set('file', file); body = form;
        }
        submitKey.current ??= crypto.randomUUID();
        const result = await write<{ supplement: PaperSupplement }>(
          mode === 'pdf' ? path + '/upload' : path, body, submitKey.current, actor,
        );
        if (!current()) return;
        submitKey.current = undefined;
        setIdentifier(''); setFile(null);
        if (uploadInput.current) uploadInput.current.value = '';
        show(result.supplement);
        await load();
      });
    }}>
      <fieldset disabled={busy || readonly || dirty}>
        <legend>添加论文来源</legend>
        <label>补充方式<select value={mode} onChange={event => { setMode(event.target.value); submitKey.current = undefined; }}>
          <option value="doi">DOI</option><option value="arxiv_id">arXiv ID</option>
          <option value="url">URL</option><option value="pdf">仅上传 PDF</option>
        </select></label>
        {mode === 'pdf' ? <label>{label}<input ref={uploadInput} type="file" accept=".pdf,application/pdf" onChange={event => {
          setFile(event.target.files?.[0] ?? null); submitKey.current = undefined;
        }} /></label> : <label>{label}<input value={identifier} maxLength={mode === 'url' ? 8192 : 500} onChange={event => {
          setIdentifier(event.target.value); submitKey.current = undefined;
        }} /></label>}
        <button disabled={mode === 'pdf' ? !file : !identifier.trim()}>提交论文补充</button>
      </fieldset>
    </form>
    <button disabled={busy || dirty} onClick={() => void run(async current => {
      await load();
      if (!selected || !current()) return;
      const detail = await api<PaperSupplement>(path + '/' + selected.id, { headers });
      if (current()) show(detail);
    })}>刷新论文补充</button>
    <ul>{items.map(item => <li key={item.id}>
      <button disabled={busy || dirty} onClick={() => open(item)}>{item.title ?? '未命名论文'}</button> · {status(item)}
    </li>)}</ul>
    {cursor && <button disabled={busy} onClick={() => void run(() => load(cursor))}>更多论文补充</button>}
    {selected && <section aria-label="论文补充详情">
      <h4>{selected.title ?? '未命名论文'} · {status(selected)}</h4>
      {selected.preparation_notices.map(notice => <p key={notice.reason}>{notice.message}</p>)}
      {selected.resolution_status === 'ambiguous' && <fieldset disabled={readonly || busy}>
        <legend>选择对应论文的元数据</legend>
        {selected.metadata_candidates.map(candidate => <div key={candidate.id}>
          <p>{candidate.metadata.title} · {candidate.metadata.doi ?? candidate.metadata.url}</p>
          <button type="button" onClick={() => void run(async current => {
            const item = await write<PaperSupplement>(path + '/' + selected.id, {
              expected_revision: selected.revision, selected_candidate_id: candidate.id,
            }, undefined, actor, 'PATCH');
            if (current()) { show(item); await load(); }
          })}>使用「{candidate.metadata.title}」的元数据</button>
        </div>)}
      </fieldset>}
      {selected.document_refs.map(id => <a key={id} href={path + '/' + selected.id + '/files/' + id + '/download'}>下载已上传 PDF</a>)}
      {editable && draft && <form key={selected.revision} onChange={() => setDirty(true)} onSubmit={event => {
        event.preventDefault();
        const values = new FormData(event.currentTarget);
        const text = (key: string) => String(values.get(key) ?? '').trim() || null;
        const year = text('year');
        void run(async current => {
          const item = await write<PaperSupplement>(path + '/' + selected.id, {
            expected_revision: selected.revision,
            metadata: {
              title: text('title'), authors: text('authors')?.split(/\n/).map(value => value.trim()).filter(Boolean) ?? [],
              doi: text('doi'), arxiv_id: text('arxiv_id'), year: year ? Number(year) : null,
              abstract: text('abstract'), url: text('url'),
            },
          }, undefined, actor, 'PATCH');
          if (current()) { show(item); await load(); }
        });
      }}>
        <fieldset disabled={readonly || busy}>
          <legend>核对论文元数据</legend>
          <label>论文标题<input name="title" required maxLength={500} defaultValue={draft.title ?? ''} /></label>
          <label>作者（每行一位）<textarea name="authors" defaultValue={draft.authors.join('\n')} /></label>
          <label>元数据 DOI<input name="doi" maxLength={500} defaultValue={draft.doi ?? ''} /></label>
          <label>元数据 arXiv ID<input name="arxiv_id" maxLength={100} defaultValue={draft.arxiv_id ?? ''} /></label>
          <label>发表年份<input name="year" type="number" min={1} max={9999} defaultValue={draft.year ?? ''} /></label>
          <label>论文摘要<textarea name="abstract" maxLength={20000} defaultValue={draft.abstract ?? ''} /></label>
          <label>全文或论文链接<input name="url" type="url" maxLength={8192} defaultValue={draft.url ?? ''} /></label>
          <button disabled={!dirty}>保存论文元数据</button>
          {dirty && <button type="reset" onClick={() => setDirty(false)}>放弃元数据修改</button>}
        </fieldset>
      </form>}
      {selected.confirmations[0] && <button disabled={readonly || busy || dirty} onClick={() => void run(async current => {
        const item = await write<PaperSupplement>(path + '/' + selected.id + '/confirm', {
          expected_revision: selected.revision, confirmation_token: selected.confirmations[0].confirmation_token,
          acknowledged_risk_ids: [],
        }, crypto.randomUUID(), actor);
        if (current()) { show(item); await load(); }
      })}>确认论文元数据</button>}
    </section>}
    {message && <p role="status">{message}</p>}
  </section>;
}
