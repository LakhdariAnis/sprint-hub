// hubd's `GET /push` row (night push, 812) and the calls behind the Push panel.
export type PushRow = { project: string; base: string; upstream: string | null; ahead: number; behind: number; commits: string[]; more: number; can_push: boolean; reason: string | null }
// `POST /push` row: the state after the push, with how it went.
export type PushDone = PushRow & { pushed: boolean; error: string | null }

const reason = async (r: Response) => {
  const body = await r.json().catch(() => null)
  return typeof body?.detail === 'string' ? body.detail : `hubd answered ${r.status}`
}

export const loadPushes = (): Promise<PushRow[]> => fetch('/push').then((r) => (r.ok ? r.json().then((b) => b.projects) : Promise.reject(r.status)))

// One project: its new row, or the git error line.
export async function pushOne(project: string): Promise<{ row?: PushRow; error?: string }> {
  try {
    const r = await fetch(`/projects/${encodeURIComponent(project)}/push`, { method: 'POST' })
    return r.ok ? { row: await r.json() } : { error: await reason(r) }
  } catch {
    return { error: 'Cannot reach hubd' }
  }
}

export async function pushAll(): Promise<{ rows?: PushDone[]; error?: string }> {
  try {
    const r = await fetch('/push', { method: 'POST' })
    return r.ok ? { rows: (await r.json()).projects } : { error: await reason(r) }
  } catch {
    return { error: 'Cannot reach hubd' }
  }
}

export const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? '' : 's'}`
export const canPush = (rows: PushRow[]) => rows.filter((r) => r.can_push)
// The confirm texts.
export const askOne = (r: PushRow) => `Push ${plural(r.ahead, 'commit')} of ${r.project} to ${r.upstream}?`
export const askAll = (rows: PushRow[]) => `Push ${rows.map((r) => `${plural(r.ahead, 'commit')} of ${r.project} to ${r.upstream}`).join(', ')}?`
// The Today line: projects with something to push (a reason such as "behind" still counts, the push is not done).
export const todayLine = (rows: PushRow[]) => (rows.length ? `${plural(rows.length, 'project')} not pushed · P` : '')
