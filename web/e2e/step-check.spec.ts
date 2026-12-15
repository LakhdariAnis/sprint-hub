import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 908: check and approve on the Step page. Projects of its own; the day's plan is swapped while it runs and put back.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/908'
const today = () => new Date().toLocaleDateString('sv')
let cleanups: (() => Promise<void>)[] = []
let before: Record<string, unknown> = {}
let a: Awaited<ReturnType<typeof sprintProject>>
let b: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  before = await (await request.get(`/days/${today()}`)).json()
  // `review: step`, so `a` shows on a lane's step too; the work branch gives the merge something to do.
  a = await sprintProject(request, 'chk-a', [{ id: '9801', tasks: 2 }, { id: '9802', tasks: 12 }], '', 'step')
  b = await sprintProject(request, 'chk-b', [{ id: '9811', tasks: 2, work: { file: 'b1.txt', text: 'b1\n' } }, { id: '9812', tasks: 2 }, { id: '9813', tasks: 2 }], '', 'step')
  cleanups.push(a.cleanup, b.cleanup)
  const plan = { shifts: { day: '0-24' }, projects: [{ project: 'chk-a', mode: 'with-me', goal: '9802' }] }
  expect((await request.put(`/days/${today()}`, { data: plan })).status()).toBe(200)
})
test.afterAll(async ({ request }) => {
  await request.post(`/days/${today()}/stop`)
  const projects = (before.projects as { project: string; mode: string; goal: string }[]).map(({ project, mode, goal }) => ({ project, mode, goal }))
  expect((await request.put(`/days/${today()}`, { data: { shifts: before.shifts, own_time: before.own_time, projects } })).status()).toBe(200)
  for (const c of cleanups) await c()
})

test('y on a with-me step starts the next and lands on Now; Esc stays', async ({ page, request }) => {
  expect((await request.post(`/days/${today()}/start`)).status()).toBe(200)
  await expect.poll(async () => (await a.step(request, '9801'))?.state, { timeout: 20_000 }).toBe('done')
  await page.goto('/#/steps/chk-a/9801')
  const bar = page.getByRole('group', { name: 'Check this step' })
  await expect(bar).toContainText('Looked at it?')
  await expect(bar).toContainText('next: 9802 starts')
  await page.screenshot({ path: `${shots}/e2e-bar-1440.png` })
  await page.setViewportSize({ width: 743, height: 730 })
  await page.screenshot({ path: `${shots}/e2e-bar-743.png` })
  await page.keyboard.press('y')
  await expect(page.locator('p[role=status]')).toContainText('Checked · 9802 started')
  await page.keyboard.press('Escape') // in that moment: stays
  await page.waitForTimeout(1600)
  await expect(page).toHaveURL(/#\/steps\/chk-a\/9801$/)
  await expect(bar).not.toContainText('Looked at it?') // checked; Approve stays: it is a review: step project
  expect((await a.step(request, '9802')).state).toBe('doing')
  await page.goto('/#/steps/chk-a/9801')
  await expect(bar).not.toContainText('Looked at it?') // nothing left to check
})

test('y without Esc goes back to Now', async ({ page, request }) => {
  await expect.poll(async () => (await a.step(request, '9802'))?.state, { timeout: 30_000 }).toBe('done')
  await page.goto('/#/steps/chk-a/9802')
  await expect(page.getByRole('group', { name: 'Check this step' })).toContainText('Looked at it?')
  await page.keyboard.press('y')
  await expect(page).toHaveURL(/#\/now$/, { timeout: 5000 })
})

test('a on a review: step step: hours, Enter, merged', async ({ page, request }) => {
  await b.run(request, '9811')
  await page.goto('/#/steps/chk-b/9811')
  await expect(page.getByRole('group', { name: 'Check this step' })).toBeVisible()
  await expect(page.getByRole('button', { name: /^Checked/ })).toHaveCount(0) // no lane: no y
  await page.keyboard.press('a')
  await expect(page.getByText(/ into main\?/)).toBeVisible()
  await page.screenshot({ path: `${shots}/e2e-approve-1440.png` })
  await page.keyboard.type('1.5')
  await page.keyboard.press('Enter')
  await expect(page.locator('p[role=status]')).toContainText('9811 merged into main')
  expect((await b.step(request, '9811')).state).toBe('approved')
  expect(b.git('log', '--oneline', 'main')).toContain('9811')
})

test('c asks for changes, Esc leaves the box', async ({ page, request }) => {
  await b.run(request, '9812')
  await page.goto('/#/steps/chk-b/9812')
  await page.keyboard.press('c')
  const box = page.getByLabel('Review comment')
  await expect(box).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(box).not.toBeFocused()
  await page.keyboard.press('c')
  await page.keyboard.type('rename it')
  await page.keyboard.press('Enter')
  await expect.poll(async () => (await b.step(request, '9812')).state).toBe('changes')
})

test('a step with no bar has no check bar, and A approves nothing on Review', async ({ page }) => {
  await page.goto('/#/steps/chk-b/9813')
  await expect(page.getByRole('group', { name: 'Check this step' })).toHaveCount(0)
  await page.goto('/#/review')
  await page.keyboard.press('Shift+A')
  await expect(page.getByText(/^Approve and merge all/)).toHaveCount(0)
})
