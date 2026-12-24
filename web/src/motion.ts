// Moves made in code (1606). Their times and curve stand in theme.css; reduced motion sets the times to 0 there.
const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()
export function ms(name: '--t-fast' | '--t-move' | '--t-slow' = '--t-move') {
  const v = css(name) // the build may write 180ms as .18s
  return (parseFloat(v) || 0) * (v.endsWith('ms') ? 1 : 1000)
}

// A key never waits for a move: it ends the ones under way. Loops (breathe, spinner) go on.
addEventListener('keydown', () => {
  for (const a of document.getAnimations()) if (a.effect?.getComputedTiming().endTime !== Infinity) a.finish()
}, true)
