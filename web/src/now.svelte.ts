import type { NowView } from './now'

// `GET /now` as hubd has it; null until the first read. A `now` event reads it again (hub.svelte.ts).
export const now = $state({ view: null as NowView | null, failed: false })

// The Needs-you panel: shown or hidden, remembered across reloads.
const panelKey = 'sprint-hub:now-panel'
export const panel = $state({ open: (() => { try { return localStorage.getItem(panelKey) !== '0' } catch { return true } })() })
export function togglePanel(open = !panel.open) {
  panel.open = open
  try { localStorage.setItem(panelKey, open ? '1' : '0') } catch {}
}

// The newest read wins: an older answer that comes in late is dropped.
let n = 0
export async function loadNow() {
  const me = ++n
  try {
    const r = await fetch('/now')
    if (!r.ok) throw new Error(String(r.status))
    const v: NowView = await r.json()
    if (me === n) Object.assign(now, { view: v, failed: false })
  } catch {
    if (me === n) now.failed = true
    throw new Error('now')
  }
}
