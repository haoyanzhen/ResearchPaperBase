// A separate persistent entry per editor keeps simultaneous tabs' drafts independent.
// The tab's pointer is only a recovery hint. Callers must authorize the chapter first.
export type LocalChapterDraft = {id: string; base: string; markdown: string; at: number};

export function chapterDrafts(key: string): LocalChapterDraft[] {
  const prefix = key + ':';
  const records: LocalChapterDraft[] = [];
  for (const name of Object.keys(localStorage)) {
    if (!name.startsWith(prefix)) continue;
    try {
      const record = JSON.parse(localStorage.getItem(name) ?? 'null');
      if (record && prefix + record.id === name && typeof record.base === 'string' &&
          typeof record.markdown === 'string' && typeof record.at === 'number') records.push(record);
    } catch { /* Invalid local state cannot become an editor input. */ }
  }
  return records.sort((a,b) => b.at - a.at);
}

export function persistChapterDraft(key: string, record: LocalChapterDraft) {
  localStorage.setItem(key + ':' + record.id, JSON.stringify(record));
  sessionStorage.setItem(key, JSON.stringify(record));
}

export function forgetChapterDraft(key: string, record: LocalChapterDraft | null) {
  // A concurrently updated branch still belongs to its writer.
  if (record && localStorage.getItem(key + ':' + record.id) === JSON.stringify(record))
    localStorage.removeItem(key + ':' + record.id);
  sessionStorage.setItem(key, 'saved');
}

export function purgeChapterDrafts(prefix: string) {
  for (const storage of [localStorage, sessionStorage]) {
    for (const key of Object.keys(storage)) {
      if (key === prefix.slice(0, -1) || key.startsWith(prefix)) storage.removeItem(key);
    }
  }
}

// A duplicated tab can inherit the entire sessionStorage, including a pointer.
// Only a live document's lock proves that it may update a persistent branch.
// Without Web Locks recovered branches use copy-on-write.
export class DraftEditor {
  private release: (() => void) | undefined;
  private current: string | null = null;
  private serial = 0;

  async claim(id: string): Promise<boolean> {
    if (this.current === id) return true;
    this.close();
    if (!navigator.locks) return false;
    const serial = this.serial;
    return new Promise<boolean>(resolve => {
      void navigator.locks.request('rpb-review-draft-' + id, {ifAvailable:true}, async lock => {
        if (!lock || serial !== this.serial) { resolve(false); return; }
        this.current = id;
        await new Promise<void>(release => { this.release = release; resolve(true); });
      }).catch(() => resolve(false));
    });
  }

  close() { this.serial++; this.release?.(); this.release = undefined; this.current = null; }
}

export function tabChapterDraft(key: string): LocalChapterDraft | null {
  try {
    const saved = JSON.parse(sessionStorage.getItem(key) ?? 'null');
    return saved && typeof saved.id === 'string' && typeof saved.base === 'string' &&
      typeof saved.markdown === 'string' && typeof saved.at === 'number' ? saved : null;
  } catch { return null; }
}
