import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 904: the Tomorrow screen. Three projects of its own (3 steps each) in the demo's vault, and a far day, so no plan of the demo is touched.
test.describe.configure({ mode: 'serial' })
const DAY = '2031-03-04'
const NAMES = ['tmw-a', 'tmw-b', 'tmw-c']
const shots = '../sprint/shots/904'
let cleanups: (() => Promise<void>)[] = []

test.beforeAll(async ({ request }) => {
  for (const n of NAMES) cleanups.push((await sprintProject(request, n, [{ id: '9801' }, { id: '9802' }, { id: '9803' }])).cleanup)
})
test.afterAll(async () => {
  for (const c of cleanups) await c()
})

const card = (page: Page, name: string) => page.getByRole('article', { name, exact: true })
const sum = (page: Page, name: string) => card(page, name).locator('.sumline')
const status = (page: Page) => page.locator('.keys .msg')
async function open(page: Page, hash = `#/tomorrow/${DAY}`) {
  await page.goto(`/${hash}`)
  await expect(card(page, NAMES[0])).toBeVisible()
}
// ← → until the focus ring is on `name`.
async function focus(page: Page, name: string) {
  for (let i = 0; i < 30 && (await page.locator('.card.focus').getAttribute('aria-label')) !== name; i++) await page.keyboard.press('ArrowRight')
  await expect(page.locator('.card.focus')).toHaveAttribute('aria-label', name)
}
const at = (h: number) => new Date(new Date().setHours(h, 0, 0, 0))
const date = (plus: number) => new Date(Date.now() + plus * 86_400_000).toLocaleDateString('sv') // YYYY-MM-DD, local
const pressed = (page: Page) => page.getByRole('group', { name: 'Which day' }).locator('[aria-pressed="true"]')
const saved = async (page: Page) => (await page.request.get(`/days/${DAY}`)).json()

test('every key changes what the screen says', async ({ page }) => {
  await open(page)
  await expect(sum(page, 'tmw-a')).toHaveText(/off that day|^off /)
  await focus(page, 'tmw-a')
  await page.keyboard.press('ArrowLeft')
  await expect(page.locator('.card.focus')).not.toHaveAttribute('aria-label', 'tmw-a')
  await page.keyboard.press('l')
  await expect(page.locator('.card.focus')).toHaveAttribute('aria-label', 'tmw-a')

  await page.keyboard.press(' ')
  await expect(sum(page, 'tmw-a')).toHaveText(/^1 step · ~\d+ min of Claude$/)
  await expect(card(page, 'tmw-a').locator('.tag')).toHaveText('A')
  await expect(status(page)).toContainText('tmw-a on: goal 9801')

  await page.keyboard.press('ArrowDown')
  await expect(sum(page, 'tmw-a')).toHaveText(/^2 steps/)
  await page.keyboard.press('j')
  await expect(sum(page, 'tmw-a')).toHaveText(/^3 steps .* sprint done$/)
  await page.keyboard.press('ArrowDown') // past the end: stays
  await expect(sum(page, 'tmw-a')).toHaveText(/^3 steps/)
  await expect(status(page)).toContainText('the last step')
  await page.keyboard.press('ArrowUp')
  await page.keyboard.press('k')
  await page.keyboard.press('k') // before the start: stays
  await expect(sum(page, 'tmw-a')).toHaveText(/^1 step /)
  await expect(status(page)).toContainText('the first step')
  await expect(card(page, 'tmw-a').locator('.flag')).toHaveCount(1)
  await page.keyboard.press('e')
  await expect(card(page, 'tmw-a').locator('.st.goal')).toContainText('9803')

  await page.keyboard.press('m')
  await expect(card(page, 'tmw-a').getByRole('button', { name: 'alone' })).toHaveAttribute('aria-pressed', 'true')
  await page.keyboard.press('m')
  await expect(card(page, 'tmw-a').getByRole('button', { name: 'with me' })).toHaveAttribute('aria-pressed', 'true')

  await page.keyboard.press(' ') // off keeps the last goal
  await expect(sum(page, 'tmw-a')).toHaveText(/^off /)
  await page.keyboard.press(' ')
  await expect(card(page, 'tmw-a').locator('.st.goal')).toContainText('9803')

  const day = page.getByRole('button', { name: /^Day / })
  await page.keyboard.press('d')
  await expect(day).toHaveAttribute('aria-pressed', 'false')
  await page.keyboard.press('n')
  await expect(page.getByText('Day off. Nothing planned.')).toBeVisible()
  await page.keyboard.press('d')
  await page.keyboard.press('n')
  await expect(page.getByText('Day off. Nothing planned.')).toHaveCount(0)

  // a click on a row sets the goal there
  await card(page, 'tmw-a').getByRole('button', { name: 'tmw-a goal 9802' }).click()
  await expect(sum(page, 'tmw-a')).toHaveText(/^2 steps/)
})

test('save writes the day file and a reload brings the same plan back', async ({ page }) => {
  await open(page)
  await focus(page, 'tmw-b')
  await page.keyboard.press(' ')
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('m') // alone
  await focus(page, 'tmw-a')
  await page.keyboard.press(' ')
  await page.keyboard.press('e')
  await page.keyboard.press('n') // no night shift
  await page.keyboard.press('Enter')
  await expect(status(page)).toContainText(`saved ~/Hub/days/${DAY}.md`)
  const day = await saved(page)
  expect(day.shifts).toEqual({ day: '10-19' })
  expect(day.projects.map((l: { project: string; mode: string; goal: string }) => [l.project, l.mode, l.goal])).toEqual([['tmw-b', 'alone', '9802'], ['tmw-a', 'with-me', '9803']])

  await page.reload()
  await expect(card(page, 'tmw-a')).toBeVisible()
  await expect(card(page, 'tmw-b').locator('.tag')).toHaveText('A')
  await expect(card(page, 'tmw-a').locator('.tag')).toHaveText('B')
  await expect(sum(page, 'tmw-b')).toHaveText(/^2 steps/)
  await expect(card(page, 'tmw-b').getByRole('button', { name: 'alone' })).toHaveAttribute('aria-pressed', 'true')
  await expect(sum(page, 'tmw-a')).toHaveText(/sprint done/)
  await expect(page.getByRole('button', { name: /^Night / })).toHaveAttribute('aria-pressed', 'false')
})

test('a third project with me warns and Save still works', async ({ page }) => {
  await open(page)
  for (const n of NAMES) {
    await focus(page, n)
    if (await sum(page, n).textContent().then((t) => t?.startsWith('off'))) await page.keyboard.press(' ')
    if ((await card(page, n).getByRole('button', { name: 'with me' }).getAttribute('aria-pressed')) !== 'true') await page.keyboard.press('m')
  }
  await expect(page.getByRole('status').filter({ hasText: '3 projects with me' })).toBeVisible()
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.screenshot({ path: `${shots}/10-warn-1440.png` })
  await page.keyboard.press('Enter')
  await expect(status(page)).toContainText('saved')
  expect((await saved(page)).projects).toHaveLength(3)
  await page.keyboard.press('m') // alone: the warning goes
  await expect(page.getByText('3 projects with me')).toHaveCount(0)
})

test('opens on today until 05:00, else on tomorrow; today says when no shift is left', async ({ page }) => {
  await page.clock.setFixedTime(at(1))
  await open(page, '#/tomorrow')
  await expect(pressed(page)).toContainText('Today')
  await expect(page.getByText('No shift is left today')).toHaveCount(0)
  await page.clock.setFixedTime(at(14))
  await page.reload()
  await expect(pressed(page)).toContainText('Tomorrow')
  await page.clock.setFixedTime(at(20))
  await open(page, `#/tomorrow/${date(0)}`)
  await expect(page.getByText('No shift is left today')).toHaveCount(0) // the night shift is still to come
  await page.keyboard.press('n')
  await expect(page.getByText('No shift is left today. You can still save.')).toBeVisible()
})

test('t switches to the day after; leaving with changes asks first', async ({ page }) => {
  await page.clock.setFixedTime(at(14))
  await open(page, '#/tomorrow')
  const iso = date(2)
  await page.keyboard.press('t')
  await expect(page).toHaveURL(new RegExp(`#/tomorrow/${iso}$`))
  await expect(card(page, 'tmw-a')).toBeVisible()
  await page.keyboard.press('t') // round to today
  await expect(page).toHaveURL(new RegExp(`#/tomorrow/${date(0)}$`))
  await expect(pressed(page)).toContainText('Today')
  await page.keyboard.press('t')
  await expect(page).toHaveURL(/#\/tomorrow$/)

  await expect(card(page, 'tmw-a')).toBeVisible()
  await focus(page, 'tmw-c')
  await page.keyboard.press('d') // a change, not saved
  await page.keyboard.press('g')
  await page.keyboard.press('p')
  const dialog = page.getByRole('alertdialog', { name: 'Leave without saving?' })
  await expect(dialog).toBeVisible()
  await page.keyboard.press('n') // stay
  await expect(dialog).toHaveCount(0)
  await expect(page).toHaveURL(/#\/tomorrow$/)
  await page.keyboard.press('t') // a day switch asks too
  await expect(dialog).toBeVisible()
  await page.keyboard.press('y')
  await expect(page).toHaveURL(new RegExp(`#/tomorrow/${iso}$`))
  // saved: no question
  await expect(card(page, 'tmw-a')).toBeVisible()
  await page.keyboard.press('d')
  await page.keyboard.press('Enter')
  await expect(status(page)).toContainText('saved')
  await page.keyboard.press('g')
  await page.keyboard.press('p')
  await expect(page).toHaveURL(/#\/projects$/)
})

for (const [name, size] of [['1440', { width: 1440, height: 900 }], ['743', { width: 743, height: 730 }]] as const) {
  test(`screenshot and fit at ${name}`, async ({ page }) => {
    await page.setViewportSize(size)
    await open(page)
    await focus(page, 'tmw-b')
    await page.screenshot({ path: `${shots}/20-tomorrow-${name}.png` })
    // nothing cut: no sideways scroll, every card inside the page
    const over = await page.evaluate(() => {
      const m = document.querySelector('main')!
      return m.scrollWidth - m.clientWidth
    })
    expect(over).toBeLessThanOrEqual(0)
    await expect(card(page, 'tmw-b')).toBeInViewport()
    await expect(page.locator('.card.focus')).toHaveCSS('outline-color', /rgb/)
  })
}
