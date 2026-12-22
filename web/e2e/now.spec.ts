import { mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 907: the Now screen. Two projects of its own (a with-me lane and an alone one) replace today's plan while the spec runs,
// so the demo's own steps (loop.spec reads them) never start. The plan is put back at the end.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/907'
const today = () => new Date().toLocaleDateString('sv') // YYYY-MM-DD, local
let cleanups: (() => Promise<void>)[] = []
let before: Record<string, unknown> = {}

test.beforeAll(async ({ request }) => {
  before = await (await request.get(`/days/${today()}`)).json()
  const a = await sprintProject(request, 'now-a', [{ id: '9701', tasks: 4 }, { id: '9702', tasks: 4 }])
  const b = await sprintProject(request, 'now-b', [{ id: '9711', tasks: 16 }, { id: '9712', tasks: 16 }], 'workspace: 2\n')
  cleanups.push(a.cleanup, b.cleanup)
  await mkdir(join(b.repo, 'sprint', 'questions'), { recursive: true })
  await writeFile(join(b.repo, 'sprint', 'questions', '9711.md'), '# Step 9711\n- [ ] Which one?\n')
  const plan = {
    shifts: { day: '0-24' },
    projects: [{ project: 'now-a', mode: 'with-me', goal: '9702' }, { project: 'now-b', mode: 'alone', goal: '9712' }],
  }
  const r = await request.put(`/days/${today()}`, { data: plan })
  expect(r.status(), await r.text()).toBe(200)
})
test.afterAll(async ({ request }) => {
  await request.post(`/days/${today()}/stop`)
  const projects = (before.projects as { project: string; mode: string; goal: string }[]).map(({ project, mode, goal }) => ({ project, mode, goal }))
  const back = await request.put(`/days/${today()}`, { data: { shifts: before.shifts, own_time: before.own_time, projects } })
  expect(back.status(), await back.text()).toBe(200)
  for (const c of cleanups) await c()
})

const lane = (page: Page, letter: string) => page.getByRole('article', { name: new RegExp(`^Lane ${letter}:`) })
const status = (page: Page) => page.locator('.keys .msg')
const focused = (page: Page) => page.locator('.lane.focus')
const panel = (page: Page) => page.getByRole('complementary', { name: 'Needs you' })
const tab = (page: Page) => page.getByRole('button', { name: 'Show Needs you' })

test('Start the day by Enter: the lanes appear', async ({ page }) => {
  await page.goto('/#/now')
  await expect(page.getByRole('button', { name: /Start the day/ })).toBeVisible()
  await expect(page.getByText('with you, each step checked').first()).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(lane(page, 'A')).toBeVisible()
  await expect(lane(page, 'B')).toBeVisible()
  await expect(page.getByRole('button', { name: /Start the day/ })).toHaveCount(0)
  await expect(panel(page)).toBeVisible()
})

test('every key does what it says', async ({ page }) => {
  await page.goto('/#/now')
  await expect(lane(page, 'A')).toBeVisible()
  await page.keyboard.press('a')
  await expect(focused(page)).toHaveAttribute('aria-label', /^Lane A/)
  await page.keyboard.press('b')
  await expect(focused(page)).toHaveAttribute('aria-label', /^Lane B/)
  await expect(status(page)).toContainText('lane B: now-b')
  await page.keyboard.press('ArrowLeft')
  await expect(focused(page)).toHaveAttribute('aria-label', /^Lane A/)
  await page.keyboard.press('ArrowRight')
  await expect(focused(page)).toHaveAttribute('aria-label', /^Lane B/)
  await page.keyboard.press('c')
  await expect(status(page)).toContainText('no lane C')

  // s on a lane that is not idle says why; p pauses an alone lane and goes on again.
  await page.keyboard.press('b')
  await page.keyboard.press('s')
  await expect(status(page)).toContainText('B is running')
  await page.keyboard.press('a')
  await page.keyboard.press('p')
  await expect(status(page)).toContainText('p pauses a lane that runs alone')
  await page.keyboard.press('b')
  // The fake run of now-b may already be at its goal: then hubd refuses and the status line says why.
  const reply = page.waitForResponse((r) => r.url().includes('/lanes/now-b/pause'))
  await page.keyboard.press('p')
  if ((await reply).ok()) {
    await expect(lane(page, 'B')).toContainText('Paused')
    await expect(lane(page, 'B').getByRole('button', { name: /Go on/ })).toBeVisible()
    await page.keyboard.press('p')
    await expect(lane(page, 'B')).not.toContainText('Paused')
  } else {
    await expect(status(page)).toContainText('nothing left to pause')
  }

  // w: the workspace jump goes to hubd (now-b is on workspace 2); a lane without one says so.
  const jumped = page.waitForRequest((r) => r.url().includes('/projects/now-b/') && r.method() === 'POST')
  await page.keyboard.press('w')
  await jumped
  await page.keyboard.press('a')
  await page.keyboard.press('w')
  await expect(status(page)).toContainText('has no workspace')

  // j k move in Needs you, the top item is the oldest.
  const items = panel(page).getByRole('group')
  await expect(items.nth(1)).toBeVisible() // at least two wait: A's check, B's question
  await expect(items.first()).toHaveClass(/first/)
  await page.keyboard.press('j')
  await expect(items.nth(1)).toHaveClass(/focus/)
  await page.keyboard.press('k')
  await expect(items.first()).toHaveClass(/focus/)
  await page.keyboard.press('k')
  await expect(items.first()).toHaveClass(/focus/)

  // o opens the lane's step; Enter does the selected item (an Answer opens the step too).
  await page.keyboard.press('a')
  await page.keyboard.press('o')
  await expect(page).toHaveURL(/#\/steps\/now-a\/9701$/)
  await page.goBack()
  await expect(lane(page, 'A')).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/(review|steps\/(notes\/302|now-[ab]\/97(01|11)))$/) // a finished one: the Review page
  await page.goBack()
  await expect(lane(page, 'A')).toBeVisible()

  await page.keyboard.press('t')
  await expect(page).toHaveURL(/#\/tomorrow$/)
})

test('a with-me step finishing adds a Check item and Enter opens it on the Review page', async ({ page }) => {
  await page.goto('/#/now')
  await expect(lane(page, 'A')).toBeVisible()
  const check = panel(page).getByRole('group', { name: 'now-a 9701: check' })
  await expect(check).toBeVisible()
  await expect(lane(page, 'A')).toContainText('Waits for you to check')
  await page.screenshot({ path: `${shots}/e2e-check-1440.png` })
  for (let i = 0; i < 6 && !(await check.getAttribute('class'))?.includes('focus'); i++) await page.keyboard.press('j')
  await expect(check).toHaveClass(/focus/)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/review$/)
  await expect(page.locator('.pn h2 .id')).toHaveText('9701')
})

test('\\ hides and shows the panel and survives a reload', async ({ page }) => {
  await page.goto('/#/now')
  await expect(panel(page)).toBeVisible()
  await page.keyboard.press('\\')
  await expect(panel(page)).toHaveCount(0)
  await expect(tab(page)).toBeVisible()
  await page.reload()
  await expect(lane(page, 'A')).toBeVisible()
  await expect(panel(page)).toHaveCount(0)
  await expect(tab(page)).toContainText('\\')
  await page.keyboard.press('\\')
  await expect(panel(page)).toBeVisible()
  await page.reload()
  await expect(panel(page)).toBeVisible()
})

test('half screen: the panel lies over the lanes', async ({ page }) => {
  await page.setViewportSize({ width: 743, height: 730 })
  await page.goto('/#/now')
  const a = lane(page, 'A')
  await expect(a).toBeVisible()
  const w = (await a.boundingBox())!.width
  await page.keyboard.press('\\') // hide
  await page.keyboard.press('\\') // show again
  await expect(panel(page)).toBeVisible()
  expect((await a.boundingBox())!.width).toBe(w) // not squeezed by the panel
  await page.screenshot({ path: `${shots}/e2e-half-743.png` })
})
