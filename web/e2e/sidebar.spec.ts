import { expect, test, type Page } from '@playwright/test'

// Step 1102: collapsed or not, every open step says its project (icon, colour) and every chat which it is.
// hubd's answers are narrowed or faked, so specs that add projects or swap today's plan beside this one change nothing here.
const shots = '../sprint/shots/1102'
const sizes = [{ width: 1440, height: 900 }, { width: 743, height: 730 }]
const chats = [
  { id: 'c1', project: null, title: 'Fix the login bug', model: 'sonnet', effort: 'medium', used: 1, open: true },
  { id: 'c2', project: 'demo', title: 'Release notes draft', model: 'sonnet', effort: 'medium', used: 2, open: true },
]
const lane = (letter: string, project: string) => ({ lane: letter, project, name: project, mode: 'alone', goal: '1', workspace: null, state: 'idle', current: null, next: [] })
const now = {
  version: 1,
  day: { date: '2030-01-01', started: false, shift: 'day', ends: null, left: null, next_shift: null, shifts: [['day', '9-18']] },
  start: true, steps: { done: 0, planned: 0, items: [] }, strip: [], lanes: [lane('A', 'demo'), lane('B', 'notes')], needs: [], mail: null,
}

async function fake(page: Page) {
  await page.route('**/chats', (r) => (r.request().method() === 'GET' ? r.fulfill({ json: chats }) : r.continue()))
  await page.route('**/now', (r) => r.fulfill({ json: now }))
  await page.route('**/projects', async (r) => {
    const all: { id: string }[] = await (await r.fetch()).json()
    await r.fulfill({ json: all.filter((p) => ['demo', 'notes', 'internship'].includes(p.id)) })
  })
}

// settings.spec beside this one makes the page ask `/projects` again: an answer still on its way at the end is no failure.
test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

const sidebar = (page: Page) => page.locator('nav.sb')
const step = (page: Page, name: string) => sidebar(page).getByRole('link', { name, exact: true })
const tip = (page: Page) => page.getByRole('tooltip')
const colour = (page: Page, selector: string, prop: 'color' | 'backgroundColor') => page.locator(selector).first().evaluate((e, p) => getComputedStyle(e)[p], prop)

// Three steps of two projects, two chats and the unsaved New chat.
async function openRows(page: Page) {
  await fake(page)
  await page.goto('/#/steps/demo/201')
  await expect(step(page, 'demo 201')).toBeVisible()
  for (const [p, id] of [['demo', '202'], ['notes', '301']]) {
    await page.evaluate((h) => (location.hash = h), `#/steps/${p}/${id}`)
    await expect(step(page, `${p} ${id}`)).toBeVisible()
  }
  await page.evaluate(() => (location.hash = '#/chat'))
  await expect(step(page, 'New chat, unsaved')).toBeVisible()
}

for (const size of sizes) {
  test(`${size.width}x${size.height}: rows told apart, expanded and collapsed, tooltips`, async ({ page }) => {
    await page.setViewportSize(size)
    await openRows(page)
    const icon = (name: string) => step(page, name).locator('.pj svg path')
    await expect(icon('notes 301')).toBeVisible()
    expect(await icon('notes 301').getAttribute('d')).not.toBe(await icon('demo 201').getAttribute('d'))
    await page.screenshot({ path: `${shots}/expanded-${size.width}.png` })
    await step(page, 'demo 201').hover()
    await expect(tip(page)).toHaveCount(0)

    await page.locator('nav.sb button.hide').click()
    await expect(page.locator('nav.sb.rail')).toBeVisible()
    await expect(step(page, 'notes 301').locator('.pj')).toBeVisible()
    await expect(step(page, 'notes 301').locator('b')).toHaveText('301')
    await expect(step(page, 'Chat: Fix the login bug').locator('.ini')).toHaveText('Fix ')
    await expect(step(page, 'Chat: Release notes draft').locator('.ini')).toHaveText('Rele')
    await expect(step(page, 'Chat: Fix the login bug').locator('svg')).toBeVisible()
    await expect(step(page, 'New chat, unsaved').locator('svg')).toBeVisible()
    // Nothing is cut across the rail's width.
    const cut = await sidebar(page).locator('.pj, .tb b, .ini').evaluateAll((all) => all.filter((e) => e.scrollWidth > e.parentElement!.clientWidth).map((e) => e.textContent))
    expect(cut).toEqual([])
    await page.screenshot({ path: `${shots}/rail-${size.width}.png` })

    await step(page, 'notes 301').hover()
    await expect(tip(page)).toHaveText('notes · 301 · Parse the notes')
    await page.screenshot({ path: `${shots}/tip-${size.width}.png` })
    await page.mouse.move(size.width - 5, 5)
    await expect(tip(page)).toHaveCount(0)
    // Keyboard: Tab onto the rows.
    await step(page, 'Chat: Release notes draft').focus()
    await page.keyboard.press('Shift+Tab')
    await page.keyboard.press('Tab')
    await expect(tip(page)).toHaveText('Release notes draft')
    await page.keyboard.press('b')
    await expect(tip(page)).toHaveCount(0)
  })
}

test('a project has one colour in the sidebar, Projects, Tomorrow and Now', async ({ page }) => {
  await openRows(page)
  const mine = (name: string) => colour(page, `nav.sb a[aria-label="${name}"] .pj`, 'color')
  const [demo, notes] = [await mine('demo 201'), await mine('notes 301')]
  expect(demo).not.toBe(notes)
  await page.evaluate(() => (location.hash = '#/projects'))
  for (const [name, want] of [['demo', demo], ['notes', notes]]) await expect(page.locator('.lr.row', { has: page.getByText(name, { exact: true }) }).locator('.ic')).toHaveCSS('background-color', want)
  await page.evaluate(() => (location.hash = '#/now'))
  await expect(page.locator('li .tag')).toHaveCount(2)
  expect(await colour(page, 'li:has(b[title="demo"]) .tag', 'backgroundColor')).toBe(demo)
  expect(await colour(page, 'li:has(b[title="notes"]) .tag', 'backgroundColor')).toBe(notes)
  await page.screenshot({ path: `${shots}/now.png` })
  await page.evaluate(() => (location.hash = '#/tomorrow'))
  for (const [name, want] of [['demo', demo], ['notes', notes]]) {
    const card = page.getByRole('article', { name, exact: true })
    await expect(card).toBeVisible()
    if (!(await card.evaluate((e) => e.classList.contains('in')))) await card.getByRole('button', { name: new RegExp(`^${name} `) }).click()
    await expect(card.locator('.tag')).toHaveCSS('background-color', want)
  }
  await page.screenshot({ path: `${shots}/tomorrow.png` })
})

test('a hubd that sends no icon: the short name, as before', async ({ page }) => {
  await fake(page)
  await page.route('**/projects', async (r) => {
    const all: { icon?: string }[] = await (await r.fetch()).json()
    await r.fulfill({ json: all.map(({ icon: _, ...p }) => p) })
  })
  await page.goto('/#/steps/demo/201')
  await expect(step(page, 'demo 201').locator('.pj')).toHaveText('de')
  await page.evaluate(() => (location.hash = '#/projects'))
  await expect(page.locator('.lr.row', { has: page.getByText('demo', { exact: true }) }).locator('.ic')).toHaveText('de')
})
