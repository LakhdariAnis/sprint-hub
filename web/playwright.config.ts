import { defineConfig } from '@playwright/test'

// HUBD_PORT: run on another port while a hubd (or another run of this suite) holds 8765.
const port = process.env.HUBD_PORT ?? '8765'
const SPRINT_FLOW = /sprint-(branch|review-flow|changes|approve-flow|client-report|push|bulk|parallel)\.spec\.ts$/
// now, step-check and motion swap today's plan, own-time.spec writes into it: apart from each other, so they never race.
// needs.spec (1113) adds a project and swaps today's plan.
// now-parallel.spec (1205) adds two projects, swaps today's plan and starts the day.
// new-step.spec (1114) adds a project.
// internship.spec (1011a) resets the demo's internship folder: after the other mail specs, one at a time.
// review.spec (1107), review-act.spec (1108) and no-code.spec (1109) add projects, which shifts the project colours sidebar.spec compares.
// report-flow.spec (1117) adds a project, swaps today's plan and starts the day.
// step-messages.spec (1214) adds a project.
// room.spec (1406) makes every run wait for room, or go: alone, and it puts the settings back.
// two-sprints.spec (1208) adds a project and walks the Review page.
// pc-usage.spec (1603) adds a project with a long run and a chat.
// files.spec (1608) adds a project.
// talk.spec (1611b) adds a project with a long run.
// screen.spec (1610) puts a bar on top of every page.
// accounts.spec (1707) and accounts-page.spec (1708) add accounts and give projects another one, which the top bar then shows.
const DAY_PLAN = /(\/now|now-parallel|own-time|step-check|report-flow|motion|internship|\/review|review-act|no-code|needs|new-step|two-sprints|step-messages|room|pc-usage|files|talk|screen|accounts|accounts-page)\.spec\.ts$/
// hubd keeps 3 Claude processes and closes an idle one for a 4th (chats.py): the specs that talk to one go one at a time (1117).
const CHATS = /\/(chat|chat-folder|chat-keys|chat-links|chat-move|chat-report|chat-split|explainer|client-report)\.spec\.ts$/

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
    { name: 'main', workers: 4, testIgnore: ['graph.spec.ts', 'replies.spec.ts', CHATS, SPRINT_FLOW, DAY_PLAN, 'day-flow.spec.ts'] },
    { name: 'chats', testMatch: CHATS, dependencies: ['main'], workers: 1 },
    // replies.spec (1009) confirms a suggestion: it changes tracker rows other specs read, so it also waits for them.
    { name: 'graph-toggle', testMatch: /(graph|replies)\.spec\.ts$/, dependencies: ['chats'] },
    { name: 'sprint-flow', testMatch: SPRINT_FLOW, dependencies: ['graph-toggle'] }, // graph.spec runs alone
    { name: 'day-plan', testMatch: DAY_PLAN, dependencies: ['sprint-flow'], workers: 1 },
    // day-flow.spec (911a) moves hubd's clock: alone, after every other spec; its repeats one at a time.
    { name: 'day-flow', testMatch: 'day-flow.spec.ts', dependencies: ['day-plan'], workers: 1 },
  ],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    video: 'retain-on-failure',
    // No moves in the specs (1606): they act the moment a thing shows. motion.spec turns them on again.
    contextOptions: { reducedMotion: 'reduce' },
    trace: 'retain-on-failure',
    // Google Fonts sometimes never answers, so `load` never fires and page.goto times out: tests use the fallback fonts.
    launchOptions: { args: ['--host-resolver-rules=MAP fonts.googleapis.com ~NOTFOUND, MAP fonts.gstatic.com ~NOTFOUND'] },
  },
  // hubd serves web/dist, so build first (`npm run build`). Fails if 8765 is taken: never test against a real hubd.
  webServer: {
    command: 'uv run hubd --demo',
    cwd: '..',
    // The demo's step that waits for room (1406) is off: the specs' runs must go. room.spec turns room on.
    env: { ...process.env, HUBD_DEMO_ROOM: '0' } as Record<string, string>,
    url: `http://127.0.0.1:${port}/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 5_000 }, // hubd removes its demo vault when it ends
  },
})
