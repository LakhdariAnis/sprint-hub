// "report, 14:32", on another day "report, 24 Dec 14:32" (1705). `at`: hubd's local time.
export function reportText(at: string, now = new Date()) {
  const d = new Date(at)
  const day = d.toDateString() === now.toDateString() ? '' : `${d.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })} `
  return `report, ${day}${at.slice(11, 16)}`
}

// The client report of a sprint (811a's route, 811b's PUT).
export type Rep =
  | { exists: false; writing: boolean; client: string }
  | { exists: true; writing: boolean; client: string; text: string; written_at: string | null; edited: boolean; cost: number | null }

const url = (project: string, sprint: number) => `/projects/${encodeURIComponent(project)}/sprints/${sprint}/report`
const why = async (r: Response) => ((await r.json().catch(() => null))?.detail as string | undefined) ?? `hubd answered ${r.status}`

// null: the project has no `client:` (409), so no Report tab.
export async function readReport(project: string, sprint: number): Promise<Rep | null> {
  const r = await fetch(url(project, sprint))
  return r.ok ? r.json() : null
}

// An error text, or '' when done. `force`: Anis's edits are lost.
export async function writeReport(project: string, sprint: number, force: boolean): Promise<string> {
  const r = await fetch(url(project, sprint) + (force ? '?force=true' : ''), { method: 'POST' }).catch(() => null)
  return !r ? 'hubd is not running' : r.ok ? '' : why(r)
}

export async function saveReport(project: string, sprint: number, text: string): Promise<string> {
  const r = await fetch(url(project, sprint), { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ text }) }).catch(() => null)
  return !r ? 'hubd is not running' : r.ok ? '' : why(r)
}

// What the approve panel says about it (810): not a work project = no line.
export const reportLine = (rep: Rep | null) => (!rep ? null : !rep.exists ? 'not written' : rep.edited ? 'edited' : 'written')
