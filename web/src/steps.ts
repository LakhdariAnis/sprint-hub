// `at`: when hubd saw the task reach its state (ISO time); missing if that was before hubd started.
export type Task = { text: string; state: 'todo' | 'doing' | 'done'; at?: string }
export type Question = { text: string; answered: boolean; answer: string | null }
// One row of GET /questions.
export type OpenQuestion = { project: string; step: string; title: string; text: string }
export type Step = {
  account?: string // its Claude login: of its chat when it was moved (1706)
  full?: import('./chat.svelte').Full
  move?: import('./chat.svelte').Move
  project: string
  step: string
  title: string
  state: string
  by: 'claude' | 'me'
  model: string | null
  branch: string | null
  sprint: number | null
  runs: { started?: string; minutes: number | null; model?: string; session?: string; peak?: number | null }[]
  tasks: Task[]
  questions: Question[]
  review?: { verdict: 'approve' | 'changes' | null; comment: string } | null
  spec?: string | null
  path?: string
  command_model?: string | null
  // `doing`, but hubd found no live session when it started.
  run_gone?: boolean
  base?: string
  // `remote_control:` of the step's own frontmatter; null = the project decides.
  remote_control?: boolean | null
  // `hours:` of the step's command file; null = none.
  planned?: number | null
  // Own time given on approve; null = not recorded, not 0.
  own_hours?: number | null
  // `sprint/<n>` of a `review: sprint` step: it waits in its sprint's review, not the Review queue.
  sprint_branch?: string | null
  // Why the run's end did not merge it into `sprint_branch`, e.g. `merge conflict in a.txt`.
  sprint_note?: string | null
  // The folder of its parallel sprint while it is on disk (1208); an older hubd does not send it.
  folder?: string | null
  // That folder is the step's own (1611b): its chat goes on beside the step that runs. Why it stays once the chat ended.
  own_folder?: boolean
  folder_kept?: string | null
  // When Anis checked the done step (903); null = not yet.
  checked?: string | null
  // `Bulk: no — <why>` in the step's spec: a bulk run stops before it. Null = it may run in bulk.
  bulk_no?: string | null
  // The `needs` still open (1112) and why, e.g. `needs 1105 (todo)`; an older hubd sends neither.
  blocked_by?: string[]
  blocked_why?: string | null
  /** 1404: what was stopped, and a peak far from the `Size:` line. */
  ram_notes?: string[]
  // What Anis wrote to the chat and Claude has not got yet (1214), oldest first; `reason`: what it waits for. An older hubd does not send it.
  messages?: { id: string; text: string; at: string; reason: string | null; pictures: string[] }[]
}

// `blocked_why` cut at the ids it waits for, so the screen can link them; a need with no step stays text.
export function whyParts(why: string, needs: string[]): { text: string; id?: string }[] {
  const ids = needs.filter((n) => !why.includes(`needs ${n}, which does not exist`))
  if (!ids.length) return [{ text: why }]
  return why
    .split(new RegExp(`(?<![\\w/-])(${ids.join('|')})(?![\\w/-])`))
    .map((text, i) => (i % 2 ? { text, id: text } : { text }))
    .filter((p) => p.text)
}

// API order is by file name, which is step order.
export const loadSteps = (project: string): Promise<Step[]> =>
  fetch(`/projects/${encodeURIComponent(project)}/steps`).then((r) => (r.ok ? r.json() : Promise.reject(r.status)))

export const loadStep = (project: string, id: string): Promise<Step> =>
  fetch(`/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}`).then((r) => (r.ok ? r.json() : Promise.reject(r.status)))

// POSTs a move; the reply is the step's new frontmatter. A refused move throws hubd's reason.
async function post(project: string, id: string, move: string, body?: object): Promise<Step> {
  const r = await fetch(`/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}/${move}`, {
    method: 'POST',
    ...(body && { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }),
  })
  const reply = await r.json().catch(() => null)
  if (!r.ok) throw new Error(typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`)
  return reply
}

// Ends the step's Claude (1504): the step stays `doing`, and a bulk run it is in stops with it.
export const stopStep = (project: string, id: string) => post(project, id, 'stop')

// `fresh`: from `changes`, a new chat with the comment in its prompt instead of resuming the last one.
export const startStep = (project: string, id: string, fresh = false) => post(project, id, fresh ? 'start?fresh=true' : 'start')
export const finishStep = (project: string, id: string) => post(project, id, 'finish')
// The last run's chat again (`claude --resume`), after its terminal closed.
export const reopenStep = (project: string, id: string) => post(project, id, 'reopen')
// `R`: a stuck step back to todo; its run lines, branch and commits stay.
export const resetStep = (project: string, id: string) => post(project, id, 'reset')
// `D`: a step done outside hubd goes to review (merged into its sprint, as a run end).
export const markDone = (project: string, id: string) => post(project, id, 'done')
// `commit`: what the base branch is on after the merge; null when there was nothing to merge.
export const approveStep = (project: string, id: string, own_hours: number | null) => post(project, id, 'approve', { own_hours }) as Promise<Step & { commit: string | null }>
// Approve with the hours text of the field: the step as hubd has it now, and the line to show. Bad hours do not stop the merge.
export async function approveWith(s: Step, base: string, text: string) {
  const t = text.trim()
  const hours = t ? Number(t.replace(',', '.')) : null
  const good = hours === null || (Number.isFinite(hours) && hours >= 0)
  const { commit, ...step } = await approveStep(s.project, s.step, good ? hours : null)
  const said = (commit ? `${s.step} merged into ${base} as ${commit}, not pushed.` : `${s.step} approved, nothing to merge.`) + (good ? '' : ` Hours "${t}" not understood: not recorded.`)
  return { step, said }
}
// `y`: the done step looked at; in a with-me lane of today the next one starts.
export const checkStep = (project: string, id: string) => post(project, id, 'checked')
// The Review page's `u`: takes the last `y` back.
export async function uncheckStep(project: string, id: string): Promise<Step> {
  const r = await fetch(`/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}/checked`, { method: 'DELETE' })
  const reply = await r.json().catch(() => null)
  if (r.ok) return reply
  // An older hubd has no such route.
  if (r.status === 405 || reply?.detail === 'Not Found') throw new Error('This hubd cannot undo yet: restart it.')
  throw new Error(typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`)
}
export const tickTask = (project: string, id: string, n: number) => post(project, id, `tasks/${n}/tick`)
export const requestChanges = (project: string, id: string, comment: string, whole = false) => post(project, id, 'changes', { comment, whole })

// The text under `## Goal` in the repo spec, up to the next heading.
// Time since `started` as one short unit (12m, 3h, 5d), the same on every screen.
export const ago = (started: string | undefined, now: number) => {
  const d = now - Date.parse(started ?? '')
  if (Number.isNaN(d)) return '–'
  const m = Math.max(0, Math.floor(d / 60_000))
  return m < 60 ? `${m}m` : m < 1440 ? `${Math.floor(m / 60)}h` : `${Math.floor(m / 1440)}d`
}

export const goal = (spec: string | null | undefined) => spec?.match(/^## Goal\s*\n([\s\S]*?)(?=^## |(?![\s\S]))/m)?.[1].trim() ?? ''

// `git diff --stat base...branch` of the step; a refused read throws hubd's reason.
export async function loadDiffstat(project: string, id: string): Promise<string> {
  const r = await fetch(`/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}/diffstat`)
  const body = await r.json().catch(() => null)
  if (!r.ok) throw new Error(body?.detail ?? `hubd answered ${r.status}`)
  return body.stat
}

export type StepDiff = { diff: string; truncated: boolean; cmd: string; no_code?: boolean }
export async function loadDiff(project: string, id: string): Promise<StepDiff> {
  const r = await fetch(`/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}/diff`)
  const body = await r.json().catch(() => null)
  if (r.ok) return body
  if (body?.detail === 'Not Found') throw new Error('This hubd does not serve code changes yet: restart it.')
  throw new Error(body?.detail ?? `hubd answered ${r.status}`)
}

export type Group = {
  key: string // 'n' for sprint n, '' for steps without a sprint
  sprint: number | null
  state: 'current' | 'planned' | 'done'
  steps: Step[]
  done: number
  planned: number // a step with no `hours:` counts 0
  actual: number
}

// Time rules (`new-sprint` skill): a sprint plans at most 15 h of its 18 h budget.
export const PLANNED_MAX = 15
export const ACTUAL_MAX = 18

// Sum of the recorded runs; a run with no end counts 0.
export const agentHours = (s: Step) => s.runs.reduce((a, r) => a + (r.minutes ?? 0), 0) / 60
export const actualHours = (s: Step) => agentHours(s) + (s.own_hours ?? 0)
// Runs with no end; the latest run of a `doing` step is still going, so it is not one.
export const noEnd = (s: Step) => s.runs.filter((r, i) => r.minutes == null && !(s.state === 'doing' && i === s.runs.length - 1)).length
export const fmtHours = (h: number) => String(+h.toFixed(2))

const closed = (s: Step) => s.state === 'approved' || s.state === 'done'

// Groups by `sprint`: current first (the lowest sprint with an open step), then planned ascending, then done newest first.
// Steps without a sprint form one group, ordered as the sprint they would be: current if open, else done.
export function groupBySprint(steps: Step[]): Group[] {
  const by = new Map<number | null, Step[]>()
  for (const s of steps) by.set(s.sprint, [...(by.get(s.sprint) ?? []), s])
  const open = [...by].filter(([, v]) => !v.every(closed)).map(([k]) => k)
  const cur = Math.min(...open.filter((k): k is number => k !== null))
  const groups = [...by].map(([sprint, v]): Group => {
    const isDone = v.every(closed)
    const state = isDone ? 'done' : sprint === null || sprint === cur ? 'current' : 'planned'
    const planned = v.reduce((a, s) => a + (s.planned ?? 0), 0)
    const actual = v.reduce((a, s) => a + actualHours(s), 0)
    return { key: sprint === null ? '' : String(sprint), sprint, state, steps: v, done: v.filter(closed).length, planned, actual }
  })
  const rank = { current: 0, planned: 1, done: 2 }
  const n = (g: Group) => g.sprint ?? 0
  return groups.sort((a, b) => rank[a.state] - rank[b.state] || (a.state === 'done' ? n(b) - n(a) : n(a) - n(b)))
}

// The step to work on: in the current sprint (else the newest) the first by id of doing, changes, done (waits for review), todo.
// None of those: the sprint's first step.
export function needsWork(steps: Step[]): Step | undefined {
  const groups = groupBySprint(steps)
  const g = groups.find((x) => x.state === 'current') ?? groups[0]
  const byId = [...(g?.steps ?? [])].sort((a, b) => a.step.localeCompare(b.step, undefined, { numeric: true }))
  for (const state of ['doing', 'changes', 'done', 'todo']) {
    const s = byId.find((x) => x.state === state)
    if (s) return s
  }
  return g?.steps[0]
}

// The chip's hover text; null (no chip) when the project has no workspace.
export const workspaceTitle = (n: number | null | undefined) => (n ? `Workspace ${n}` : null)
export const startedOn = (n: number | null | undefined) => (n ? `Started on workspace ${n}` : null)

// Switches the desktop to the project's workspace. Resolves to hubd's reason when it did not, else null.
// `W`: set the project's workspace (null = none); the reason when hubd refuses.
export async function setWorkspace(project: string, workspace: number | null): Promise<string | null> {
  try {
    const r = await fetch(`/projects/${encodeURIComponent(project)}`, { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ workspace }) })
    if (r.ok) return null
    const reply = await r.json().catch(() => null)
    return typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`
  } catch {
    return 'Cannot reach hubd'
  }
}

// `A`: pick the project's Claude login, one of `accountNames`; the reason when hubd refuses.
export async function accountNames(): Promise<string[]> {
  const r = await fetch('/usage').catch(() => null) // every account, also one that was added a moment ago
  return r?.ok ? ((await r.json()) as { account: string }[]).map((a) => a.account) : []
}
export const setAccount = (project: string, account: string) => patchProject(project, { account })
export const setArchived = (project: string, archived: boolean) => patchProject(project, { archived })
// `G`: the project's code graph on (hubd builds it now) or off.
export const setGraph = (project: string, graph: boolean) => patchProject(project, { graph })

// `m`: a sprint parallel or not (1204); hubd refuses once one of its steps has started.
export const setParallel = (project: string, sprint: number, on: boolean) => patchProject(project, { parallel: { sprint, on } })

// The explainer tab's select: the project's type (ml, app, robotics, report) in its project.md.
export const setType = (project: string, type: string) => patchProject(project, { type })

async function patchProject(project: string, change: object): Promise<string | null> {
  try {
    const r = await fetch(`/projects/${encodeURIComponent(project)}`, { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify(change) })
    if (r.ok) return null
    const reply = await r.json().catch(() => null)
    return typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`
  } catch {
    return 'Cannot reach hubd'
  }
}

export async function focusProject(project: string): Promise<string | null> {
  try {
    const r = await fetch(`/projects/${encodeURIComponent(project)}/focus`, { method: 'POST' })
    if (r.ok) return null
    const reply = await r.json().catch(() => null)
    return typeof reply?.detail === 'string' ? reply.detail : `hubd answered ${r.status}`
  } catch {
    return 'Cannot reach hubd'
  }
}

// A sprint of a `review: sprint` project with a step done waits for its sprint review (807). Oldest first (its first run; no run: by sprint number).
export type SprintRow = { project: string; sprint: number; steps: Step[]; merged: number; since: string }
export function waitingSprints(all: Step[]): SprintRow[] {
  const by = new Map<string, Step[]>()
  for (const s of all) if (s.sprint_branch && s.sprint !== null) by.set(`${s.project}/${s.sprint}`, [...(by.get(`${s.project}/${s.sprint}`) ?? []), s])
  return [...by.values()]
    .filter((v) => v.some((s) => s.state === 'done'))
    .map((v) => ({
      project: v[0].project,
      sprint: v[0].sprint!,
      steps: v,
      merged: v.filter((s) => s.state === 'done' && (!s.sprint_note || s.sprint_note === 'nothing to merge')).length,
      since: v.map((s) => s.runs[0]?.started ?? '').filter(Boolean).sort()[0] ?? '',
    }))
    .sort((a, b) => (a.since || '~').localeCompare(b.since || '~') || a.project.localeCompare(b.project) || a.sprint - b.sprint)
}

export const sprintReviewHash = (project: string, sprint: number) => `#/projects/${encodeURIComponent(project)}/sprints/${sprint}/review`
