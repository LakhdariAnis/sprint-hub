import { fmtHours } from './steps'
// The week view and the project ETA, both read from the `## Sprints` tables (GET /week, GET /projects/<id>/eta).
export type WeekSprint = { project: string; name: string; sprint: number; goal: string; status: string; steps_done: number; steps_total: number; planned: number | null; hours_done: number }
export type Week = { week: string; monday: string; sunday: string; days_left: number; tracks: Record<'work' | 'personal', WeekSprint[]>; warnings: string[] }
export type Eta = {
  data: boolean; sprints: number; hours: number; raw_hours: number
  factor: number; factor_sprints: number; factor_from: 'project' | 'track' | 'none'
  week: string | null; sunday: string | null
  flags: { sprint: number; kind: 'overdue' | 'wrong_week'; text: string }[]
  // Each sprint's status in the project's sprint table, by number.
  status: Record<string, string>
}

export const loadWeek = (): Promise<Week> => fetch('/week').then((r) => r.json())
export const loadEta = (project: string): Promise<Eta> => fetch(`/projects/${encodeURIComponent(project)}/eta`).then((r) => r.json())

const hours = (h: number) => String(+h.toFixed(1))
// `5 sprints, ~31 h, done 2026-W49 (Sun 2026-12-06)`: what the Project screen shows.
export function etaLine(e: Eta): string {
  if (!e.data) return 'No sprint table, no estimate.'
  if (!e.sprints) return 'No open sprints.'
  const n = `${e.sprints} ${e.sprints === 1 ? 'sprint' : 'sprints'}, ~${hours(e.hours)} h`
  return e.week && e.sunday ? `${n}, done ${e.week} (Sun ${e.sunday})` : `${n}, no week planned yet`
}
// The factor next to it: the raw hours, what they were multiplied by, and where the factor comes from.
export function factorNote(e: Eta): string {
  if (!e.data || !e.sprints) return ''
  if (e.factor_from === 'none') return 'no closed sprint with recorded hours: factor 1.0'
  const of = `${e.factor_sprints} closed ${e.factor_sprints === 1 ? 'sprint' : 'sprints'}${e.factor_from === 'track' ? ' of the track' : ''}`
  return `${hours(e.raw_hours)} h planned × ${e.factor} (${of})`
}

// What closing a sprint does (GET) or did (POST); a refusal throws hubd's reason.
export type Close = {
  sprint: number; planned: number | null; hours: Record<string, number>; no_time: string[]; own_hours: number | null; own_sum: number; own_from: string | null; own_to: string | null; own_days: number; actual: number
  moved: string[]; next: number; next_status: string | null; factor: number; factor_sprints: number; factor_from: 'project' | 'track' | 'none'
}
async function closeCall(project: string, n: number, own: number | null, write: boolean): Promise<Close> {
  const url = `/projects/${encodeURIComponent(project)}/sprints/${n}/close`
  const r = write
    ? await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ own_hours: own }) })
    : await fetch(own === null ? url : `${url}?own_hours=${own}`)
  const reply = await r.json().catch(() => null)
  if (!r.ok) throw new Error(typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`)
  return reply
}
export const previewClose = (project: string, n: number, own: number | null) => closeCall(project, n, own, false)
export const closeSprint = (project: string, n: number, own: number | null) => closeCall(project, n, own, true)

// What approving a sprint does (GET) or did (POST, 809); a refusal (not ready, conflict) throws hubd's reason.
export type ApprovePlan = { base: string; branch: string; ready: boolean; why: string | null; commits: string[]; close: Close }
export type Approved = { base: string; branch: string; commit: string; close: Close }
async function approveCall<T>(project: string, n: number, own: number | null, write: boolean): Promise<T> {
  const url = `/projects/${encodeURIComponent(project)}/sprints/${n}/approve`
  const r = write
    ? await fetch(url, { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ own_hours: own }) })
    : await fetch(own === null ? url : `${url}?own_hours=${own}`)
  const reply = await r.json().catch(() => null)
  if (!r.ok) throw new Error(typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`)
  return reply
}
export const previewApprove = (project: string, n: number, own: number | null) => approveCall<ApprovePlan>(project, n, own, false)
export const approveSprint = (project: string, n: number, own: number | null) => approveCall<Approved>(project, n, own, true)

// The "your hours" box of the close and approve panels (905): filled once with the own time of the day files over the sprint's dates; the line says where it came from.
export const ownFilled = (c: Close) => (c.own_sum > 0 ? String(c.own_sum) : '')
export function ownSource(c: Close, typed: boolean): string {
  if (!c.own_from) return 'No run in this sprint yet: no days to add up.'
  const span = c.own_from === c.own_to ? c.own_from : `${c.own_from} to ${c.own_to}`
  if (!c.own_days) return `No own time recorded in the day files, ${span}.`
  const days = `${c.own_days} ${c.own_days === 1 ? 'day' : 'days'}`
  return typed ? `Day files add up to ${fmtHours(c.own_sum)} h (${days}, ${span}). You changed it.` : `From your day files: ${fmtHours(c.own_sum)} h over ${days}, ${span}. You can change it.`
}
