// The Tomorrow plan (904): a goal per project, with me / alone, in lane order. Pure: the screen holds the state and calls these.
export type Mode = 'with-me' | 'alone'
export type Cand = { project: string; name: string; sprint: number | null; steps: { step: string; title: string; state: string; blocked?: string | null }[]; minutes: number; mode: Mode | null; goal: string | null }
export type Saved = { shifts: Record<string, string>; own_time: Record<string, number>; projects: { project: string; mode: Mode; goal: string }[]; warn: string | null; error?: string }
// `goal`: how many steps of the list the day takes (0 = the project is off); `last`: the goal to come back to when it is turned on again.
export type Card = Omit<Cand, 'goal' | 'mode'> & { mode: Mode; goal: number; last: number }
// `order`: the projects that are on, in lane order (A, B, C…).
export type Day = { cards: Card[]; order: string[] }

export const WITH_ME = 2 // more with-me projects than this warns, never blocks (hubd has the same number)
export const USUAL = 15 // steps in Anis's usual day
export const DEFAULT_SHIFTS: Record<string, string> = { day: '10-19', night: '22-01' }

// The day the page opens on, in days from today: until 05:00 the day Anis means is the one about to start.
export const opensOn = (now: Date) => (now.getHours() < 5 ? 0 : 1)

// Today's plan only: every shift it has on has ended. `10-19`; an end at or before the start is past midnight (`22-01`).
export const noShiftLeft = (shifts: Record<string, string>, now: Date) => {
  const spans = Object.values(shifts).map((s) => s.split('-').map(Number))
  return spans.length > 0 && spans.every(([a, b]) => now.getHours() >= (b > a ? b : b + 24))
}

const find = (d: Day, project: string) => d.cards.find((c) => c.project === project)
const put = (d: Day, project: string, f: (c: Card) => Card): Day => ({ ...d, cards: d.cards.map((c) => (c.project === project ? f(c) : c)) })
const index = (c: Cand, goal: string | null) => (goal ? c.steps.findIndex((s) => s.step === goal) + 1 : 0)

// The saved plan of the day (none: no lane) over what each project offers. A saved goal that is no longer an open step loads as off.
export function build(cands: Cand[], saved: Pick<Saved, 'projects'>): Day {
  const lane = new Map(saved.projects.map((l) => [l.project, l]))
  const cards = cands.map((c): Card => {
    const l = lane.get(c.project)
    const goal = index(c, l?.goal ?? null)
    const was = index(c, c.goal)
    const { goal: _g, mode: _m, ...rest } = c
    return { ...rest, mode: l?.mode ?? c.mode ?? 'with-me', goal, last: goal || was }
  })
  const order = saved.projects.map((l) => l.project).filter((p) => (cards.find((c) => c.project === p)?.goal ?? 0) > 0)
  return { cards, order }
}

// Goal to step `n` (1 = the first open step), clamped to the list. Turns the project on, last in the lane order.
export function setGoal(d: Day, project: string, n: number): Day {
  const c = find(d, project)
  if (!c || !c.steps.length) return d
  const goal = Math.max(1, Math.min(c.steps.length, n))
  return { ...put(d, project, (x) => ({ ...x, goal, last: goal })), order: d.order.includes(project) ? d.order : [...d.order, project] }
}

// ↑ ↓ on a project that is on: the goal moves by `by`, it stops at the first and the last step. Off: nothing moves.
export const move = (d: Day, project: string, by: number): Day => {
  const c = find(d, project)
  return c && c.goal ? setGoal(d, project, c.goal + by) : d
}

// `e`: the goal is the last step of the sprint.
export const toEnd = (d: Day, project: string): Day => setGoal(d, project, find(d, project)?.steps.length ?? 0)

// Space: off keeps the last goal, on comes back to it.
export function toggle(d: Day, project: string): Day {
  const c = find(d, project)
  if (!c || !c.steps.length) return d
  if (!c.goal) return setGoal(d, project, c.last || 1)
  return { ...put(d, project, (x) => ({ ...x, goal: 0 })), order: d.order.filter((p) => p !== project) }
}

export const flip = (d: Day, project: string): Day => put(d, project, (c) => ({ ...c, mode: c.mode === 'alone' ? 'with-me' : 'alone' }))

export const lanes = (d: Day) => d.order.map((p, i) => ({ letter: String.fromCharCode(65 + i), card: find(d, p)! }))
export const withMe = (d: Day) => lanes(d).filter((l) => l.card.mode === 'with-me').length
export const warning = (d: Day) => (withMe(d) > WITH_ME ? `${withMe(d)} projects with me: you ping-pong between ${WITH_ME}. Switch one to alone.` : '')

// Where the run to the goal stops: its first blocked step, when the goal is that step or behind it.
export const stopOf = (c: Card) => c.steps.slice(0, c.goal).find((s) => s.blocked) ?? null

// A project's steps, minutes and whether it ends the sprint.
export const sum = (c: Card) => ({ steps: c.goal, minutes: c.goal * c.minutes, end: c.goal > 0 && c.goal === c.steps.length })
export const total = (d: Day) => d.cards.reduce((t, c) => ({ steps: t.steps + sum(c).steps, minutes: t.minutes + sum(c).minutes }), { steps: 0, minutes: 0 })

export const fit = (steps: number) => (steps > USUAL + 3 ? `more than your usual ${USUAL}` : steps < 8 ? 'light day' : `your usual is ${USUAL} · fits`)
export const minutes = (m: number) => (m >= 60 ? `${Math.floor(m / 60)} h ${m % 60} min` : `${m} min`)

// The body of PUT /days/<date>; `own` is kept as it was (the strip of 905 sets it).
export const payload = (d: Day, shifts: Record<string, string>, own: Record<string, number>) => ({
  shifts,
  own_time: own,
  projects: lanes(d).map(({ card }) => ({ project: card.project, mode: card.mode, goal: card.steps[card.goal - 1].step })),
})

// Today's own-time strip (905): one row per project of today's plan, then the projects that ran by hand (no letter).
export type Strip = { project: string; name: string; letter: string | null; done: number; planned: number; own: number | null }
// The pills: 0, ½, 1, 2, 3+ hours (hubd refuses any other number).
export const PILLS = [{ v: 0, label: '0', key: '0' }, { v: 0.5, label: '½', key: '.' }, { v: 1, label: '1', key: '1' }, { v: 2, label: '2', key: '2' }, { v: 3, label: '3+', key: '3' }]
export const pillOf = (key: string) => PILLS.find((p) => p.key === key || (key === ',' && p.key === '.'))
export const ownText = (h: number) => (h === 3 ? '3+ h' : h === 0.5 ? '½ h' : `${h} h`)
