// hubd's `GET /usage` (1601): how much of each Claude account is used; `used`: something works in it. `null` is not known, and `why` says why: never 0.
export type Limit = { percent: number; level: 'ok' | 'warn' | 'full'; resets_at: string | null }
export type Account = { account: string; five_hour: Limit | null; week: Limit | null; at: string | null; why: string | null; title?: string | null; color?: string | null; login?: boolean; used?: boolean }

export const LEVEL = { ok: 'x-g', warn: 'x-y', full: 'x-r' }

// A limit that started again since hubd's last word is not known here either: hubd may be down.
const live = (l: Limit | null, now: number) => (l?.resets_at && Date.parse(l.resets_at) <= now ? null : l)

// hubd looks every 5 minutes: older than two looks, the bar says so.
const OLD = 11

export function shownOf(a: Account, now: number) {
  const five = live(a.five_hour, now)
  const week = live(a.week, now)
  const min = a.at ? Math.max(0, Math.round((now - Date.parse(a.at)) / 60_000)) : 0
  const age = min < 90 ? `${min} min` : min < 48 * 60 ? `${Math.round(min / 60)} h` : `${Math.round(min / 1440)} days`
  const why = a.why ?? (five && week ? null : 'started again')
  return { five, week, why, age, old: !!(five || week) && min >= OLD }
}

// When it starts again: the time within a day, the day within the week, else the date.
export function startsOf(l: Limit, now: number): string {
  if (!l.resets_at) return ''
  const at = new Date(l.resets_at)
  const h = (at.getTime() - now) / 3_600_000
  const as = (o: Intl.DateTimeFormatOptions) => at.toLocaleString('en-GB', o)
  return h < 24 ? as({ hour: '2-digit', minute: '2-digit' }) : h < 144 ? as({ weekday: 'short' }) : as({ day: 'numeric', month: 'short' })
}

// All of it in words, for the tooltip and for screen readers.
export function wordsOf(a: Account, now: number): string {
  const s = shownOf(a, now)
  const part = (name: string, l: Limit | null) => {
    const starts = l && startsOf(l, now)
    return `${name} ${l ? `${l.percent} %${starts ? `, starts again ${starts}` : ''}` : 'not known'}`
  }
  const read = s.five || s.week ? [`read ${s.age} ago`] : []
  return [`Claude account ${a.account}: ${part('5 hours', s.five)}`, part('week', s.week), ...read, ...(s.why ? [s.why] : [])].join(' · ')
}

// What an account has left, for a list: "5 h 38 % left · week 62 % left".
export function leftOf(a: Account, now: number): string {
  const s = shownOf(a, now)
  const part = (name: string, l: Limit | null) => {
    if (!l) return `${name} not known`
    if (l.level !== 'full') return `${name} ${Math.max(0, 100 - l.percent)} % left`
    return `${name} full${l.resets_at ? ` until ${startsOf(l, now)}` : ''}`
  }
  return `${part('5 h', s.five)} · ${part('week', s.week)}`
}
