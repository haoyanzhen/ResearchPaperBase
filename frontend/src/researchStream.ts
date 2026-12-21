export type EndpointMention = { endpoint: "source" | "target"; entity_id:string; mention_id:string; identity_status:"model_asserted_local"; text_revision_id:string; chunk_id:string; start_offset:number; end_offset:number; quote:string };
export type Evidence = { asset_kind?: string; direction?: "undirected" | "directed"; target?: {fragment_id?: string | null}; origin_evidence_id?: string | null; excerpt?: string; source_pages?: number[]; source_slides?: number[]; endpoint_mentions?: EndpointMention[]; id: string; project_id: string; knowledge_version_id: string; asset_id: string; text_source_kind: string; locator: { start_offset?: number; end_offset?: number } | null };
export type ResearchTask = { stage?: string; task_id: string; attempt_id: string; project_id: string; knowledge_version_id: string; target: {type: string; id: string}; execution_status: string; event_cursor: string; status_url: string; events_url: string; partial_result_ref: {url: string} | null; warnings: {code: string; message: string}[]; material_use_notices: {reason: string; message: string}[] };
export type Output = { task_id: string; attempt_id: string; text: string; text_length_chars: number; execution_status: string; event_cursor: string; citations: Evidence[]; warnings: {code: string; message: string}[]; material_use_notices: {reason: string; message: string}[] };
export type Buffer = { stage?: string; text: string; status: string; citations: Evidence[]; warnings: {code: string; message: string}[]; notices: {reason: string; message: string}[] };
type Envelope = { event_id: string; sequence: number; task_id: string; attempt_id: string; project_id: string; knowledge_version_id: string; target: {type: string; id: string}; payload: Record<string, unknown> };
export const terminal = (status: string) => ['succeeded', 'failed', 'cancelled'].includes(status);

export function assertIdentity(task: ResearchTask, other: Pick<ResearchTask, 'task_id' | 'attempt_id' | 'project_id' | 'knowledge_version_id' | 'target'>) {
  if (['task_id', 'attempt_id', 'project_id', 'knowledge_version_id'].some(key => task[key as keyof ResearchTask] !== other[key as keyof typeof other]) || task.target.id !== other.target.id || task.target.type !== other.target.type) throw new Error('研究流身份不匹配');
}

export class ResearchBuffer {
  private seen = new Set<string>();
  private sequence = 0;
  value: Buffer;
  constructor(readonly task: ResearchTask, snapshot?: Output) {
    if (snapshot && (snapshot.task_id !== task.task_id || snapshot.attempt_id !== task.attempt_id || [...snapshot.text].length !== snapshot.text_length_chars)) throw new Error('研究快照不一致');
    this.value = { stage: task.stage, text: snapshot?.text ?? '', status: snapshot?.execution_status ?? task.execution_status, citations: snapshot?.citations ?? [], warnings: snapshot?.warnings ?? task.warnings, notices: snapshot?.material_use_notices ?? task.material_use_notices };
    this.value.citations.forEach(ref => this.checkCitation(ref));
  }
  private checkCitation(ref: Evidence) {
    if (ref.project_id !== this.task.project_id || ref.knowledge_version_id !== this.task.knowledge_version_id) throw new Error('引用版本不匹配');
  }
  apply(kind: string, event: Envelope, frameId: string) {
    assertIdentity(this.task, event);
    if (!event.event_id || event.event_id !== frameId || !Number.isInteger(event.sequence) || event.sequence < 1) throw new Error('无效研究事件');
    if (this.seen.has(event.event_id)) return false;
    if (event.sequence <= this.sequence) throw new Error('研究事件乱序');
    const payload = event.payload;
    if (kind === 'delta') {
      if (typeof payload.text !== 'string') throw new Error('无效文本增量');
      let citations = this.value.citations;
      if (payload.answer_citations !== undefined) {
        if (!Array.isArray(payload.answer_citations)) throw new Error('无效回答引用');
        citations = payload.answer_citations.map((ref: Evidence) => {
          if (!ref || typeof ref.id !== 'string') throw new Error('无效引用');
          this.checkCitation(ref);
          return ref;
        });
      }
      this.value = {...this.value, text: this.value.text + payload.text, citations};
    } else if (kind === 'citation') {
      const ref = payload.citation_ref as Evidence;
      if (!ref || typeof ref.id !== 'string') throw new Error('无效引用');
      this.checkCitation(ref);
      this.value = {...this.value, citations: [...this.value.citations.filter(c => c.id !== ref.id), ref]};
    } else if (kind === 'status' || kind === 'done') {
      if (typeof payload.execution_status !== 'string' || (kind === 'done' && !terminal(payload.execution_status))) throw new Error('无效状态事件');
      this.value = {...this.value, status: payload.execution_status,
        stage: typeof payload.stage === 'string' ? payload.stage : this.value.stage};
    } else if (kind === 'warning') {
      if (typeof payload.code !== 'string' || typeof payload.message !== 'string') throw new Error('无效提示');
      this.value = {...this.value, warnings: [...this.value.warnings, {code: payload.code, message: payload.message}]};
    } else if (kind !== 'error') throw new Error('未知研究事件');
    this.seen.add(event.event_id); this.sequence = event.sequence;
    return true;
  }
}

export async function followResearch(task: ResearchTask, actor: string, api: <T>(url: string, init?: RequestInit) => Promise<T>, signal: AbortSignal, update: (value: Buffer) => void, refresh: () => void) {
  for (let retry = 0; retry < 4 && !signal.aborted; retry++) {
    try {
      const current = await api<ResearchTask>(task.status_url, {signal, headers: {'X-Expected-Actor': actor}});
      if (signal.aborted) return;
      assertIdentity(task, current);
      const output = current.partial_result_ref ? await api<Output>(current.partial_result_ref.url, {signal, headers: {'X-Expected-Actor': actor}}) : undefined;
      if (signal.aborted) return;
      const buffer = new ResearchBuffer(current, output);
      update(buffer.value);
      if (terminal(buffer.value.status) || buffer.value.status === 'waiting_user') { refresh(); return; }
      const cursor = output?.event_cursor ?? current.event_cursor;
      const response = await fetch(current.events_url + '?after_event_id=' + encodeURIComponent(cursor), {signal, headers: {'X-Expected-Actor': actor}, credentials: 'same-origin'});
      if (!response.ok) {
        const body = await response.json();
        throw Object.assign(new Error('事件连接失败'), body.error, {status: response.status});
      }
      if (!response.body) throw new Error('缺少事件流');
      const reader = response.body.getReader(), decoder = new TextDecoder();
      let pending = '';
      try {
        while (!signal.aborted) {
          const part = await reader.read();
          pending += decoder.decode(part.value, {stream: !part.done});
          if (pending.length > 2_000_000) throw new Error('事件帧过长');
          let end: number;
          while ((end = pending.indexOf('\n\n')) >= 0) {
            const frame = pending.slice(0, end); pending = pending.slice(end + 2);
            const lines = frame.split('\n');
            const id = lines.find(line => line.startsWith('id: '))?.slice(4);
            if (!id) continue;
            const kind = lines.find(line => line.startsWith('event: '))?.slice(7) ?? '';
            const data = lines.filter(line => line.startsWith('data: ')).map(line => line.slice(6)).join('\n');
            if (signal.aborted) return;
            if (buffer.apply(kind, JSON.parse(data), id)) update(buffer.value);
            if (kind === 'status') refresh();
            if (terminal(buffer.value.status) || buffer.value.status === 'waiting_user') { refresh(); return; }
          }
          if (part.done) throw new Error('研究连接中断');
        }
      } finally { await reader.cancel(); }
    } catch (error) {
      if (signal.aborted) return;
      const code = (error as {code?: string}).code;
      if (code?.startsWith('AUTH_') || code === 'PERMISSION_RESOURCE_UNAVAILABLE' || retry === 3) throw error;
      await new Promise(resolve => setTimeout(resolve, 500));
    }
  }
}
