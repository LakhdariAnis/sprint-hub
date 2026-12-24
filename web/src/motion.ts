// Moves made in code (1606). Their times and curve stand in theme.css; reduced motion sets the times to 0 there.
const css = (name: string) => getComputedStyle(document.documentElement).getPropertyValue(name).trim()
export function ms(name: '--t-fast' | '--t-move' | '--t-slow' = '--t-move') {
  const v = css(name) // the build may write 180ms as .18s
  return (parseFloat(v) || 0) * (v.endsWith('ms') ? 1 : 1000)
}
