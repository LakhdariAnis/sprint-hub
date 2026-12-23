import { say } from './keys.svelte'
import type { Choice, Profile } from './now'
import { loadNow } from './now.svelte'

// How much the runs may take (1405): Auto follows who is at the PC. `v`, Now's buttons and the palette.
export const CHOICES: Choice[] = ['auto', 'away', 'laptop']
export const choiceName = (c: string) => c[0].toUpperCase() + c.slice(1)

export async function setProfile(choice: Choice) {
  try {
    const r = await fetch('/profile', { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ choice }) })
    if (!r.ok) return say(`hubd answered ${r.status}`, true)
    const p: Profile = await r.json()
    say(`${choiceName(choice)}${choice === 'auto' ? ` (${choiceName(p.now)} now)` : ''}: runs may take ${p.gb} GB`)
    await loadNow()
  } catch {
    say('cannot reach hubd', true)
  }
}

// The next of the three: read from hubd, the key works on every screen.
export async function cycleProfile() {
  const r = await fetch('/profile').catch(() => null)
  if (!r?.ok) return say('this hubd has no profile', true)
  const p: Profile = await r.json()
  await setProfile(CHOICES[(CHOICES.indexOf(p.choice) + 1) % CHOICES.length])
}
