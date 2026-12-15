import { defineConfig } from '@playwright/test'

// HUBD_PORT: run on another port while a hubd (or another run of this suite) holds 8765.
const port = process.env.HUBD_PORT ?? '8765'
// step-check swaps the day's plan, as now.spec does: apart from it, so they never race.
const SPRINT_FLOW = /(sprint-(branch|review-flow|changes|approve-flow|client-report|push|bulk)|step-check|motion)\.spec\.ts$/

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
    { name: 'main', testIgnore: ['graph.spec.ts', SPRINT_FLOW, 'day-flow.spec.ts'] },
    { name: 'graph-toggle', testMatch: 'graph.spec.ts', dependencies: ['main'] },
    { name: 'sprint-flow', testMatch: SPRINT_FLOW, dependencies: ['graph-toggle'] }, // graph.spec runs alone
    // day-flow.spec (911a) moves hubd's clock: alone, after every other spec.
    { name: 'day-flow', testMatch: 'day-flow.spec.ts', dependencies: ['sprint-flow'] },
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
