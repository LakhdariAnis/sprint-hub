import { mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1205: a day lane and a parallel sprint of the same project on Now, beside a second lane.
const shots = '../sprint/shots/1205'
const sizes = [[1440, 900], [743, 730]]
const NAME = 'aa-twin-now'
const OTHER = 'ab-other-now'

test('Now: the parallel sprint has its own card; it asks, is stopped by keyboard and goes', async ({ page, request }) => {
  test.setTimeout(240_000)
  const twin = await sprintProject(request, NAME, [{ id: '1191', tasks: 80 }, { id: '2191', sprint: 2, tasks: 80 }, { id: '2192', sprint: 2 }, { id: '2193', sprint: 2 }], 'workspace: 4\nparallel: [2]\n')
  const other = await sprintProject(request, OTHER, [{ id: '3191' }])
  const today = await page.evaluate(() => new Date().toLocaleDateString('sv'))
  const before = await (await request.get(`/days/${today}`)).json()
  const lanes = [{ project: NAME, mode: 'with-me', goal: '1191' }, { project: OTHER, mode: 'with-me', goal: '3191' }]
  expect((await request.put(`/days/${today}`, { data: { shifts: { day: '0-24' }, projects: lanes } })).status()).toBe(200)
  expect((await request.post(`/days/${today}/start`)).status()).toBe(200)
  expect((await request.post(`/projects/${NAME}/bulk`, { data: { count: 2, sprint: 2 } })).status()).toBe(200)

  await page.goto('/#/now')
  const lane = page.getByRole('article', { name: `Lane A: ${NAME}` })
  const card = page.getByRole('article', { name: `Lane A, sprint 2: ${NAME}` })
  const cards = page.getByRole('region', { name: 'Lanes' }).locator('article:not(.mail)')
  await expect(card.locator('.state')).toContainText('Agent running')
  await expect(card.locator('.nm')).toHaveText(`${NAME}· sprint 2`)
  await expect(card.locator('.cur')).toContainText('2191')
  await expect(card.locator('.q')).toContainText(['2192'])
  await expect(cards).toHaveCount(3)
  await expect(cards.nth(1)).toHaveAccessibleName(`Lane A, sprint 2: ${NAME}`)

  // The parallel step asks: its card says so, the day lane does not.
  await mkdir(join(twin.repo, 'sprint', 'questions'), { recursive: true })
  await writeFile(join(twin.repo, 'sprint', 'questions', '2191.md'), '# Step 2191\n- [ ] Which name?\n')
  await expect(card.locator('.state')).toHaveText('Asks you', { timeout: 20_000 })
  await expect(lane.locator('.state')).toContainText('Agent running')
  const panel = page.getByRole('complementary', { name: 'Needs you' })
  await expect(panel).toContainText(`${NAME} · sprint 2 · 2191 asks`)

  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    if (width < 1000) await page.keyboard.press('\\') // the panel lies over the lanes
    if (width < 1000) await expect(panel).toBeHidden()
    await expect.poll(() => page.evaluate(() => [...document.querySelectorAll('.lane, .lane .nm b, .keys')].every((e) => e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().right <= innerWidth))).toBe(true)
    await page.screenshot({ path: `${shots}/now-${width}.png` })
    if (width < 1000) {
      await card.scrollIntoViewIfNeeded() // one column here: the card is under its lane
      await page.screenshot({ path: `${shots}/now-card-${width}.png` })
    }
  }
  await page.keyboard.press('\\')
  await expect(panel).toBeVisible()
  await page.waitForTimeout(300) // its slide in
  await page.screenshot({ path: `${shots}/needs-743.png` })
  await page.setViewportSize({ width: 1440, height: 900 })

  // `a` again moves from lane A to its parallel card, and around; arrows go through all cards.
  await page.keyboard.press('a')
  await expect(card).toHaveClass(/focus/)
  await page.keyboard.press('a')
  await expect(lane).toHaveClass(/focus/)
  await page.keyboard.press('ArrowRight')
  await expect(card).toHaveClass(/focus/)
  await page.keyboard.press('s')
  await expect(page.getByText('sprint 2 is not part of the day plan')).toBeVisible()
  await page.keyboard.press('p')
  await expect(page.getByText('sprint 2 is not part of the day plan')).toBeVisible()
  const focused = page.waitForResponse((r) => r.url().includes(`/projects/${NAME}/focus`))
  await page.keyboard.press('w')
  expect(await (await focused).json()).toMatchObject({ workspace: 4 })
  await page.keyboard.press('o')
  await expect(page).toHaveURL(new RegExp(`${NAME}/2191$`))
  // The sidebar names the sprint of an open step.
  await expect(page.getByRole('link', { name: `${NAME} sprint 2 2191` })).toBeVisible()
  await page.screenshot({ path: `${shots}/sidebar-1440.png` })
  await page.goto('/#/now')

  // x asks, y stops: 2192 is dropped, 2191 goes on and keeps its card.
  await page.keyboard.press('a')
  await expect(card).toHaveClass(/focus/)
  await page.keyboard.press('x')
  await expect(page.getByRole('alertdialog', { name: `Stop the queue of ${NAME}, sprint 2?` })).toBeVisible()
  await page.screenshot({ path: `${shots}/stop-1440.png` })
  await page.keyboard.press('y')
  await expect(card.locator('.q.none')).toBeVisible()
  await expect(card.locator('.cur')).toContainText('2191')
  // Done: the card goes, the day lane stays.
  await expect(card).toHaveCount(0, { timeout: 120_000 })
  await expect(lane).toBeVisible()

  // A run that stops itself: the card says why until x dismisses it.
  await writeFile(join(twin.repo, 'sprint', 'bulk', '2192-decisions.md'), 'STOPPED: the sensor is not there\n')
  expect((await request.post(`/projects/${NAME}/bulk`, { data: { count: 2, sprint: 2 } })).status()).toBe(200)
  await expect(card.locator('.state')).toHaveText('Stopped: the sensor is not there', { timeout: 30_000 })
  await expect(panel).toContainText('2192 stopped')
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    if (width < 1000) await page.keyboard.press('\\')
    if (width < 1000) await expect(panel).toBeHidden()
    await card.scrollIntoViewIfNeeded()
    await page.screenshot({ path: `${shots}/stopped-${width}.png` })
  }
  await expect(card).toHaveClass(/focus/)
  await page.keyboard.press('x')
  await expect(card).toHaveCount(0)
  await expect(cards).toHaveCount(2)

  await request.put(`/days/${today}`, { data: { shifts: before.shifts, own_time: before.own_time, projects: before.projects } })
  await twin.cleanup()
  await other.cleanup()
})
