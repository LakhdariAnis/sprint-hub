// The Internship project's mails (1005): what hubd's /internship routes give, and the writes of y and s.
export type Mail = { folder: string; file: string; followup: boolean; to: string; subject: string; row: number | null; attachments: string[]; command: string; body?: string }
export type Row = { cells: Record<string, string>; application?: boolean; lead?: boolean }
export type Tracker = { rows: Row[] }

// As in send_mail.py: where a mail is is the folder it sits in.
export const FOLDERS: { id: string; name: string; empty: string }[] = [
  { id: 'to-check', name: 'To check', empty: 'Nothing to check. Drafts land here.' },
  { id: 'to-send', name: 'To send', empty: 'Nothing to send. Mails you check land here.' },
  { id: 'sent', name: 'Sent', empty: 'Nothing sent yet.' },
  { id: 'replies', name: 'Replies', empty: 'No replies saved yet.' },
]

const get = (url: string) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(`hubd answered ${r.status}`))))
export const loadMails = (): Promise<Mail[]> => get('/internship/mails')
export const loadTracker = (): Promise<Tracker> => get('/internship/tracker')
export const loadMail = (m: Pick<Mail, 'folder' | 'file'>): Promise<Mail> => get(`/internship/mails/${m.folder}/${m.file}`)

// The company of a mail: its tracker row's, else the address it goes to.
export const companyOf = (m: Mail, t: Tracker | null) => (m.row !== null && t?.rows[m.row]?.cells.company) || m.to

// `y` (`checked`) or `s` (`sent`) on one mail; hubd's reason (409: "not in sent-log yet"…) when it refuses, else null.
export async function mark(m: Pick<Mail, 'file'>, what: 'checked' | 'sent'): Promise<string | null> {
  try {
    const r = await fetch(`/internship/mails/${m.file}/${what}`, { method: 'POST' })
    if (r.ok) return null
    const reply = await r.json().catch(() => null)
    return typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`
  } catch {
    return 'Cannot reach hubd'
  }
}

// Mails are plain text where a line end is a real break ("Kind regards," / name) and lines are not hard-wrapped: markdown would join them. A line end becomes a paragraph end, except before a list item.
export const readable = (body: string) => body.replace(/([^\n])\n(?!\n|\s*(?:[-*] |\d+\. ))/g, '$1\n\n')

// Applications and Leads (1006): rows of tracker.csv, each with its index there (what PATCH /internship/tracker/<row> takes).
export type Entry = { i: number; cells: Record<string, string> }
const entries = (t: Tracker | null, keep: (r: Row) => boolean): Entry[] => (t?.rows ?? []).flatMap((r, i) => (keep(r) ? [{ i, cells: r.cells }] : []))

// Forms and portals: no email to write to. Dropped, rejected and closed rows only with `all`. Soonest deadline first, none last.
export const applications = (t: Tracker | null, all: boolean): Entry[] =>
  entries(t, (r) => !!r.application && (all || !!r.lead)).sort((a, b) => (a.cells.deadline || '9999').localeCompare(b.cells.deadline || '9999') || a.i - b.i)

// The chance columns of the grid, best first; an empty (or unknown) chance is "?".
export const CHANCES = ['good', 'medium', 'low-med', 'low', '']
export const chanceOf = (e: Entry) => (CHANCES.includes(e.cells.chance) ? e.cells.chance : '')
export const fitOf = (e: Entry) => Math.max(0, Math.min(5, Math.round(Number(e.cells.fit_1to5)) || 0))

// Leads: every open row, best first: fit, then chance.
export const leads = (t: Tracker | null, all: boolean): Entry[] =>
  entries(t, (r) => all || !!r.lead).sort((a, b) => fitOf(b) - fitOf(a) || CHANCES.indexOf(chanceOf(a)) - CHANCES.indexOf(chanceOf(b)) || a.i - b.i)

// `←` is a better chance, `→` a worse one; no chance yet: either lands on medium. Null at the end of the scale.
export function chanceStep(now: string, d: number): string | null {
  const at = CHANCES.indexOf(now)
  if (at < 0 || now === '') return 'medium'
  const to = at + d
  return to < 0 || to > 3 ? null : CHANCES[to]
}

// Days from `today` (a date) to `deadline` (YYYY-MM-DD), whole days; null without a valid one.
export function daysTo(deadline: string, today = new Date()): number | null {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(deadline)) return null
  const [y, m, d] = deadline.split('-').map(Number)
  return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())) / 864e5)
}

// Every status the file uses, for the `s` menu (hubd accepts those only).
export const statuses = (t: Tracker | null) => [...new Set((t?.rows ?? []).map((r) => (r.cells.status ?? '').trim()).filter(Boolean))]

// `←→`, `s`, `f` on one row; hubd's reason (409: the file changed…) when it refuses, else null.
export async function edit(e: Entry, changes: { status?: string; chance?: string; follow_up_date?: string }): Promise<string | null> {
  try {
    const r = await fetch(`/internship/tracker/${e.i}`, { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ company: e.cells.company, role: e.cells.role, ...changes }) })
    if (r.ok) return null
    const reply = await r.json().catch(() => null)
    return typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`
  } catch {
    return 'Cannot reach hubd'
  }
}

// Search runs (1007): one table row of search-log.md, newest first as the file is.
export type Search = { date: string; what: string; new: string }
export const loadSearches = (): Promise<Search[]> => get('/internship/searches')

// The date cell reads `2026-12-07 (2) (posted jobs, Sonnet)`: the day and run number, then the label in the second parenthesis.
export function runDate(s: Search): { day: string; label: string } {
  const m = /^(\d{4}-\d{2}-\d{2}(?: \(\d+\))?)\s*(?:\((.*)\))?\s*$/.exec(s.date)
  return m ? { day: m[1], label: m[2] ?? '' } : { day: s.date, label: '' }
}

// "What was new" in one line: its first sentence ("3 added: A, B, C."), cut where a name ends.
export const newLine = (s: Search) => s.new.split(/\.\s/)[0].replace(/\.$/, '')

// `r` on Search runs (1115): the search runs on claude.ai, with a prompt hubd builds from the folder.
export const CLAUDE_AI = 'https://claude.ai/new'
export const loadSearchPrompt = (): Promise<string> => get('/internship/searches/prompt').then((r) => r.prompt)

// What `c` puts in the box of a New chat there; Anis pastes the results below it.
export const CHECK_PROMPT = 'Check these search results against tracker.csv: open each link, drop duplicates, add the good ones as SEARCH.md says, and log the run in search-log.md.\n\nResults:\n\n'

// Replies (1009): the check-replies suggestions, `old → new`; `answered` is the day of its `- done:` line.
export type Reply = { id: string; file: string; line: number; company: string; row: number; sender: string; date: string; says: string; old: string; new: string; follow_up_date: string; state: string; answered: string }
export type Replies = { replies: Reply[]; errors: { file: string; line: number; error: string }[] }
export const loadReplies = (): Promise<Replies> => get('/internship/replies')

// `y` (confirm: the tracker row changes) or `n` (skip) on one suggestion; hubd's reason (409: the row changed since) when it refuses, else null.
export async function answer(r: Pick<Reply, 'id'>, what: 'confirm' | 'skip'): Promise<string | null> {
  try {
    const res = await fetch(`/internship/replies/${r.id}/${what}`, { method: 'POST' })
    if (res.ok) return null
    const reply = await res.json().catch(() => null)
    return typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${res.status}`
  } catch {
    return 'Cannot reach hubd'
  }
}

// `r` on Mails (1115): today's check-replies step, made if needed and started unless it has run or runs already.
// Gives the step's hash to open, or hubd's reason.
export async function checkReplies(project: string): Promise<{ hash: string } | { why: string }> {
  const why = async (r: Response) => {
    const reply = await r.json().catch(() => null)
    return { why: typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}` }
  }
  try {
    const made = await fetch(`/internship/replies/step?day=${dayOf()}`, { method: 'POST' })
    if (!made.ok) return why(made)
    const step = await made.json()
    const at = `${encodeURIComponent(project)}/${encodeURIComponent(step.step)}`
    if (step.state === 'todo') {
      const started = await fetch(`/steps/${at}/start`, { method: 'POST' })
      if (!started.ok) return why(started)
    }
    return { hash: `#/steps/${at}` }
  } catch {
    return { why: 'Cannot reach hubd' }
  }
}

// The local day, YYYY-MM-DD, as hubd writes it in `- done:`.
export const dayOf = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
