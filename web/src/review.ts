import { waitingSprints, type Step } from './steps.ts'

// The Review page (1107): which steps wait for Anis, and what their reports ask of him. Pure.
// `approve`: every step of this `review: sprint` sprint is checked, only the sprint's approve is left.
export type Group = { project: string; sprint: number | null; steps: Step[]; approve?: number }

const by = (a: string, b: string) => a.localeCompare(b, undefined, { numeric: true })

// Done and not checked, of the projects not archived: by project, sprint, then step order.
export function toReview(steps: Step[], archived: string[] = []): Group[] {
  const open = steps
    .filter((s) => s.state === 'done' && !s.checked && !archived.includes(s.project))
    .sort((a, b) => by(a.project, b.project) || (a.sprint ?? 0) - (b.sprint ?? 0) || by(a.step, b.step))
  const out: Group[] = []
  for (const s of open) {
    const g = out.at(-1)
    if (g && g.project === s.project && g.sprint === s.sprint) g.steps.push(s)
    else out.push({ project: s.project, sprint: s.sprint, steps: [s] })
  }
  for (const { project, sprint } of waitingSprints(steps)) {
    const all = steps.filter((s) => s.project === project && s.sprint === sprint)
    if (!archived.includes(project) && all.every((s) => s.state === 'approved' || (s.state === 'done' && s.checked))) out.push({ project, sprint, steps: [], approve: all.length })
  }
  return out.sort((a, b) => by(a.project, b.project) || (a.sprint ?? 0) - (b.sprint ?? 0))
}

// The report cut at `## Needs from you`. `has`: it asks something ("Nothing." does not).
export function splitNeeds(text: string): { before: string; needs: string; after: string; has: boolean } {
  const lines = text.split('\n')
  let fence = false
  let from = -1
  let to = lines.length
  for (let i = 0; i < lines.length; i++) {
    if (lines[i].startsWith('```')) fence = !fence
    if (fence || !/^##? /.test(lines[i])) continue
    if (from >= 0) {
      to = i
      break
    }
    if (/^## Needs from you\s*$/i.test(lines[i])) from = i
  }
  if (from < 0) return { before: text, needs: '', after: '', has: false }
  const body = lines.slice(from + 1, to).join('\n').trim()
  return {
    before: lines.slice(0, from).join('\n'),
    needs: lines.slice(from, to).join('\n'),
    after: lines.slice(to).join('\n'),
    has: !/^([-*] )?(nothing|none)?\.?$/i.test(body),
  }
}
