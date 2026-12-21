import {useRef, useState} from 'react';

export const constraintNames = {free: '自由', strict: '严格'} as const;
export type Constraint = keyof typeof constraintNames;

export type RecordedConstraint = Constraint | 'guided';

// Task054 R18. Each pair is free / strict, with the same 31 questions.
const trials = [
  {name:'deepseek-flash-1214', pick:'strict', full:[12,17], science:[11,11], citation:[13,9], time:[4.423,8.898]},
  {name:'GPT-6 Luna', pick:'free', full:[19,20], science:[2,1], citation:[4,9], time:[6.398,20.211]},
  {name:'GPT-6.3 Astra', pick:'free', full:[30,30], science:[0,0], citation:[2,1], time:[9.899,21.850]},
  {name:'Qwen 27B（本机）', pick:'strict', full:[6,6], science:[19,17], citation:[17,14], time:[33.181,52.220]},
  {name:'Qwen4-Max', pick:'strict', full:[15,16], science:[16,13], citation:[13,9], time:[11.391,19.264]},
] as const;

const metrics = [
  {key:'full', title:'回答充分', note:'完整且正确地回答三个核心要点。'},
  {key:'science', title:'科学错误', note:'至少有一处实质性误读、推理或计算错误。'},
  {key:'citation', title:'引用错误', note:'至少一处引用错配或证据不足，单纯缺引另计。'},
  {key:'time', title:'中位耗时', note:'每题作答与核验时间的中位数，不含检索和排队。'},
] as const;
type Metric = typeof metrics[number];

function Comparison({metric}: {metric: Metric}) {
  const timed = metric.key === 'time';
  const scale = timed ? 60 : 31;
  return <div className="metric-chart" aria-live="polite" aria-atomic="true">
    <div className="metric-key">
      <span>模型与推荐</span>
      <span>{metric.title}{timed ? ' · 越短越好' : metric.key === 'full' ? '率 · 越高越好' : '率 · 越低越好'}</span>
      <span>严格相对自由</span>
    </div>
    {trials.map(trial => {
      const values = trial[metric.key];
      const diff = values[1] - values[0];
      const better = metric.key === 'full' ? diff > 0 : diff < 0;
      const amount = timed ? Math.abs(diff).toFixed(1) + ' 秒' : Math.abs(diff) + ' 题';
      return <div className="metric-row" key={trial.name}>
        <div className="metric-model"><strong>{trial.name}</strong><small>推荐{constraintNames[trial.pick]}</small></div>
        <div className="metric-bars">
          {values.map((v,i) => <div key={i} className={i ? 'strict' : 'free'}>
            <span className="metric-level">{i ? '严格' : '自由'}</span>
            <span className="meter" aria-hidden="true"><i style={{width: v / scale * 100 + '%'}} /></span>
            <span className="metric-value">
              {timed ? v.toFixed(1) + ' 秒' : (100 * v / scale).toFixed(1) + '%'}
            </span>
          </div>)}
        </div>
        <span className={'difference ' + (!diff ? 'equal' : better ? 'better' : 'worse')}>
          {!diff ? '持平' : (diff > 0 ? '多 ' : '少 ') + amount}
        </span>
      </div>;
    })}
    <div className="metric-caption">{metric.note}</div>
  </div>;
}

export function AgentConstraint({value, disabled, change}: {
  value: Constraint; disabled: boolean; change: (level: Constraint) => void;
}) {
  const help = useRef<HTMLDialogElement>(null);
  const [metric, setMetric] = useState<Metric>(metrics[0]);
  return <div className="agent-control">
    <label>Agent 约束
      <select aria-label="Agent 约束" value={value} disabled={disabled}
        onChange={e => change(e.target.value as Constraint)}>
        {Object.entries(constraintNames).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
      </select>
    </label>
    <button type="button" className="agent-help" aria-label="了解 Agent 约束" aria-haspopup="dialog"
      onClick={() => help.current?.showModal()}>?</button>
    <dialog ref={help} className="agent-guide" aria-label="Agent 约束说明">
      <div className="agent-heading">
        <strong>Agent 约束</strong>
        <button type="button" aria-label="关闭" onClick={() => help.current?.close()}>
          <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true"><path d="M4 4L16 16M16 4L4 16" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"/></svg>
        </button>
      </div>
      <div className="agent-levels">
        <div className="free"><b>自由</b><small>默认</small><p>检索后直接作答，跳过规划和审稿。</p></div>
        <div className="strict"><b>严格</b><p>最多补查两次，全文审稿，按需修订一次。</p></div>
      </div>
      <div className="metric-heading"><strong>模型实测对比</strong><span>每档 31 题 · 匿名评阅</span></div>
      <div className="metric-switch" role="group" aria-label="对比指标">
        {metrics.map(m => <button type="button" key={m.key} aria-pressed={m.key === metric.key}
          onClick={() => setMetric(m)}>{m.title}</button>)}
      </div>
      <Comparison metric={metric} />
      <details className="agent-method">
        <summary>补测进度 · Gemini 4 Hydrogen</summary>
        <p>Gemini 4 Hydrogen 仅完成自由 2 题、严格 1 题。唯一配对题中，两档都答对 3 个要点中的 2 个，均未发现科学错误或错引。另 1 题自由档答全，但有一处引用支持不足。</p>
      </details>
      <details className="agent-method">
        <summary>查看完整题数与推荐依据</summary>
        <p>自由 → 严格，表内为题数。同一题可以同时存在科学错误和引用错误。</p>
        <table><thead><tr><th>模型与推荐</th><th>充分</th><th>科学错误</th><th>引用错误</th></tr></thead>
          <tbody>{trials.map(t => <tr key={t.name}>
            <th scope="row">{t.name}<br/><small>推荐{constraintNames[t.pick]}</small></th>
            <td>{t.full.join(' → ')}</td><td>{t.science.join(' → ')}</td><td>{t.citation.join(' → ')}</td>
          </tr>)}</tbody>
        </table>
        <p>Flash 严格档多答全 5 题。本机 Qwen 27B 严格档少 2 题科学错误、少 3 题引用错误，中位耗时从 33.2 秒增至 52.2 秒。Luna 与 Astra 选自由档可以缩短等待，两档答全题数相差最多 1 题。</p>
        <p>Qwen4-Max 严格档少 3 题科学错误、少 4 题错引，答全多 1 题。中位耗时增加 7.9 秒，Token 用量约为自由档的 2.9 倍。两档各交付 31 份回答。严格档有 12 题审读结果未通过程序校验，另有 2 题修订结果未通过校验，均保留了回答。</p>
        <p>两档均检索项目资料、核对引用位置并检查可识别的算式。严格档可能增加费用，审核有分歧时保留可用回答。每档仅测一轮，不能推断其他版本的表现。</p>
      </details>
      <div className="agent-foot">基于同一批合成论文全文。推荐仅供参考，不会自动切换档位。</div>
    </dialog>
  </div>;
}
