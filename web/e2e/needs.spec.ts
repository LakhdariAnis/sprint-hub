import { writeFile, readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type APIRequestContext } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1113: a step that cannot start says which step it waits for. 9852 needs 9851;
// from the bulk test on it needs 9861 of sprint 2, which no run of sprint 1 brings in.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/1113'
const sizes = [[1440, 900], [743, 730]]
const NAME = 'aa-needs'
let p: Awaited<ReturnType<typeof sprintProject>>

async function needs(request: APIRequestContext, id: string, list: string) {
  const vault: string = (await (await request.get('/health')).json()).vault
  const file = join(vault, 'projects', NAME, 'steps', `${id}.md`)
  await writeFile(file, (await readFile(file, 'utf8')).replace(/^needs:.*\n/m, '').replace('by: claude\n', `by: claude\nneeds: [${list}]\n`))
  await expect.poll(async () => (await p.step(request, id)).blocked_by).toEqual(list ? [list] : [])
}

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, NAME, [{ id: '9851', title: 'Read the sensor' }, { id: '9852', title: 'Stop at the wall' }, { id: '9861', title: 'Buy the motor' }])
  const vault: string = (await (await request.get('/health')).json()).vault
  const other = join(vault, 'projects', NAME, 'steps', '9861.md')
  await writeFile(other, (await readFile(other, 'utf8')).replace('sprint: 1', 'sprint: 2'))
  await needs(request, '9852', '9851')
})
test.afterAll(async () => p.cleanup())

test('Project list: the blocked step is dimmed and says what it needs', async ({ page }) => {
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await page.goto(`/#/projects/${NAME}`)
    const rows = page.locator('.lr.grid')
    await expect(rows.nth(1)).toHaveClass(/blocked/)
    await expect(rows.nth(1).locator('.wait')).toHaveText('needs 9851')
    await expect(rows.nth(0).locator('.wait')).toHaveCount(0)
    await page.screenshot({ path: `${shots}/project-${width}.png` })
  }
})

test('Step page: Start is off and says why, the id is a link', async ({ page }) => {
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await page.goto(`/#/steps/${NAME}/9852`)
    await expect(page.getByRole('button', { name: /Start/ })).toBeDisabled()
    await expect(page.getByRole('note')).toHaveText('9852 cannot start: needs 9851 (todo)')
    await page.keyboard.press('s')
    await expect(page.getByText('9852 cannot start: needs 9851 (todo)')).toHaveCount(2)
    await page.screenshot({ path: `${shots}/step-${width}.png` })
    await page.getByRole('note').getByRole('link', { name: '9851' }).click()
    await expect(page).toHaveURL(new RegExp(`${NAME}/9851$`))
    await expect(page.getByRole('button', { name: /Start/ })).toBeEnabled()
    await expect(page.getByRole('note')).toHaveCount(0)
  }
  expect((await p.step(page.request, '9852')).state).toBe('todo')
})

test('B: a need queued before runs, one outside the list ends it', async ({ page }) => {
  const panel = page.getByRole('dialog', { name: 'Bulk run' })
  const run = panel.getByRole('list', { name: 'Steps it will run' }).getByRole('listitem')
  await page.goto(`/#/projects/${NAME}`)
  await expect(page.locator('.lr.grid').nth(1).locator('.wait')).toBeVisible()
  await page.keyboard.press('B')
  await expect(run).toHaveText([/9851/, /9852/])
  await page.keyboard.press('Escape')
  await needs(page.request, '9852', '9861')
  await expect(page.locator('.lr.grid').nth(1).locator('.wait')).toHaveText('needs 9861')
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await page.keyboard.press('B')
    await expect(run).toHaveText([/9851/])
    await expect(panel).toContainText('9852 ends the list: needs 9861 (todo)')
    await page.screenshot({ path: `${shots}/bulk-${width}.png` })
    await page.keyboard.press('Escape')
  }
})

test('Tomorrow: a goal behind a blocked step says where the run stops and why', async ({ page }) => {
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await page.goto('/#/tomorrow')
    const card = page.getByRole('article', { name: NAME })
    const halted = card.locator('.halted')
    await card.getByRole('button', { name: `${NAME} goal 9851` }).click()
    await expect(halted).toHaveCount(0)
    await page.keyboard.press('j')
    await expect(halted).toHaveText('The run stops at 9852: needs 9861 (todo)')
    await expect(card.getByText('stops here')).toBeVisible()
    await expect(page.locator('.msg')).toContainText('stops at 9852: needs 9861 (todo)')
    await card.scrollIntoViewIfNeeded()
    await page.screenshot({ path: `${shots}/tomorrow-${width}.png` })
    await page.keyboard.press('k')
    await expect(halted).toHaveCount(0)
    await page.keyboard.press(' ') // off again: nothing unsaved, so the next load does not ask
  }
})

test('Now: a lane on a blocked step says it waits, a blocked next step says what it needs', async ({ page }) => {
  const today = await page.evaluate(() => new Date().toLocaleDateString('sv'))
  const before = await (await page.request.get(`/days/${today}`)).json()
  const put = (data: object) => page.request.put(`/days/${today}`, { data })
  const lanes = [{ project: NAME, mode: 'with-me', goal: '9852' }]
  expect((await put({ shifts: { day: '10-19' }, projects: lanes })).status()).toBe(200)
  const start = page.getByRole('region', { name: 'Start the day' })
  const lane = page.getByRole('article', { name: `Lane A: ${NAME}` })
  // 9851 is free: nothing to say.
  await page.goto('/#/now')
  await expect(start.getByRole('listitem')).toContainText(NAME)
  await expect(start.locator('.wait')).toHaveCount(0)
  await needs(page.request, '9851', '9861')
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await page.goto('/#/now')
    await expect(start.locator('.wait')).toHaveText('9851 needs 9861 (todo)')
    await page.screenshot({ path: `${shots}/now-start-${width}.png` })
  }
  // Started: the lane takes no step while its need is open.
  await page.keyboard.press('Enter')
  await expect(lane.locator('.state')).toHaveText('Waits for a step')
  await expect(lane.locator('.sub.wait')).toHaveText('needs 9861 (todo)')
  await expect(lane.locator('.q .chip')).toHaveText('needs 9861')
  await expect(start).toHaveCount(0)
  await page.keyboard.press('\\') // the panel lies over the lanes at half screen
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await lane.scrollIntoViewIfNeeded()
    await page.screenshot({ path: `${shots}/now-${width}.png` })
  }
  expect((await p.step(page.request, '9851')).state).toBe('todo')
  await put({ shifts: before.shifts, own_time: before.own_time, projects: before.projects })
})
