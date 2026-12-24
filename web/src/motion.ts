// Moves made in code (1606). Their times and curve stand in theme.css; reduced motion sets the times to 0 there.
import type { Route } from './route.svelte'
const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()
export function ms(name: '--t-fast' | '--t-move' | '--t-slow' = '--t-move') {
  const v = css(name) // the build may write 180ms as .18s
  return (parseFloat(v) || 0) * (v.endsWith('ms') ? 1 : 1000)
}

// A key never waits for a move: it ends the ones under way. Loops (breathe, spinner) go on.
addEventListener('keydown', () => {
  for (const a of document.getAnimations()) if (a.effect?.getComputedTiming().endTime !== Infinity) a.finish()
}, true)

const ease = () => css('--ease') || 'linear'

// The page that opens: deeper or a later tab comes from the right, back from the left.
const TABS = ['chat', 'now', 'tomorrow', 'projects', 'questions', 'settings', 'usage', 'review']
const DEEP: Partial<Record<Route['name'], number>> = { archived: 1, project: 1, sprintreview: 2, graph: 2, step: 2 }
export function pageIn(from: Route | null, to: Route) {
  if (!from || JSON.stringify(from) === JSON.stringify(to)) return
  if (from.name === 'chat' && to.name === 'chat' && !from.id) return // a first send: the same chat gets its id
  const d = (DEEP[to.name] ?? 0) - (DEEP[from.name] ?? 0) || TABS.indexOf(to.name) - TABS.indexOf(from.name)
  document.querySelector('main')?.animate([{ opacity: 0, transform: `translateX(${d < 0 ? -32 : 32}px)` }, { opacity: 1, transform: 'none' }], { duration: ms(), easing: ease() })
}
