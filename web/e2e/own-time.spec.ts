import { appendFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 905: today's own-time strip on Tomorrow, and the close panel's hours box filled from it. Two projects of their own
// whose steps ran today by hand (so they show in the strip without a letter, and the sprint's dates include today).
test.describe.configure({ mode: 'serial' })
const NAMES = ['own-a', 'own-b']
const shots = '../sprint/shots/905'
let cleanups: (() => Promise<void>)[] = []

test.beforeAll(async ({ request }) => {
  for (const n of NAMES) {
    const p = await sprintProject(request, n, [{ id: '9501' }])
    await p.run(request, '9501')
    cleanups.push(p.cleanup)
    await appendFile(join(p.repo, 'sprint', 'README.md'), '| 2 | personal | 2026-W50 | 0.2.0 | Next | 10 h | | planned |\n')
  }
})
test.afterAll(async () => {
  for (const c of cleanups) await c()
})

const today = () => new Date().toLocaleDateString('sv') // YYYY-MM-DD, local
const own = async (page: Page) => (await (await page.request.get(`/days/${today()}`)).json()).own_time
const row = (page: Page, name: string) => page.getByRole('group', { name: `Your time on ${name}`, exact: true })
const status = (page: Page) => page.locator('.keys .msg')

test('Tab, arrows and digits set the pills and the day file has them', async ({ page }) => {
  await page.clock.setFixedTime(new Date(new Date().setHours(12, 0, 0, 0)))
  await page.goto('/#/tomorrow')
  await expect(row(page, 'own-a')).toBeVisible()
  await expect(row(page, 'own-a').locator('.tag')).toHaveText('–') // ran by hand: no lane
  await page.screenshot({ path: `${shots}/e2e-strip-1440.png` })

  await page.keyboard.press('Tab')
  await expect(status(page)).toContainText('set your time')
  for (let i = 0; i < 8 && !(await row(page, 'own-a').evaluate((e) => e.classList.contains('focus'))); i++) await page.keyboard.press('ArrowRight')
  await expect(row(page, 'own-a')).toHaveClass(/focus/)

  await page.keyboard.press('2')
  await expect(row(page, 'own-a').getByRole('button', { name: /2 h$/ })).toHaveAttribute('aria-pressed', 'true')
  await expect.poll(async () => (await own(page))['own-a']).toBe(2)
  await page.keyboard.press('.')
  await expect.poll(async () => (await own(page))['own-a']).toBe(0.5)
  await page.keyboard.press('3')
  await expect.poll(async () => (await own(page))['own-a']).toBe(3)
  await page.keyboard.press('0')
  await expect.poll(async () => (await own(page))['own-a']).toBe(0)
  await expect(status(page)).toContainText('saved')

  // Another project, one key: the first one keeps its time.
  for (let i = 0; i < 8 && !(await row(page, 'own-b').evaluate((e) => e.classList.contains('focus'))); i++) await page.keyboard.press('ArrowRight')
  await page.keyboard.press('1')
  await expect.poll(async () => (await own(page))['own-b']).toBe(1)
  expect((await own(page))['own-a']).toBe(0)
  await page.screenshot({ path: `${shots}/e2e-strip-keys-1440.png` })

  // Back on the cards, the digits are the tabs again (4 = Projects).
  await page.keyboard.press('Tab')
  await expect(status(page)).toContainText('tomorrow:')
  await page.keyboard.press('4')
  await expect(page).toHaveURL(/#\/projects$/)
})

test('a pill click saves too, and a reload shows it', async ({ page }) => {
  await page.clock.setFixedTime(new Date(new Date().setHours(12, 0, 0, 0)))
  await page.goto('/#/tomorrow')
  await row(page, 'own-b').getByRole('button', { name: /own-b 1 h$/ }).click()
  await expect.poll(async () => (await own(page))['own-b']).toBe(1)
  await page.reload()
  await expect(row(page, 'own-b').getByRole('button', { name: /own-b 1 h$/ })).toHaveAttribute('aria-pressed', 'true')
})

test('close sprint: the hours box holds the sum of the days, with its source', async ({ page }) => {
  await page.request.put(`/days/${today()}/own-time`, { data: { project: 'own-a', hours: 2 } })
  await page.goto('/#/projects/own-a')
  await expect(page.getByRole('button', { name: 'Sprint 1' })).toBeVisible()
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill('close sprint')
  await page.keyboard.press('Enter')
  const panel = page.getByRole('dialog', { name: /Close sprint/ })
  const box = panel.getByLabel('Your hours not in a run')
  await expect(box).toHaveValue('2')
  await expect(panel.getByTestId('own-source')).toContainText(/From your day files: 2 h over 1 day/)
  await page.screenshot({ path: `${shots}/e2e-close-1440.png` })
  await box.fill('2,5') // Anis can still change it
  await expect(panel.getByTestId('own-source')).toContainText('You changed it')
  await page.keyboard.press('Escape')
  await expect(panel).toBeHidden()
})
