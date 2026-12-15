import { appendFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 911a: one whole day, by keyboard, on a fake clock. hubd's clock moves through `/demo/clock`, the page's through
// `page.clock`. The "next day" is the real today: runs keep the wall clock and close sprint sums own time over their dates.
// Four projects of its own (new names each run, so a repeat never finds the last run's lanes); today's plan is put back.
// It moves hubd's clock: it runs alone, last (playwright.config.ts), and its repeats one at a time (`--workers=1`).
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/911a'
let [A, B, C, D] = ['', '', '', '']
const iso = (d: Date) => `${d.toLocaleDateString('sv')}T${d.toTimeString().slice(0, 8)}`
const today = () => new Date().toLocaleDateString('sv')
const at = (days: number, hour: number) => {
  const d = new Date()
  return new Date(d.getFullYear(), d.getMonth(), d.getDate() + days, hour)
}
let cleanups: (() => Promise<void>)[] = []
let before: Record<string, unknown> = {}
let b: Awaited<ReturnType<typeof sprintProject>>
let c: Awaited<ReturnType<typeof sprintProject>>
let d: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  const run = Date.now().toString(36).slice(-5) // here, not at load: one worker loads the file once for all repeats
  ;[A, B, C, D] = ['a', 'b', 'c', 'd'].map((x) => `df-${x}-${run}`)
  before = await (await request.get(`/days/${today()}`)).json()
  const a = await sprintProject(request, A, [{ id: '9601' }, { id: '9602' }])
  b = await sprintProject(request, B, [{ id: '9611' }, { id: '9612', tasks: 8 }])
  c = await sprintProject(request, C, [{ id: '9621' }, { id: '9622', spec: 'Bulk: no — discussion: Anis picks the format\n\n' }])
  d = await sprintProject(request, D, [{ id: '9631' }, { id: '9632' }])
  cleanups.push(a.cleanup, b.cleanup, c.cleanup, d.cleanup)
  await appendFile(join(b.repo, 'sprint', 'README.md'), '| 2 | personal | 2026-W50 | 0.2.0 | Next | 10 h | | planned |\n')
  // Nothing planned yet for the day to plan: every card starts off.
  expect((await request.put(`/days/${today()}`, { data: { shifts: { day: '10-19' }, projects: [] } })).status()).toBe(200)
})
test.afterAll(async ({ request }) => {
  await request.post('/demo/clock', { data: { at: null } })
  await request.post(`/days/${today()}/stop`)
  const projects = (before.projects as { project: string; mode: string; goal: string }[]).map(({ project, mode, goal }) => ({ project, mode, goal }))
  expect((await request.put(`/days/${today()}`, { data: { shifts: before.shifts, own_time: before.own_time, projects } })).status()).toBe(200)
  for (const c of cleanups) await c()
})

// hubd and the page on one clock.
async function clock(page: Page, when: Date) {
  const r = await page.request.post('/demo/clock', { data: { at: iso(when) } })
  expect(r.status(), await r.text()).toBe(200)
  await page.clock.setFixedTime(when)
}
const status = (page: Page) => page.locator('.keys .msg')
const card = (page: Page, name: string) => page.getByRole('article', { name, exact: true })
const lane = (page: Page, letter: string) => page.getByRole('article', { name: new RegExp(`^Lane ${letter}:`) })
const panel = (page: Page) => page.getByRole('complementary', { name: 'Needs you' })
const state = async (p: typeof b, page: Page, id: string) => (await p.step(page.request, id)).state
async function shoot(page: Page, name: string) {
  await page.screenshot({ path: `${shots}/${name}-1440.png` })
  await page.setViewportSize({ width: 743, height: 730 })
  await page.screenshot({ path: `${shots}/${name}-743.png` })
  await page.setViewportSize({ width: 1440, height: 900 })
}

test('the evening before: Tomorrow by keyboard only plans the day', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await clock(page, at(-1, 21))
  await page.goto('/#/now')
  await page.keyboard.press('3')
  await expect(page).toHaveURL(/#\/tomorrow$/)
  await expect(card(page, A)).toBeVisible()
  const plan = async (name: string, keys: string[]) => {
    for (let i = 0; i < 40 && (await page.locator('.card.focus').getAttribute('aria-label')) !== name; i++) await page.keyboard.press('ArrowRight')
    await expect(page.locator('.card.focus')).toHaveAttribute('aria-label', name)
    for (const k of keys) await page.keyboard.press(k)
  }
  await plan(A, [' ', 'ArrowDown', 'm']) // alone, to 9602
  await plan(B, [' ', 'ArrowDown']) // with me, to 9612
  await plan(C, [' ', 'ArrowDown', 'm']) // alone, to 9622 (Bulk: no)
  await expect(card(page, A).locator('.tag')).toHaveText('A')
  await expect(card(page, B).locator('.tag')).toHaveText('B')
  await expect(card(page, C).locator('.tag')).toHaveText('C')
  await expect(card(page, C).getByRole('button', { name: 'alone' })).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('Enter')
  await expect(status(page)).toContainText(`saved ~/Hub/days/${today()}.md`)
  await shoot(page, '1-tomorrow')
  const day = await (await page.request.get(`/days/${today()}`)).json()
  expect(day.shifts.day).toBe('10-19')
  expect(day.projects.map((l: { project: string; mode: string; goal: string }) => [l.project, l.mode, l.goal])).toEqual([
    [A, 'alone', '9602'],
    [B, 'with-me', '9612'],
    [C, 'alone', '9622'],
  ])
})

test('the next day: Enter starts, alone runs to its goal, with me waits for checked, Bulk: no waits in Needs you', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await clock(page, at(0, 10))
  await page.goto('/#/now')
  await expect(page.getByRole('button', { name: /Start the day/ })).toBeVisible()
  await expect(state(b, page, '9611')).resolves.toBe('todo') // nothing starts by itself
  await page.keyboard.press('Enter')
  await expect(lane(page, 'C')).toBeVisible()

  await expect(lane(page, 'A')).toContainText('At its goal', { timeout: 30_000 })
  const check = panel(page).getByRole('group', { name: `${B} 9611: check` })
  const bulkNo = panel(page).getByRole('group', { name: `${C} 9622: open` })
  await expect(check).toBeVisible({ timeout: 20_000 })
  await expect(bulkNo).toBeVisible({ timeout: 20_000 })
  await expect(lane(page, 'B')).toContainText('Waits for you to check')
  await expect(lane(page, 'C')).toContainText('Anis picks the format') // the Bulk: no reason
  expect(await state(b, page, '9612')).toBe('todo') // the next waits for checked
  expect(await state(c, page, '9622')).toBe('todo') // Bulk: no never starts alone
  await shoot(page, '2-now-needs')

  // Enter on the check item opens its step; y = checked, the next starts and the page goes back to Now.
  for (let i = 0; i < 6 && !(await check.getAttribute('class'))?.includes('focus'); i++) await page.keyboard.press('j')
  await expect(check).toHaveClass(/focus/)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`#/steps/${B}/9611$`))
  await expect(page.getByRole('group', { name: 'Check this step' })).toContainText('next: 9612 starts')
  await shoot(page, '3-step-check')
  await page.keyboard.press('y')
  await expect(page.locator('p[role=status]')).toContainText('Checked · 9612 started')
  await expect(page).toHaveURL(/#\/now$/, { timeout: 5000 })
  await expect.poll(() => state(b, page, '9612')).toMatch(/doing|done/)
  await expect(check).toHaveCount(0)
  await expect(bulkNo).toBeVisible() // still waits for Anis
  await shoot(page, '4-now-next')
})

test('the evening: own time with digits, close sprint shows the summed hours', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await clock(page, at(0, 20))
  await page.goto('/#/now')
  await expect(lane(page, 'A')).toBeVisible()
  await page.keyboard.press('3')
  const row = (name: string) => page.getByRole('group', { name: `Your time on ${name}`, exact: true })
  await expect(row(B).locator('.tag')).toHaveText('B')
  await page.keyboard.press('Tab')
  const own = async () => (await (await page.request.get(`/days/${today()}`)).json()).own_time
  for (const [name, key, hours] of [[B, '2', 2], [A, '1', 1]] as const) {
    for (let i = 0; i < 12 && !(await row(name).evaluate((e) => e.classList.contains('focus'))); i++) await page.keyboard.press('ArrowRight')
    await expect(row(name)).toHaveClass(/focus/)
    await page.keyboard.press(key)
    await expect.poll(async () => (await own())[name]).toBe(hours)
  }
  await shoot(page, '5-own-time')

  await page.goto(`/#/projects/${B}`)
  await expect(page.getByRole('button', { name: 'Sprint 1' })).toBeVisible()
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill('close sprint')
  await page.keyboard.press('Enter')
  const close = page.getByRole('dialog', { name: /Close sprint/ })
  await expect(close.getByLabel('Your hours not in a run')).toHaveValue('2')
  await expect(close.getByTestId('own-source')).toContainText('From your day files: 2 h over 1 day')
  await shoot(page, '6-close')
  await page.keyboard.press('Escape')
  await expect(close).toBeHidden()
})

test('shifts: a step due before the shift waits and starts when it opens', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  const plan = { shifts: { day: '10-19' }, projects: [{ project: D, mode: 'with-me', goal: '9632' }] }
  expect((await page.request.put(`/days/${today()}`, { data: plan })).status()).toBe(200)
  await clock(page, at(0, 8))
  await page.goto('/#/now')
  await expect(page.getByRole('button', { name: /Start the day/ })).toBeVisible()
  await page.keyboard.press('Enter')
  await expect(lane(page, 'A')).toContainText('Waits for the next shift')
  await expect(page.getByText('outside the shifts, next 10:00')).toBeVisible()
  await page.waitForTimeout(2000) // a fake run would be done by now
  expect(await state(d, page, '9631')).toBe('todo')
  await shoot(page, '7-shift-waits')
  await clock(page, at(0, 10))
  await expect.poll(() => state(d, page, '9631')).toMatch(/doing|done/)
  await expect(lane(page, 'A')).not.toContainText('Waits for the next shift')
})
