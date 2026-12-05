import { useState } from 'react';

type AssetKind = 'paper' | 'material';
type Member = { id: string; title: string; kind: AssetKind };
type MemberList = { version: string; items: Member[] };
type Preview = {
  subject_revision: string;
  base_knowledge_version_id: string;
  confirmation_token: string;
  targets: { id: string; kind: AssetKind; asset_revision: string }[];
  conflicting_runs: { run_id: string; revision: string; reason: string }[];
  risks: { id: string; message: string }[];
};
type Props = {
  disabled: boolean;
  load: (kind: 'paper' | 'all') => Promise<MemberList>;
  preview: (selection: unknown) => Promise<Preview>;
  confirm: (preview: Preview) => void;
  onError: (error: unknown) => void;
};
export function AssociationRemoval({ disabled, load, preview, confirm, onError }: Props) {
  const [members, setMembers] = useState<MemberList | null>(null);
  const [onlyPapers, setOnlyPapers] = useState(true);
  const [selected, setSelected] = useState<string[]>([]);
  const [proof, setProof] = useState<Preview | null>(null);
  const [working, setWorking] = useState(false);
  const [stale, setStale] = useState(false);
  const keyOf = ({ kind, id }: { kind: AssetKind; id: string }) => kind + ':' + id;
  const kindLabel = (kind: AssetKind) => kind === 'paper' ? '论文' : '资料';

  async function reload(kind: 'paper' | 'all') {
    setWorking(true); setProof(null); setSelected([]); setMembers(null); setStale(false);
    setOnlyPapers(kind === 'paper');
    try { setMembers(await load(kind)); } catch (error) { onError(error); }
    finally { setWorking(false); }
  }

  async function prepare(kind?: AssetKind | 'all') {
    if (!members) return;
    setWorking(true);
    setProof(null);
    try {
      const next = await preview(kind ? { scope: 'all', kind } : {
        scope: 'selected',
        targets: members.items.filter(item => selected.includes(keyOf(item))).map(({ kind, id }) => ({ kind, id })),
      });
      if (next.base_knowledge_version_id === members.version) setProof(next);
      else { setStale(true); setMembers(null); setSelected([]); }
    } catch (error) { onError(error); }
    finally { setWorking(false); }
  }
  return <fieldset disabled={disabled || working}>
    <legend>移除知识成员</legend>
    <button onClick={() => void reload('paper')}>加载当前版本论文</button>
    <button onClick={() => void reload('all')}>加载当前版本全部成员</button>
    {stale && <p role="alert">知识版本已更新，请重新加载并核对移除范围。</p>}
    {members?.items.length === 0 && <p>{onlyPapers ? '当前版本没有论文成员。' : '当前版本没有知识成员。'}</p>}
    {!!members?.items.length && <>
      {members.items.map(member => <label key={keyOf(member)}><input type="checkbox"
        checked={selected.includes(keyOf(member))} onChange={event => {
          setProof(null);
          const key = keyOf(member);
          setSelected(event.target.checked ? [...selected, key] : selected.filter(id => id !== key));
        }} />{onlyPapers ? member.title : kindLabel(member.kind) + ' · ' + member.title}</label>)}
      <button disabled={!selected.length} onClick={() => void prepare()}>{onlyPapers ? '预览移除所选论文' : '预览移除所选成员'}</button>
      {members.items.some(item => item.kind === 'paper') && <button onClick={() => void prepare('paper')}>预览移除全部论文</button>}
      {!onlyPapers && members.items.some(item => item.kind === 'material') && <button onClick={() => void prepare('material')}>预览移除全部资料</button>}
      {!onlyPapers && <button onClick={() => void prepare('all')}>预览移除全部知识成员</button>}
    </>}
    {proof && <section aria-label="移除影响预览"><h4>核对移除范围</h4>
      <p>基线版本 {proof.base_knowledge_version_id}</p>
      <ul>{proof.targets.map(target => <li key={keyOf(target)}>
        {!onlyPapers && kindLabel(target.kind) + ' · '}
        {members?.items.find(p => keyOf(p) === keyOf(target))?.title ?? target.id} · 修订 {target.asset_revision}
      </li>)}</ul>
      {proof.conflicting_runs.map(run => <p key={run.run_id}>将终止构建 {run.run_id} · 修订 {run.revision} · {run.reason}</p>)}
      {proof.risks.map(risk => <p key={risk.id}>{risk.message}</p>)}
      <button onClick={() => { confirm(proof); setProof(null); setMembers(null); setSelected([]); }}>确认以上范围并启动移除构建</button>
      <button onClick={() => setProof(null)}>取消移除预览</button>
    </section>}
  </fieldset>;
}
