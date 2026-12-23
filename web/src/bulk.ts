import type { Step } from './steps'

// hubd's `GET /projects/<p>/bulk`, also the `bulk` event.
// The top fields are the project's normal queue; `parallel`: each parallel sprint's own (1204), absent from an older hubd.
export type Bulk = { queue: string[]; running: string | null; sprint: number | null; stopped: { step: string; reason: string } | null; waiting?: { step: string; reason: string } | null; parallel?: Record<string, Bulk> }

// A queue is going while a step runs from it or steps wait.
export const going = (b: Bulk | undefined) => !!b && (!!b.running || b.queue.length > 0)

// The queues with something to show (going or stopped), the normal one first. `parallel`: the sprint whose own queue it is.
export type Line = { parallel: number | null; b: Bulk }
export const lines = (b: Bulk | undefined): Line[] =>
  [...(b ? [{ parallel: null, b }] : []), ...Object.entries(b?.parallel ?? {}).map(([n, q]) => ({ parallel: Number(n), b: q }))]
    .filter((l) => going(l.b) || l.b.stopped)

// `803` < `811a` < `811b` < `x1`: the number first, then the text (hubd's `id_order`).
const order = (id: string): [number, string] => [Number(/^\d+/.exec(id)?.[0] ?? 2 ** 30), id]
const byId = (a: Step, b: Step) => order(a.step)[0] - order(b.step)[0] || (a.step < b.step ? -1 : a.step > b.step ? 1 : 0)

// What a queue would run: the todo steps of the lowest sprint in id order, up to the first `Bulk: no`, `by: me` or blocked step (hubd's `_bulk_list`).
export type Plan = { run: Step[]; ender: { step: Step; reason: string; blocked?: boolean } | null }
// The sprints with a todo step, lowest first: the first is the default.
export const sprintsWithTodo = (steps: Step[]): number[] =>
  [...new Set(steps.filter((s) => s.state === 'todo' && s.sprint !== null).map((s) => s.sprint!))].sort((a, b) => a - b)

// The sprints `B` can start now: with a todo step and a free queue (a parallel sprint has its own).
export function startable(b: Bulk | undefined, steps: Step[], parallel: number[]): number[] {
  const taken = lines(b).filter((l) => going(l.b)).map((l) => l.b.sprint)
  return sprintsWithTodo(steps).filter((n) => !taken.includes(n) && !going(parallel.includes(n) ? b?.parallel?.[n] : b))
}

// Why `B` has nothing to offer beside the queue that goes: a waiting sprint is not parallel, and what to do about it.
export function besideHint(b: Bulk | undefined, steps: Step[], parallel: number[]): string {
  const taken = lines(b).filter((l) => going(l.b)).map((l) => l.b.sprint)
  const n = sprintsWithTodo(steps).find((x) => !taken.includes(x) && !parallel.includes(x))
  if (n === undefined) return ''
  return steps.some((s) => s.sprint === n && (s.state !== 'todo' || s.runs.length))
    ? `Sprint ${n} cannot run beside it: it has started, so it can no longer be marked parallel.`
    : `Sprint ${n} is not parallel. To run it beside this queue, mark it first: select it on this page and press m.`
}

export function plan(steps: Step[], pick?: number): Plan {
  const todo = steps.filter((s) => s.state === 'todo' && s.sprint !== null)
  if (!todo.length) return { run: [], ender: null }
  const sprint = pick ?? Math.min(...todo.map((s) => s.sprint!))
  const run: Step[] = []
  for (const s of todo.filter((x) => x.sprint === sprint).sort(byId)) {
    const reason = s.by === 'me' ? 'by: me, Anis ticks it' : s.bulk_no
    if (reason) return { run, ender: { step: s, reason } }
    // A need queued before it is merged by then; its part of `blocked_why` no longer counts.
    if (s.blocked_by?.some((n) => !run.some((r) => r.step === n))) {
      const why = (s.blocked_why ?? `needs ${s.blocked_by.join(', ')}`).split('; ').filter((part) => !run.some((r) => part.startsWith(`needs ${r.step} `)))
      return { run, ender: { step: s, reason: why.join('; '), blocked: true } }
    }
    run.push(s)
  }
  return { run, ender: null }
}

const url = (project: string) => `/projects/${encodeURIComponent(project)}/bulk`
const reason = async (r: Response) => {
  const body = await r.json().catch(() => null)
  return typeof body?.detail === 'string' ? body.detail : `hubd answered ${r.status}`
}

export const loadBulk = (project: string): Promise<Bulk> => fetch(url(project)).then((r) => (r.ok ? r.json() : Promise.reject(r.status)))

// Each todo step's size and what it means now (1406); none from an older hubd.
export type Size = { size: string; gb: number; note: string }
export const loadSizes = (project: string): Promise<Record<string, Size>> => fetch(`${url(project)}/sizes`).then((r) => (r.ok ? r.json() : {}), () => ({}))

// Queue the next `count` steps; the reason when hubd refuses, else null.
export async function queueBulk(project: string, count: number, sprint?: number): Promise<string | null> {
  try {
    const r = await fetch(url(project), { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ count, sprint }) })
    return r.ok ? null : await reason(r)
  } catch {
    return 'Cannot reach hubd'
  }
}

// Empty a queue (the running step goes on), or forget a stop. `sprint`: a parallel sprint's own queue.
export async function stopBulk(project: string, sprint?: number): Promise<string | null> {
  try {
    const r = await fetch(url(project) + (sprint === undefined ? '' : `?sprint=${sprint}`), { method: 'DELETE' })
    return r.ok ? null : await reason(r)
  } catch {
    return 'Cannot reach hubd'
  }
}
