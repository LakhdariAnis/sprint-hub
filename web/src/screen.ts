import { say } from './keys.svelte'

// The phone sees this PC's screen, or uses a small desktop of its own on it (1610). null: off.
// No step: it is on for an app, or for the whole screen as it is (1701).
export type Shared = { project: string | null; step: string | null; show: 'apart' | 'whole'; until: string } | null

// null too when this hubd does not know it (older than 0.11.0) or does not answer.
export const loadScreen = (): Promise<Shared> => fetch('/screen').then((r) => (r.ok ? r.json().then((b) => b.on) : null)).catch(() => null)

// `S`, and the button in the bar.
export async function screenOff() {
  if (!(await loadScreen())) return say('the screen is not shared with the phone')
  const r = await fetch('/screen/off', { method: 'POST' }).catch(() => null)
  if (r?.ok) say('off: the phone does not see this PC any more')
  else say(r ? `it is still on: hubd answered ${r.status}` : 'it is still on: cannot reach hubd', true)
}
