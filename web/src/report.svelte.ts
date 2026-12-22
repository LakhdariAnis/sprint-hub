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
