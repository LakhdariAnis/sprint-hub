// The explainer page (660 writes it, 661 draws it): its sections and the fenced blocks, as data.

export type Section = { n: number; title: string; body: string }

// The text before the first `## ` (hubd's "Type guessed by Claude" line) and the sections after it. A `## ` inside a code block is code.
export function split(text: string): { note: string; sections: Section[] } {
  const head: string[] = []
  const found: { title: string; lines: string[] }[] = []
  let fenced = false
  for (const line of text.split('\n')) {
    if (/^\s*```/.test(line)) fenced = !fenced
    const m = !fenced && line.match(/^## (.+?)\s*$/)
    if (m) found.push({ title: m[1], lines: [] })
    else (found.at(-1)?.lines ?? head).push(line)
  }
  return {
    note: head.join('\n').replace(/^>\s?/gm, '').trim(),
    sections: found.map((s, i) => ({ n: i + 1, title: s.title, body: s.lines.join('\n').trim() })),
  }
}

// The lines of a ```stages, ```kpis or ```bars block: `|` separated cells, empty lines gone.
export const rows = (block: string): string[][] => block.split('\n').filter((l) => l.trim()).map((l) => l.split('|').map((c) => c.trim()))

export type Stage = { name: string; input: string; output: string; numbers: string; files: string }
export const stages = (block: string): Stage[] =>
  rows(block).map(([name = '', input = '', output = '', numbers = '', files = '']) => ({ name, input, output, numbers, files }))

// Bars share one scale: the largest value is the full width. A value that is not a number draws no bar.
export function bars(block: string): { label: string; value: string; pct: number; best: boolean }[] {
  const all = rows(block).map(([label = '', value = '']) => ({ label, value, n: Number(value) }))
  const top = Math.max(0, ...all.map((b) => (Number.isFinite(b.n) ? b.n : 0)))
  return all.map((b) => ({ label: b.label, value: b.value, pct: top > 0 && Number.isFinite(b.n) ? Math.max(0, b.n) / top * 100 : 0, best: top > 0 && b.n === top }))
}

// A stage name on at most two lines, split at the space nearest its middle.
export function wrap(name: string): string[] {
  if (name.length <= 14 || !name.includes(' ')) return [name]
  const mid = name.length / 2
  const at = [...name.matchAll(/ /g)].map((m) => m.index).reduce((a, b) => (Math.abs(b - mid) < Math.abs(a - mid) ? b : a))
  return [name.slice(0, at), name.slice(at + 1)]
}

export const KINDS: Record<string, string> = { ml: 'ML / embedded', app: 'app / web', robotics: 'robotics / ROS', report: 'school report / TP' }
