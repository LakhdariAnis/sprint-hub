// hubd's `GET /now` (906): the one call behind the Now screen.
export type Lane = {
  lane: string
  project: string
  name: string
  mode: 'with-me' | 'alone'
  goal: string
  workspace: number | null
  state: 'idle' | 'outside shift' | 'running' | 'asks' | 'waits' | 'needs you' | 'stopped' | 'at goal'
  step?: string
  reason?: string
  current: { step: string; title: string; state: string; tasks: [number, number]; minutes: number; median: number; needs?: string | null } | null
  next: { step: string; title: string; how: string }[]
  sprint?: number // set: the card of a parallel sprint's own queue (1205), beside the day plan
  waiting?: string | null // why its next step waits, in hubd's words (1406)
}
type At = { project: string; step: string }
// The PC: GB the runs count as taken and GB free (null: not read), what runs and what waits (1406).
export type Room = { used: number; free: number | null; running: At[]; waiting: (At & { reason: string })[] }
export type Choice = 'auto' | 'away' | 'laptop'
export type Profile = { choice: Choice; now: 'away' | 'laptop'; gb: number }
// The @ lane (1010): what waits in the Internship project. `folder` is where Enter opens Mails; `command` is the first mail in To send (the hub never sends: `c` copies it).
export type MailLane = { project: string; check: number; send: number; reply: number; why: string; folder: 'to-check' | 'to-send' | 'replies'; command: string | null; file: string | null }
export type Need = { kind: 'check' | 'question' | 'permission' | 'account' | 'needs you' | 'stopped' | 'mail'; lane: string | null; project: string; step: string | null; title: string | null; why: string; action: 'check' | 'answer' | 'open' | 'start'; since: string; mail?: MailLane; sprint?: number | null }
export type SquareItem = { lane: string; project: string; step: string; state: string; checked: boolean }
export type NowView = {
  version: number
  day: { date: string; started: boolean; shift: 'day' | 'night' | null; ends: string | null; left: number | null; next_shift: string | null; shifts: [string, string][] }
  start: boolean
  steps: { done: number; planned: number; items: SquareItem[] }
  strip: { lane: string; project: string; from: string; to: string }[]
  lanes: Lane[]
  parallel?: (Omit<Lane, 'lane'> & { lane: string | null; sprint: number })[] // absent from an older hubd, as `two`
  two?: string[] // the projects with two sprints running
  needs: Need[]
  mail: MailLane | null
  room?: Room // absent from an older hubd, as `profile`
  profile?: Profile
}

// The cards of Now in order: each lane of the started day, then its parallel sprints; those of a project with no lane last.
export function cardsOf(v: NowView): Lane[] {
  const lanes = v.day.started ? v.lanes : []
  const par: Lane[] = (v.parallel ?? []).map((p) => ({ ...p, lane: p.lane ?? '·' }))
  return [...lanes.flatMap((l) => [l, ...par.filter((p) => p.project === l.project)]), ...par.filter((p) => !lanes.some((l) => l.project === p.project))]
}
export const cardKey = (l: Lane) => `${l.project}/${l.sprint ?? ''}`

// The lane would go on, but its step has a need still open (1113).
export const waitsOnNeed = (l: Lane) => !!l.current?.needs && (l.state === 'idle' || l.state === 'outside shift')

// Colour and words of a lane's state; `min` is the minutes its step has run.
export function stateOf(l: Lane): { text: string; color: string; live: boolean } {
  const min = l.current?.minutes ?? 0
  if (l.waiting && !['running', 'asks', 'stopped'].includes(l.state)) return { text: 'Waiting for room', color: 'var(--m)', live: false }
  if (waitsOnNeed(l)) return { text: 'Waits for a step', color: 'var(--y)', live: false }
  switch (l.state) {
    case 'running': return { text: `Agent running · ${fmtMin(min)}`, color: 'var(--b)', live: true }
    case 'asks': return { text: 'Asks you', color: 'var(--ac)', live: true }
    case 'waits': return { text: 'Waits for you to check', color: 'var(--y)', live: false }
    case 'needs you': return { text: 'Needs you', color: 'var(--o)', live: false }
    case 'stopped': return { text: l.reason === 'paused' ? 'Paused' : `Stopped${l.reason ? `: ${l.reason}` : ''}`, color: 'var(--r)', live: false }
    case 'at goal': return { text: 'At its goal', color: 'var(--g)', live: false }
    case 'outside shift': return { text: 'Waits for the next shift', color: 'var(--fg2)', live: false }
    default: return { text: 'Idle', color: 'var(--fg2)', live: false }
  }
}

// 45 → "45 min", 130 → "2 h 10": a step doing for days (demo data) stays readable.
export function fmtMin(m: number): string {
  if (m < 100) return `${Math.round(m)} min`
  const h = Math.floor(m / 60)
  return h >= 100 ? `${Math.round(h / 24)} d` : `${h} h ${String(Math.round(m % 60)).padStart(2, '0')}`
}

// The ring of a lane: how far its step is into the usual time, 0..1 (full when it passed it).
export const ringOf = (l: Lane) => (l.current && l.current.median > 0 ? Math.min(l.current.minutes / l.current.median, 1) : 0)

// "3 min ago" from an ISO time hubd wrote without a zone.
export function agoOf(since: string, now = Date.now()): string {
  const m = Math.max(0, Math.round((now - new Date(since).getTime()) / 60000))
  return m < 1 ? 'just now' : m < 90 ? `${m} min ago` : `${Math.round(m / 60)} h ago`
}

// The step a lane's `o` opens: the one it is on, else the next in the lane.
export const stepOf = (l: Lane) => l.current?.step ?? l.next[0]?.step ?? null

// `s`: what starting the lane's next step does, or why it cannot (the status line says it).
export function startWhy(l: Lane): string | null {
  const nx = l.next[0]
  if (!nx) return `${l.lane} has nothing left to start`
  if (l.state === 'running' || l.state === 'asks') return `${l.lane} is running: ${nx.step} starts ${nx.how === 'auto' ? 'by itself when it ends' : nx.how}`
  if (l.state === 'waits') return `${l.lane} waits for you: check ${l.current?.step} and ${nx.step} starts`
  if (l.state === 'at goal') return `${l.lane} is at its goal`
  return null
}

// The Needs-you action's label and the key that does it.
export const actLabel = (n: Need) => n.mail ? { 'to-check': 'Check mails', 'to-send': 'Send mails', replies: 'Read replies' }[n.mail.folder] : (n.action === 'check' ? 'Check' : n.action === 'answer' ? 'Answer' : 'Open') + ` ${n.step}`
export const stepHash = (p: string, id: string) => `#/steps/${encodeURIComponent(p)}/${encodeURIComponent(id)}`

// Who a need is from and what happened; the sprint only when the project has two running (1205).
const DID: Partial<Record<Need['kind'], string>> = { question: 'asks', check: 'finished', stopped: 'stopped' }
export const needName = (n: Need) => `${n.project} · ${n.sprint ? `sprint ${n.sprint} · ` : ''}${n.step} ${DID[n.kind] ?? 'needs you'}`

// The strip of the day: each span as wide as it lasted, in the order they happened.
export function stripBars(v: NowView): { lane: string; project: string; w: number }[] {
  const mins = (t: string) => new Date(t).getTime() / 60000
  return v.strip.map((s) => ({ lane: s.lane, project: s.project, w: Math.max(mins(s.to) - mins(s.from), 1) }))
}
