import type { Cand, Saved } from './tomorrow'

// The day on the Tomorrow screen as hubd has it: what each project offers (`candidates`) and the saved plan. Loaded before the screen swaps in.
export const dayData = $state({ date: '', cands: [] as Cand[], saved: { shifts: {}, own_time: {}, projects: [], warn: null } as Saved })

const pad = (n: number) => String(n).padStart(2, '0')
// A local date as `YYYY-MM-DD`, `plus` days from today.
export function dateOf(plus: number, from = new Date()) {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + plus)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export async function loadDay(date = dateOf(1)) {
  const [c, s] = await Promise.all([fetch(`/days/${date}/candidates`), fetch(`/days/${date}`)])
  if (!c.ok || !s.ok) throw new Error(`days ${date}: ${c.ok ? s.status : c.status}`)
  Object.assign(dayData, { date, cands: await c.json(), saved: await s.json() })
}
