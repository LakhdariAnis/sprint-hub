// A step's report (GET /steps/{p}/{id}/report, 1105). `reportOf` never throws: without one it says why in one line.
export type Media = { name: string; note: string | null }
export type StepReport = { source: 'report' | 'sprint/reports' | 'PROGRESS'; text: string; at: string | null; media: Media[] }

// Counts the `step_report` events and reconnects: an open report reads itself again.
export const reportsSeen = $state({ n: 0 })

export async function reportOf(project: string, id: string): Promise<StepReport | string> {
  try {
    const r = await fetch(`/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}/report`)
    if (r.ok) return await r.json()
    const why: string = (await r.json()).detail ?? ''
    // An older hubd has no such route: FastAPI's own "Not Found".
    if (r.status === 404) return why === 'Not Found' ? 'This hubd does not serve reports yet: restart it.' : 'No report for this step.'
    return `Cannot read the report: ${why || r.status}`
  } catch {
    return 'Cannot read the report. Is hubd running?'
  }
}

// `V`: hubd shows the report as a page in the browser (1704). One line for the status line, `bad` when it is why not.
let opening = false
export async function openReport(project: string, id: string): Promise<{ line: string; bad: boolean } | null> {
  if (opening) return null // a second press before the first tab is there: one tab
  opening = true
  try {
    const r = await fetch(`/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}/report/open`, { method: 'POST' })
    if (r.ok) return { line: `${id}: report opened in the browser`, bad: false }
    const why: string = (await r.json().catch(() => null))?.detail ?? `hubd answered ${r.status}`
    // An older hubd has no such route: FastAPI's own "Not Found".
    return { line: why === 'Not Found' ? 'This hubd cannot open reports yet: restart it.' : `Cannot open the report: ${why}`, bad: true }
  } catch {
    return { line: 'Cannot open the report. Is hubd running?', bad: true }
  } finally {
    opening = false
  }
}
