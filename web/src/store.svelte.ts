import type { Bulk } from './bulk'
import type { PushRow } from './push'
import type { Row } from './projects'
import type { Step } from './steps'
import type { Eta } from './sprints'

// Every step a screen has loaded, by `project/id`. Screens read it; Start and SSE events (step 207) write it.
export const steps = $state<Record<string, Step>>({})

export const key = (project: string, id: string) => `${project}/${id}`

// Each put without `since` (an event, a reply) gets a number: a fetch that started before it must not undo it.
let seq = 0
const newest: Record<string, number> = {}
export const mark = () => seq

// Merges into what is known: a start reply has no project, tasks or spec. `since` = `mark()` taken before the fetch.
export function put(project: string, s: Partial<Step> & { step: string }, since?: number) {
  const k = key(project, s.step)
  if (since === undefined) newest[k] = ++seq
  else if ((newest[k] ?? 0) > since) return
  steps[k] = { ...steps[k], ...s, project } as Step
}

// A project's full list read at `since`: what it no longer has (and no event brought since) is gone.
export function keepOnly(project: string, ids: string[], since: number) {
  for (const [k, s] of Object.entries(steps)) if (s.project === project && !ids.includes(s.step) && (newest[k] ?? 0) <= since) delete steps[k]
}

// Lists a screen opens with, so a switch shows them at once (step 406): the project rows, and each project's step keys in API order.
export const lists = $state({ projects: null as Row[] | null, steps: {} as Record<string, string[]> })

// The ETA of each project a screen asked for, by project id; hub.svelte.ts keeps them fresh.
export const etas = $state<Record<string, Eta | null>>({})

// The Hyprland workspace of a project's runs; null when it has none or the rows are not loaded.
export const archivedOf = (project: string) => !!lists.projects?.find((p) => p.id === project)?.archived
export const accountOf = (project: string) => lists.projects?.find((p) => p.id === project)?.account ?? 'claude'
export const graphOf = (project: string) => lists.projects?.find((p) => p.id === project)?.graph ?? false
export const typeOf = (project: string) => lists.projects?.find((p) => p.id === project)?.type ?? null
export const graphStatusOf = (project: string) => lists.projects?.find((p) => p.id === project)?.graphStatus ?? null
export const remoteControlOf = (project: string) => lists.projects?.find((p) => p.id === project)?.remoteControl ?? false
export const workspaceOf = (project: string) => lists.projects?.find((p) => p.id === project)?.workspace ?? null

// What each project's explainer turn is doing (660's events): `done` counts finished writes, so the Explainer tab reads the file again.
export type Explaining = { writing: boolean; line: string; failed: string | null; done: number }
export const explaining = $state<Record<string, Explaining>>({})
const idle: Explaining = { writing: false, line: '', failed: null, done: 0 }
export const explainingOf = (project: string): Explaining => explaining[project] ?? idle
export const setExplaining = (project: string, patch: Partial<Explaining>) => (explaining[project] = { ...explainingOf(project), ...patch })

// The bulk queue of each `review: sprint` project: GET at connect, then the `bulk` events.
export const bulks = $state<Record<string, Bulk>>({})

// Projects with commits not pushed yet (GET /push, 812); the Push panel and the Today line read it, the `push` event refreshes it.
export const pushes = $state({ rows: [] as PushRow[], loaded: false })

// Counts the `internship` events (a mail moved, a tracker row changed): the Internship tabs read their files again.
export const internship = $state({ version: 0, tab: 'mails' as 'mails' | 'apps' | 'leads' | 'runs', row: null as number | null, folder: 'to-check', go: '' }) // `tab`: the one on show, for the status line
