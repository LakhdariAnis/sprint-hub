import { loadBulk } from './bulk'
import { chats, loadChat, loadSaved, onChat, refresh } from './chat.svelte'
import { windowId } from './presence'
import { demo } from './demo'
import { loadProjects, type FileError } from './projects'
import { reportsSeen } from './report.svelte'
import { loadPushes } from './push'
import { colorFor, shortFor, type Look } from './project'
import { loadNow, now } from './now.svelte'
import { loadStep, loadSteps, type OpenQuestion, type Step } from './steps'
import { bulks, etas, explainingOf, internship, keepOnly, key, lists, mark, pushes, put, setExplaining, steps } from './store.svelte'
import { applyTheme, loadTheme } from './theme'
import type { Account } from './usage'
import type { Resources } from './takes'
import { loadEta } from './sprints'
import { loadScreen, type Shared } from './screen'

// Live numbers for the frame: hubd health, the fake demo data (`--demo` only), the counts shown in the bar and the tabs, and broken vault files.
export type Deadline = { date: string; text: string; tags: string[]; link: string | null; overdue: boolean }

// Counts the `sprint` events (805): an open sprint review loads again when it changes.
export const sprintSeen = $state({ n: 0 })
// A client report turn started, ended or failed (811a): the review screen reads the report again; `failed` is the reason of the last failure.
export const reportSeen = $state({ n: 0, failed: '' })

export const hub = $state({ live: null as boolean | null, ready: false, vault: '', vaultFound: true, version: '', demo: null as typeof demo | null, running: 0, review: 0, next: 0, projects: 0, errors: [] as FileError[], conflicts: [] as string[], deadlines: [] as Deadline[],
  // Open questions of every step (GET /questions), in hubd's order.
  questions: [] as OpenQuestion[],
  // How much of each Claude account is used (GET /usage, 1601).
  usage: [] as Account[],
  // What runs and chats take of the PC (1602): `resources` events, and the Usage screen's own GET.
  resources: null as Resources | null,
  // The PC's screen is on the phone (GET /screen, 1610).
  screen: null as Shared,
  // Every project's name by id (GET /projects): what project.ts gives colours and short names from.
  names: {} as Record<string, string>,
  looks: {} as Record<string, Look>,
  // Ids of the archived projects, and whether every project's steps are in the store: the Review page (1107).
  archived: [] as string[],
  allSteps: false,
  // `project/id` of the steps in each Today pane, in hubd's order; the steps themselves are in the store.
  today: { running: [], review: [], next: [] } as Record<'running' | 'review' | 'next', string[]>,
})

// One read at a time, and one more after it for whatever came meanwhile: a burst of events never piles reads up on hubd (1117).
let reading: Promise<void> | null = null
let again = false
function load(): Promise<void> {
  if (reading) return (again = true), reading
  const all = async () => {
    do {
      again = false
      await read()
    } while (again)
  }
  return (reading = all().finally(() => (reading = null)))
}

async function read() {
  const since = mark()
  try {
    const [h, t, p, e, q, dl, sy] = await Promise.all([fetch('/health'), fetch('/today'), fetch('/projects'), fetch('/errors'), fetch('/questions'), fetch('/deadlines'), fetch('/sync')])
    const health = h.ok ? await h.json() : null
    hub.live = health?.ok === true
    hub.version = health?.version ?? ''
    hub.demo = health?.demo === true ? demo : null
    hub.vault = health?.vault ?? ''
    hub.vaultFound = health?.vault_found !== false
    const today: Record<'running' | 'review' | 'next', Step[]> = await t.json()
    for (const pane of ['running', 'review', 'next'] as const) {
      for (const s of today[pane]) put(s.project, s, since)
      hub.today[pane] = today[pane].map((s) => key(s.project, s.step))
    }
    hub.running = today.running.length
    hub.review = today.review.length
    hub.next = today.next.length
    const projects: ({ id: string; name: string; archived?: boolean } & Look)[] = await p.json()
    hub.projects = projects.length
    hub.names = Object.fromEntries(projects.map((x) => [x.id, x.name]))
    hub.looks = Object.fromEntries(projects.map((x) => [x.id, { color: x.color, short: x.short, icon: x.icon }]))
    hub.archived = projects.filter((x) => x.archived).map((x) => x.id)
    hub.errors = await e.json()
    hub.conflicts = (await sy.json()).conflicts
    hub.questions = await q.json()
    hub.deadlines = await dl.json()
    await Promise.all(Object.keys(etas).map(watchEta))
    hub.ready = true
  } catch {
    hub.live = false
  }
}

// Every step of every project, once per (re)connect; events keep them fresh. The sidebar's review count needs them.
async function loadAllSteps() {
  const since = mark()
  try {
    const projects: { id: string }[] = await fetch('/projects').then((r) => r.json())
    await Promise.all(
      projects.map(async ({ id }) => {
        const l = await loadSteps(id)
        for (const s of l) put(id, s, since)
        keepOnly(id, l.map((s) => s.step), since)
      }),
    )
    hub.allSteps = true
  } catch {}
}

// A project screen asks for its ETA once; every load after that keeps it fresh.
export async function watchEta(project: string) {
  try {
    etas[project] = await loadEta(project)
  } catch {}
}

// Re-reads the lists a screen opened with: a step or project that appeared or went (new spec, projects.toml, a deleted file) is not in them otherwise.
async function relist() {
  const since = mark()
  try {
    if (lists.projects) lists.projects = await loadProjects()
  } catch {}
  for (const p of Object.keys(lists.steps)) {
    try {
      const l = await loadSteps(p)
      for (const s of l) put(p, s, since)
      lists.steps[p] = l.map((s) => key(p, s.step))
    } catch {
      delete lists.steps[p] // the project is gone
    }
  }
}

// What is not pushed yet; a failed read keeps the last list.
export async function loadPush() {
  try {
    pushes.rows = await loadPushes()
    pushes.loaded = true
  } catch {}
}

// A failed read keeps the last numbers: they carry their age.
async function loadUsage() {
  try {
    const r = await fetch('/usage')
    if (r.ok) hub.usage = await r.json()
  } catch {}
}

// The queue of every `review: sprint` project: events missed while hubd was away are gone.
// A `bulk` event that came in while a read was on its way is newer: the read does not overwrite it.
const bulkEvents: Record<string, number> = {}
async function loadBulks() {
  try {
    const rows: { id: string; review: string }[] = await fetch('/projects').then((r) => r.json())
    for (const p of rows.filter((r) => r.review === 'sprint')) {
      const seen = bulkEvents[p.id]
      const b = await loadBulk(p.id)
      if (bulkEvents[p.id] === seen) bulks[p.id] = b
    }
  } catch {}
}

export const tintOf = (project: string) => colorFor(project, Object.keys(hub.names), hub.looks[project])
export const shortName = (project: string) => shortFor(project, Object.keys(hub.names), hub.looks[project])

// The one `/events` stream of the app. `step` and `tasks` carry the whole step; the store takes it as is.
function connect() {
  const events = new EventSource('/events')
  const take = (e: MessageEvent) => {
    const { type: _, ...s } = JSON.parse(e.data)
    put(s.project, s)
  }
  // Questions ride on `tasks` events, so the inbox re-reads there too.
  events.addEventListener('tasks', (e) => (take(e), load()))
  events.addEventListener('step', (e) => {
    const { project, step } = JSON.parse(e.data)
    const known = key(project, step) in steps
    take(e)
    load()
    if (!known) relist()
  })
  // A fixed file comes back as a `step` event, so every load re-reads the error list.
  for (const type of ['error', 'reload', 'sprints']) events.addEventListener(type, load)
  events.addEventListener('reload', relist)
  events.addEventListener('removed', (e) => {
    const { project, step } = JSON.parse(e.data)
    // Gone from the lists first, then from the store: a screen still holding the key would read nothing.
    Promise.all([load(), relist()]).then(() => delete steps[key(project, step)])
  })
  // hubd says what Now shows may have changed: read it again (only once the screen has been on).
  events.addEventListener('now', () => now.view && loadNow().catch(() => {}))
  // Now's line for the PC (1406): a step that starts or stops waiting, or a new profile.
  for (const type of ['bulk', 'profile']) events.addEventListener(type, () => now.view && loadNow().catch(() => {}))
  events.addEventListener('chat', (e) => onChat(JSON.parse(e.data)))
  // A click on a chat popup: the window Anis used last shows that chat (the app script only focuses a window).
  events.addEventListener('goto', (e) => {
    const g = JSON.parse(e.data)
    if (g.window === windowId) location.hash = g.hash
  })
  events.addEventListener('chats', () => loadSaved().catch(() => {}))
  events.addEventListener('internship', () => internship.version++)
  // A graph build started, ended or failed: the project's row carries the status its page shows.
  for (const type of ['graph_building', 'graph_built', 'graph_failed'])
    events.addEventListener(type, (e) => {
      const { type: _, project, ...status } = JSON.parse(e.data)
      const row = lists.projects?.find((p) => p.id === project)
      if (row) row.graphStatus = status
    })
  // An explainer is being written, tells what it reads, is done or failed.
  events.addEventListener('explainer_started', (e) => setExplaining(JSON.parse(e.data).project, { writing: true, line: '', failed: null }))
  events.addEventListener('explainer_progress', (e) => {
    const { project, line } = JSON.parse(e.data)
    setExplaining(project, { line })
  })
  events.addEventListener('explainer_done', (e) => {
    const { project } = JSON.parse(e.data)
    setExplaining(project, { writing: false, line: '', done: explainingOf(project).done + 1 })
  })
  // hubd put the graph's weak spots into the page (no Claude call): read it again.
  events.addEventListener('explainer_weakspots', (e) => {
    const { project } = JSON.parse(e.data)
    setExplaining(project, { done: explainingOf(project).done + 1 })
  })
  events.addEventListener('explainer_failed', (e) => {
    const { project, reason } = JSON.parse(e.data)
    setExplaining(project, { writing: false, line: '', failed: reason })
  })
  events.addEventListener('bulk', (e) => {
    const { type: _, project, ...b } = JSON.parse(e.data)
    bulkEvents[project] = (bulkEvents[project] ?? 0) + 1
    bulks[project] = b
  })
  events.addEventListener('sprint', () => (sprintSeen.n++, loadPush()))
  events.addEventListener('push', loadPush)
  events.addEventListener('usage', (e) => {
    hub.usage = JSON.parse(e.data).accounts
    for (const id of Object.keys(chats)) refresh(id) // full, or room again
  })
  events.addEventListener('resources', (e) => (hub.resources = JSON.parse(e.data)))
  events.addEventListener('screen', (e) => (hub.screen = JSON.parse(e.data).screen))
  for (const type of ['step_report', 'chat_files']) events.addEventListener(type, () => reportsSeen.n++)
  for (const type of ['report_started', 'report_done', 'report_failed'])
    events.addEventListener(type, (e) => {
      reportSeen.failed = type === 'report_failed' ? (JSON.parse(e.data).reason ?? 'the report failed') : ''
      reportSeen.n++
    })
  events.addEventListener('theme', (e) => applyTheme(JSON.parse(e.data)))
  // (Re)connected: events missed while hubd was away are gone, so re-read what the app shows.
  events.onopen = () => {
    load()
    loadTheme()
    loadBulks()
    loadPush()
    loadUsage()
    loadScreen().then((s) => (hub.screen = s))
    reportsSeen.n++
    if (now.view) loadNow().catch(() => {})
    loadSaved().catch(() => {})
    for (const id of Object.keys(chats)) loadChat(id).catch(() => {})
    const since = mark()
    loadAllSteps()
    // The opened ones also have their spec to read again.
    for (const s of Object.values(steps)) if ('spec' in s) loadStep(s.project, s.step).then((d) => put(s.project, d, since), () => {})
  }
  events.onerror = () => {
    hub.live = false
    // The browser retries a dropped stream itself, but gives up on an error reply (e.g. the dev proxy's 502).
    if (events.readyState === EventSource.CLOSED) setTimeout(connect, 3000)
  }
}
connect()
