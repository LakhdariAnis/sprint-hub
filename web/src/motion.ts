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

// A row that unfolds comes down (y < 0), a new message slides up (y > 0). y = 0: it was there already.
export function appear(el: Element, y: number) {
  if (y) el.animate([{ opacity: 0, transform: `translateY(${y}px)` }, { opacity: 1, transform: 'none' }], { duration: ms(), easing: ease() })
}

// A step that changes flashes once in its colour (--x). `who` keeps a row that now shows another step quiet.
export function flash(el: Element, [who, state]: [string, unknown]) {
  return {
    update([w, s]: [string, unknown]) {
      if (w === who && state !== undefined && s !== state) el.animate([{ opacity: 0.4 }, { opacity: 0 }], { duration: ms('--t-slow'), easing: ease(), pseudoElement: '::after' })
      who = w
      state = s
    },
  }
}
