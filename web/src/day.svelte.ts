import { opensOn, type Cand, type Saved, type Strip } from './tomorrow'

// The day on the Tomorrow screen as hubd has it: what each project offers (`candidates`) and the saved plan. Loaded before the screen swaps in.
export const dayData = $state({ date: '', cands: [] as Cand[], strip: [] as Strip[], saved: { shifts: {}, own_time: {}, projects: [], warn: null } as Saved })

const pad = (n: number) => String(n).padStart(2, '0')
// A local date as `YYYY-MM-DD`, `plus` days from today.
export function dateOf(plus: number, from = new Date()) {
  const d = new Date(from.getFullYear(), from.getMonth(), from.getDate() + plus)
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export async function loadDay(date = dateOf(opensOn(new Date()))) {
  // The Internship card lists its check-replies step of that day (1010); no such project (404) is fine.
  await fetch(`/internship/replies/step?day=${date}`, { method: 'POST' }).catch(() => {})
  const [c, s, t] = await Promise.all([fetch(`/days/${date}/candidates`), fetch(`/days/${date}`), fetch(`/days/${dateOf(0)}/strip`)])
  if (!c.ok || !s.ok || !t.ok) throw new Error(`days ${date}: ${!c.ok ? c.status : !s.ok ? s.status : t.status}`)
  Object.assign(dayData, { date, cands: await c.json(), saved: await s.json(), strip: await t.json() })
}
