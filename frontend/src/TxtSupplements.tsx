import { useEffect, useRef, useState } from 'react';

type ReimportTarget = { asset_id: string; asset_revision: string; removed_in_version_id: string; title: string };
type Item = {
  id: string; revision: string; title: string | null; confirmation_status: string;
  document_refs?: string[]; inclusion_status: string;
  confirmations: { confirmation_token: string; risks?: { id: string; message: string }[] }[];
  reimport_target?: ReimportTarget; confirmed_reimport?: ReimportTarget;
  reimport_asset_id?: string | null; reimport_selection_required?: boolean;
  preparation_notices?: { reason: string; message: string }[];
};
type Props = {
  root: string; actor: string; readonly: boolean;
  api: <T>(url: string, init?: RequestInit) => Promise<T>;
  envelope: <T>(url: string, init?: RequestInit) => Promise<{ data: T; meta: { next_cursor: string | null } }>;
  write: <T>(url: string, body: unknown, key?: string, actor?: string, method?: string) => Promise<T>;
  onAuthFailure: (error: unknown) => void;
};

export function TxtSupplements({ root, actor, readonly, api, envelope, write, onAuthFailure }: Props) {
  const path = root + '/construction-workspace/supplements';
  const [items, setItems] = useState<Item[]>([]);
  const [selected, setSelected] = useState<Item | null>(null);
  type Classification = {revision: string; classification: string; confirmation_status: string; source: {content_revision: string}};
  const [fileClassification, setFileClassification] = useState<{ path: string; actor: string; value: Classification } | null>(null);
  const [opening, setOpening] = useState(false);
  const documentId = selected?.document_refs?.[0];
  const classificationPath = root + '/material-sources/' + documentId + '/classification';
  const classification = fileClassification?.path === classificationPath && fileClassification.actor === actor
    ? fileClassification.value : null;
  useEffect(() => {
    let current = true;
    setFileClassification(null);
    if (documentId) void api<Classification>(classificationPath, {headers: {'X-Expected-Actor': actor}})
      .then(value => { if (current) setFileClassification({ path: classificationPath, actor, value }); })
      .catch(reason => { if (current) setMessage(reason.message); });
    return () => { current = false; };
  }, [actor, classificationPath, documentId]);
  const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [uploadTitle, setUploadTitle] = useState('');
  const fileInput = useRef<HTMLInputElement>(null);
  const uploadKey = useRef<string | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const generation = useRef(0);
  const [switchTo, setSwitchTo] = useState<Item | null>(null);
  const [removed, setRemoved] = useState<{ items: ReimportTarget[]; cursor: string | null } | null>(null);
  const headers = { 'X-Expected-Actor': actor };
  function select(item: Item) { setSelected(item); setTitle(item.title ?? ''); }
  async function run(action: () => Promise<void>) {
    const epoch = generation.current;
    setBusy(true); setMessage('');
    try { await action(); }
    catch (reason) {
      if (generation.current !== epoch) return;
      const e = reason as Error & { status?: number; code?: string };
      if (e.status === 401 || e.status === 404 || e.code === 'PERMISSION_CSRF_REJECTED') {
        setSelected(null); setItems([]); setTitle(''); setCursor(null); onAuthFailure(e);
      }
      setMessage(e.status === 412 ? '资料已更新，请重新打开并核对标题。' : e.message || '请求未完成，请重试。');
    } finally { if (generation.current === epoch) setBusy(false); }
  }
  async function load(after?: string) {
    const epoch = generation.current;
    const page = await envelope<{items: Item[]}>(path + '?kind=material' + (after ? '&cursor=' + encodeURIComponent(after) : ''), { headers });
    if (generation.current !== epoch) return;
    setItems(old => after ? [...old, ...page.data.items] : page.data.items);
    setCursor(page.meta.next_cursor);
  }
  useEffect(() => {
    void run(() => load());
    return () => { generation.current++; };
  }, [path, actor]);
  function open(item: Item) {
    setSwitchTo(null);
    setRemoved(null);
    setOpening(item.id !== selected?.id);
    void run(async () => {
      try { select(await api<Item>(path + '/' + item.id, { headers })); }
      finally { setOpening(false); }
    });
  }
  async function loadRemoved(cursor?: string) {
    const query = '?reimport_only=true' + (cursor ? '&cursor=' + encodeURIComponent(cursor) : '');
    const page = await envelope<{ items: { reimport_target: ReimportTarget }[] }>(
      root + '/construction-workspace/pending-revisions' + query, { headers },
    );
    setRemoved(old => ({
      items: [...(cursor ? old?.items ?? [] : []), ...page.data.items.map(item => item.reimport_target)],
      cursor: page.meta.next_cursor,
    }));
  }
  async function save(confirm: boolean, target?: string | null) {
    if (!selected) return;
    const url = path + '/' + selected.id;
    const proof = selected.confirmations[0];
    const body = confirm ? {
      expected_revision: selected.revision, acknowledged_risk_ids: (proof.risks ?? []).map(risk => risk.id),
      confirmation_token: proof.confirmation_token,
    } : { expected_revision: selected.revision, ...(target === undefined ? { title } : { reimport_asset_id: target }) };
    const item = await write<Item>(url + (confirm ? '/confirm' : ''), body, crypto.randomUUID(), actor, confirm ? 'POST' : 'PATCH');
    setSwitchTo(null); select(item); setItems(old => old.map(i => i.id === item.id ? item : i));
    setMessage(confirm ? (item.confirmed_reimport ? '已确认重新纳入，请选择本次上传并启动资料构建。' : '资料已确认。') :
      target !== undefined ? '已保存历史资料选择，请核对后确认。' : '标题已保存，请核对后确认资料。');
  }
  async function upload() {
    if (!file) return;
    const body = new FormData();
    body.set('file', file); body.set('kind', 'material');
    if (uploadTitle.trim()) body.set('title', uploadTitle.trim());
    uploadKey.current ??= crypto.randomUUID();
    await write(path + '/upload', body, uploadKey.current, actor);
    uploadKey.current = null; setFile(null); setUploadTitle('');
    if (fileInput.current) fileInput.current.value = '';
    await load();
    setMessage('资料已上传。准备完成后，刷新列表并打开资料核对标题。');
  }
  return <section aria-label="文本补充资料"><h3>文本补充资料</h3>
    <fieldset disabled={readonly || busy}><legend>上传 PDF、Word、PowerPoint、TXT、Markdown、reStructuredText、HTML、JSON、YAML、TOML、Jupyter Notebook 或 Python 源文件</legend>
      <label>文件<input type="file" accept=".pdf,.doc,.docx,.ppt,.pptx,.txt,.md,.rst,.html,.htm,.json,.yaml,.yml,.toml,.ipynb,.py,application/pdf,text/plain,text/markdown,text/x-rst,text/html,application/json,application/yaml,application/toml,application/x-ipynb+json" ref={fileInput} onChange={e => {
        uploadKey.current = null; setFile(e.target.files?.[0] ?? null);
      }} /></label>
      <label>上传标题<input maxLength={500} value={uploadTitle} onChange={e => {
        uploadKey.current = null; setUploadTitle(e.target.value);
      }} /></label>
      <button disabled={!file} onClick={() => void run(upload)}>上传资料</button>
    </fieldset>
    <button disabled={busy} onClick={() => void run(() => load())}>刷新资料列表</button>
    <ul>{items.map(i => <li key={i.id}><button disabled={busy} onClick={() => selected && title !== (selected.title ?? '') ? setSwitchTo(i) : open(i)}>{i.title || '未命名资料'}</button>{i.inclusion_status === 'duplicate' && <span>重复，已记录来源</span>}{i.inclusion_status === 'published' && <span>已入库</span>}</li>)}</ul>
    {switchTo && <div role="group" aria-label="未保存的标题">
      <p>当前标题尚未保存。</p>
      <button onClick={() => setSwitchTo(null)}>继续编辑</button>
      <button onClick={() => open(switchTo)}>放弃修改并打开资料</button>
    </div>}
    {cursor && <button disabled={busy} onClick={() => void run(() => load(cursor))}>更多资料</button>}
    {selected && <fieldset disabled={readonly || busy || selected.inclusion_status !== 'pending'}>
      <legend>核对资料</legend><label>资料标题<input value={title} maxLength={500} onChange={e => setTitle(e.target.value)} /></label>
      {selected.preparation_notices?.filter(notice => notice.reason !== 'missing_title')
        .map(notice => <p key={notice.reason}>{notice.message}</p>)}
      <button disabled={!title.trim() || title === selected.title} onClick={() => void run(() => save(false))}>保存标题</button>
      <button disabled={title !== selected.title} onClick={() => void run(() => loadRemoved())}>选择已移除资料</button>
      {(selected.reimport_asset_id || selected.confirmed_reimport) &&
        <button disabled={title !== selected.title} onClick={() => void run(() => save(false, null))}>清除历史资料选择</button>}
      {selected.reimport_selection_required && <p>请重新选择要纳入的历史资料。</p>}
      {removed && <>
        <label>历史资料<select value={selected.reimport_asset_id ?? ''} disabled={!title.trim() || title !== selected.title} onChange={event => {
          const target = event.target.value || null; void run(() => save(false, target));
        }}>
          <option value="">按当前标题匹配</option>
          {selected.reimport_asset_id && !removed.items.some(item => item.asset_id === selected.reimport_asset_id) &&
            <option value={selected.reimport_asset_id} disabled>当前选择不在已加载的可纳入资料中</option>}
          {removed.items.map(item => <option key={item.asset_id} value={item.asset_id}>{item.title} · {item.asset_revision}</option>)}
        </select></label>
        {!removed.items.length && <p>当前没有可重新纳入的历史资料。</p>}
        {removed.cursor && <button onClick={() => void run(() => loadRemoved(removed.cursor!))}>更多历史资料</button>}
      </>}
      {selected.reimport_target && <p>曾移除的资料：{selected.reimport_target.title} · 修订 {selected.reimport_target.asset_revision}</p>}
      {selected.confirmed_reimport && <p>已确认重新纳入：{selected.confirmed_reimport.title}</p>}
      {selected.confirmations?.[0]?.risks?.map(risk => <p key={risk.id}>{risk.message}</p>)}
      <button disabled={title !== selected.title || !selected.confirmations?.length} onClick={() => void run(() => save(true))}>{selected.reimport_target ? '确认重新纳入' : '确认资料'}</button>
    </fieldset>}
    {!opening && classification && <form key={classificationPath + ':' + classification.revision} onSubmit={event => {
      event.preventDefault();
      const values = new FormData(event.currentTarget);
      void run(async () => {
        const result = await write<Classification>(classificationPath + (classification.confirmation_status === 'confirmed' ? '/correct' : '/confirm'), {
          expected_revision: classification.revision, content_revision: classification.source.content_revision,
          classification: values.get('classification'), basis: values.get('basis'), explicit_confirmation: true,
        }, crypto.randomUUID(), actor);
        setFileClassification({ path: classificationPath, actor, value: result }); setMessage('资料文件分类已保存。');
      });
    }}><fieldset disabled={busy || readonly}><legend>资料文件分类</legend>
      <p>{classification.confirmation_status === 'confirmed' ? '当前分类已确认' : '使用模型处理该文件前须确认分类'}</p>
      <label>文件分类<select aria-label="文件分类" name="classification" defaultValue={classification.classification}><option value="private">私人</option><option value="public">公开</option></select></label>
      <label>分类依据<input name="basis" required maxLength={2000}/></label><button>保存资料文件分类</button>
    </fieldset></form>}
    {message && <p role="status">{message}</p>}
  </section>;
}
