export type ReviewTask = {
  task_id: string;
  target: {type:string; id:string};
  operation_id?: string;
  execution_status: string;
  error?: {code:string} | null;
  created_at?: string;
  revision?: string;
  attempt_id?: string;
  cancel_url?: string | null;
};

const actions: Record<string,string> = {
  'Review.Finalize':'汇总终稿及终审',
  'Review.RegenerateFinalComponents':'重新生成终稿组件',
  'Review.ReviewFinal':'终审',
  'Review.ReviewOutline':'独立审查大纲',
  'Review.ReviewChapter':'重审章节',
};

export function running(task:ReviewTask) {
  return ['queued','running','waiting_user'].includes(task.execution_status);
}

function action(task:ReviewTask) {
  return actions[task.operation_id ?? ''] ??
    (task.target.type === 'review_chapter' ? '生成章节草稿' : '生成大纲');
}

function elapsed(task:ReviewTask) {
  const seconds = Math.floor((Date.now() - Date.parse(task.created_at ?? '')) / 1000);
  return seconds >= 0 ? `已等待 ${Math.floor(seconds/60)} 分 ${seconds%60} 秒` : '';
}

type Chapter = {id:string;title:string};
type Summary = {id:string;revision?:string;confirmed_revision?:string|null;
  outline_reconfirmation_required?:boolean; brief_reconfirmation_required?:boolean};

export function ReviewProgress({tasks,chapters,summaries,previewTask,selected,locked,open,cancel}:{
  tasks: ReviewTask[]; chapters: Chapter[]; summaries?: Summary[]; previewTask?:string; selected?:string;
  locked:boolean; open?:(id:string)=>void; cancel?:(task:ReviewTask)=>void;
}) {
  const active = tasks.filter(running);
  const interrupted = tasks.filter(t=>['failed','cancelled'].includes(t.execution_status));
  // A successful retry supersedes an interruption only for its own target.
  const latestByTarget = new Map(tasks.map(task=>[task.target.type+':'+task.target.id,task]));
  const outstanding = interrupted.filter(task=>latestByTarget.get(task.target.type+':'+task.target.id)===task);
  const statuses = chapters.map(ch=>{
    const summary = summaries?.find(item=>item.id===ch.id);
    if (summary?.outline_reconfirmation_required || summary?.brief_reconfirmation_required) return '待重新确认';
    return summary?.revision && summary.confirmed_revision===summary.revision ? '已确认' : '未确认';
  });
  const count = statuses.filter(status=>status==='已确认').length;
  const title = (task:ReviewTask)=>chapters.find(ch=>ch.id===task.target.id)?.title;
  if (!active.length && !interrupted.length && !chapters.length) return null;
  return <div className="review-progress">
    {chapters.length>0 && <div>
      <strong>章节已确认 {count} / {chapters.length}</strong>
      <progress aria-label="章节确认进度" value={count} max={chapters.length}/>
      {open && <nav aria-label="章节进度">{chapters.map((ch,i)=>
        <button key={ch.id} title={ch.title} aria-current={selected===ch.id?'step':undefined}
          disabled={locked} onClick={()=>open(ch.id)}>{i+1} · {statuses[i]}</button>)}</nav>}
    </div>}
    {active.map(task=><div key={task.task_id}>
      <span role="status">{task.execution_status==='queued'?'排队等待':task.execution_status==='waiting_user'?'等待操作':'正在'}{action(task)}…</span>
      <small> {title(task)} {elapsed(task)}</small>
      {cancel && task.cancel_url && task.revision && task.attempt_id &&
        <button disabled={locked} onClick={()=>{
          if (window.confirm('取消本次'+action(task)+'？已保存的稿件会保留。')) cancel(task);
        }}>取消任务{title(task) ? ' · '+title(task) : ''}</button>}
    </div>)}
    {!!active.length && <small>后台任务会继续运行，重新打开综述即可查看进度。</small>}
    {outstanding.filter(task=>task.task_id!==previewTask).map(latest=>
      <p key={latest.task_id} role={latest.execution_status==='failed'?'alert':'status'}>
        {latest.execution_status==='failed'?'生成任务失败 '+(latest.error?.code ?? ''):'任务已取消'} · {action(latest)} {title(latest)}。
        {cancel && '请核对模型和材料后，在对应位置手动重试。'}
      </p>)}
    {!!interrupted.length && <details><summary>失败与取消记录（{interrupted.length}）</summary>
      {interrupted.map(t=><p key={t.task_id}>{t.created_at} {action(t)} {title(t)} · {t.execution_status==='failed'?'失败':'取消'} {t.error?.code}</p>)}
    </details>}
  </div>;
}
