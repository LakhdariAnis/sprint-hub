import { defineConfig } from '@playwright/test'

// HUBD_PORT: run on another port while a hubd (or another run of this suite) holds 8765.
const port = process.env.HUBD_PORT ?? '8765'
const SPRINT_FLOW = /sprint-(branch|review-flow|changes|approve-flow|client-report|push|bulk)\.spec\.ts$/
// step-check and motion swap today's plan, as now.spec does: apart from it and from each other, so they never race.
// needs.spec (1113) adds a project and swaps today's plan.
// new-step.spec (1114) adds a project.
// internship.spec (1011a) resets the demo's internship folder: after the other mail specs, one at a time.
// review.spec (1107), review-act.spec (1108) and no-code.spec (1109) add projects, which shifts the project colours sidebar.spec compares.
// report-flow.spec (1117) adds a project, swaps today's plan and starts the day.
const DAY_PLAN = /(step-check|report-flow|motion|internship|\/review|review-act|no-code|needs|new-step)\.spec\.ts$/

export default defineConfig({
  testDir: 'e2e',
  outputDir: 'test-results',
  // FakeRunner ticks each task every 0.5 s: one loop takes a few seconds.
  timeout: 60_000,
  retries: 0,
  // graph.spec turns the graph of `notes` on and off, which other specs read: it runs alone, after them.
  // The sprint flow specs (814a) run many fake runs and git merges at once: last, so its timing checks
  // (no flash, no page scroll) never share hubd with them.
  projects: [
    // 4 workers, not one per core: with 8 the older specs that share the demo's state (questions, projects, sprints) race (1011a).
    { name: 'main', workers: 4, testIgnore: ['graph.spec.ts', 'replies.spec.ts', SPRINT_FLOW, DAY_PLAN, 'day-flow.spec.ts'] },
    // replies.spec (1009) confirms a suggestion: it changes tracker rows other specs read, so it also waits for them.
    { name: 'graph-toggle', testMatch: /(graph|replies)\.spec\.ts$/, dependencies: ['main'] },
    { name: 'sprint-flow', testMatch: SPRINT_FLOW, dependencies: ['graph-toggle'] }, // graph.spec runs alone
    { name: 'day-plan', testMatch: DAY_PLAN, dependencies: ['sprint-flow'], workers: 1 },
    // day-flow.spec (911a) moves hubd's clock: alone, after every other spec; its repeats one at a time.
    { name: 'day-flow', testMatch: 'day-flow.spec.ts', dependencies: ['day-plan'], workers: 1 },
  ],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    video: 'retain-on-failure',
    trace: 'retain-on-failure',
    // Google Fonts sometimes never answers, so `load` never fires and page.goto times out: tests use the fallback fonts.
    launchOptions: { args: ['--host-resolver-rules=MAP fonts.googleapis.com ~NOTFOUND, MAP fonts.gstatic.com ~NOTFOUND'] },
  },
  // hubd serves web/dist, so build first (`npm run build`). Fails if 8765 is taken: never test against a real hubd.
  webServer: {
    command: 'uv run hubd --demo',
    cwd: '..',
    url: `http://127.0.0.1:${port}/health`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
})
