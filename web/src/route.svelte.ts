export type Route =
  | { name: 'chat'; id?: string }
  | { name: 'now' }
  | { name: 'today' }
  | { name: 'tomorrow'; date?: string } // `#/tomorrow`, or `#/tomorrow/<date>` for another day (the day after)
  | { name: 'projects' }
  | { name: 'archived' }
  | { name: 'project'; project: string }
  | { name: 'step'; project: string; id: string }
  | { name: 'review'; project?: string; id?: string }
  | { name: 'questions' }
  | { name: 'settings' }
  | { name: 'sprintreview'; project: string; sprint: number }
  | { name: 'graph'; project: string } // the graph pane alone (658a); 658b puts it next to a chat

export function parse(hash: string): Route {
  const [a, b, c, d, e] = hash.replace(/^#\/?/, '').split('/').map(decodeURIComponent)
  if (!a) return { name: 'projects' }  // the app opens on Projects
  if (a === 'chat') return { name: 'chat', id: b || undefined }
  if (a === 'projects' && b && c === 'sprints' && Number.isInteger(+d) && e === 'review') return { name: 'sprintreview', project: b, sprint: +d }
  if (a === 'projects') return b ? { name: 'project', project: b } : { name: 'projects' }
  if (a === 'steps' && b && c) return { name: 'step', project: b, id: c }
  if (a === 'graph' && b) return { name: 'graph', project: b }
  if (a === 'archived') return { name: 'archived' }
  if (a === 'questions') return { name: 'questions' }
  if (a === 'settings') return { name: 'settings' }
  if (a === 'now') return { name: 'now' }
  if (a === 'tomorrow') return /^\d{4}-\d\d-\d\d$/.test(b ?? '') ? { name: 'tomorrow', date: b } : { name: 'tomorrow' }
  if (a === 'review') return { name: 'review', project: b, id: c }
  return a === 'today' ? { name: 'today' } : { name: 'projects' }
}

export const router = $state({ route: parse(location.hash), open: [] as string[], at: {} as Record<string, number> })

// Steps opened this session, as `project/id`, oldest first: the sidebar's OPEN section (open.svelte.ts orders it). `at`: when each was opened.
function track(r: Route) {
  const k = r.name === 'step' ? `${r.project}/${r.id}` : ''
  if (k && !router.open.includes(k)) {
    router.open.push(k)
    router.at[k] = Date.now()
  }
}
track(router.route)
addEventListener('hashchange', () => track((router.route = parse(location.hash))))
