import { readdir, readFile, stat } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1117: the way of working of 0.7.0 in one go, by keyboard: plan today, start, an alone lane runs three steps
// (the third needs the first), each leaves its report; Review checks them, one runs again, the sprint is approved,
// and its videos leave the vault. Its project has a new name each run: hubd remembers the lanes of a started day.
const shots = '../sprint/shots/1117'
const IDS = ['9951', '9952', '9953']
const today = () => new Date().toLocaleDateString('sv')
let name = ''
let vault = ''
let before: Record<string, unknown> = {}
let p: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  name = `aa-flow-${Date.now().toString(36).slice(-5)}` // sorts first on Review
  vault = (await (await request.get('/health')).json()).vault
  before = await (await request.get(`/days/${today()}`)).json()
  const work = (id: string) => ({ file: `${id}.txt`, text: `from ${id}\n` })
  p = await sprintProject(request, name, [
    { id: '9951', title: 'Read the sensor', work: work('9951') },
    { id: '9952', title: 'Show the distance', work: work('9952') },
    { id: '9953', title: 'Stop at the wall', needs: ['9951'] }, // no work: its branch is made when its run starts
  ])
  // Nothing planned, and a shift that is open whatever the time of this run.
  expect((await request.put(`/days/${today()}`, { data: { shifts: { day: '0-24' }, projects: [] } })).status()).toBe(200)
})
test.afterAll(async ({ request }) => {
  await request.post(`/days/${today()}/stop`)
  const projects = (before.projects as { project: string; mode: string; goal: string }[]).map(({ project, mode, goal }) => ({ project, mode, goal }))
  expect((await request.put(`/days/${today()}`, { data: { shifts: before.shifts, own_time: before.own_time, projects } })).status()).toBe(200)
  await p.cleanup()
})

const folder = (id: string) => join(vault, 'projects', name, 'reports', id)
const states = (page: Page) => async () => Promise.all(IDS.map(async (id) => {
  const s = await p.step(page.request, id)
  return `${s.state}${s.checked ? ' checked' : ''}`
}))
const head = (page: Page) => page.locator('.pn h2 .id')
async function shoot(page: Page, shot: string) {
  await page.screenshot({ path: `${shots}/${shot}-1440.png` })
  await page.setViewportSize({ width: 743, height: 730 })
  await page.screenshot({ path: `${shots}/${shot}-743.png` })
  await page.setViewportSize({ width: 1440, height: 900 })
}
// Ctrl+K, the step's id, Enter.
async function openStep(page: Page, id: string) {
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill(`${name} ${id}`)
  await expect(page.getByRole('option').first()).toContainText(id)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`#/steps/${name}/${id}$`))
}
// The report on show: its text and its picture, loaded.
async function reads(page: Page) {
  await expect(page.getByText('You can walk the demo list row by row.')).toBeVisible()
  await expect.poll(() => page.getByRole('img', { name: 'The list, first row selected' }).evaluate((e: HTMLImageElement) => e.naturalWidth)).toBeGreaterThan(0)
}

test('plan today, run three in bulk, review, rerun one, approve the sprint', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto('/#/now')
  await expect(page.locator('h1')).toContainText('Now')

  // The third step waits for the first, on the screen and in hubd.
  await openStep(page, '9953')
  await expect(page.getByRole('note')).toHaveText('9953 cannot start: needs 9951 (todo)')
  await page.keyboard.press('s')
  await expect(page.getByText('9953 cannot start: needs 9951 (todo)')).toHaveCount(2)
  expect((await page.request.post(`/steps/${name}/9953/start`)).status()).toBe(409)
  expect(await states(page)()).toEqual(['todo', 'todo', 'todo'])

  // Plan today: the project alone, to its last step.
  await page.keyboard.press('3')
  await expect(page).toHaveURL(/#\/tomorrow$/)
  const day = page.getByRole('group', { name: 'Which day' }).locator('[aria-pressed="true"]')
  const card = page.getByRole('article', { name, exact: true })
  for (let i = 0; i < 3 && !(await day.textContent())?.includes('Today'); i++) {
    const was = await day.textContent()
    await page.keyboard.press('t')
    await expect(day).not.toHaveText(was!)
  }
  await expect(day).toContainText('Today')
  await expect(card).toBeVisible()
  const focused = page.locator('.card.focus')
  for (let i = 0; i < 40 && (await focused.getAttribute('aria-label')) !== name; i++) await page.keyboard.press('ArrowRight')
  await expect(focused).toHaveAttribute('aria-label', name)
  for (const k of [' ', 'e', 'm']) await page.keyboard.press(k)
  await expect(card.locator('.st.goal')).toContainText('9953')
  await expect(card.getByRole('button', { name: 'alone' })).toHaveAttribute('aria-pressed', 'true')
  await expect(card.locator('.halted')).toHaveCount(0) // the need runs before it
  await page.keyboard.press('Enter')
  await expect(page.locator('.keys .msg')).toContainText(`saved ~/Hub/days/${today()}.md`)
  await shoot(page, '1-plan')

  // Start: the three run one after the other.
  await page.keyboard.press('2')
  await expect(page.getByRole('button', { name: /Start the day/ })).toBeVisible()
  await page.keyboard.press('Enter')
  const lane = page.getByRole('article', { name: `Lane A: ${name}` })
  await expect(lane).toContainText('At its goal', { timeout: 30_000 })
  await shoot(page, '2-now')
  expect(await states(page)()).toEqual(['done', 'done', 'done'])
  expect(p.git('show', 'step/9953-s:9951.txt')).toBe('from 9951') // started after its need was merged
  for (const id of IDS) expect((await readdir(folder(id))).sort()).toEqual(['1.png', 'demo.webm', 'report.md'])

  // Review: j and k walk the reports, y and c act on them.
  await page.keyboard.press('0')
  await expect(page).toHaveURL(/#\/review$/)
  await expect(head(page)).toHaveText('9951')
  for (const [key, id] of [['j', '9952'], ['j', '9953'], ['k', '9952'], ['k', '9951']]) {
    await page.keyboard.press(key)
    await expect(head(page)).toHaveText(id)
    await reads(page)
    await expect(page.locator('video')).toHaveAttribute('src', new RegExp(`/${id}/media/demo\\.webm`))
  }
  await shoot(page, '3-review')
  await page.keyboard.press('y')
  await expect(head(page)).toHaveText('9952')
  await page.keyboard.press('c')
  await expect(page.getByRole('textbox', { name: 'Review comment' })).toBeFocused()
  await page.keyboard.type('Show it in cm, not in mm.')
  await page.keyboard.press('Enter')
  await expect(head(page)).toHaveText('9953')
  await page.keyboard.press('y')
  await expect.poll(states(page)).toEqual(['done checked', 'changes', 'done checked'])
  await expect(page.locator('.list .row.go')).toHaveCount(0) // not to approve yet

  // The rerun writes the report again.
  const first = (await stat(join(folder('9952'), 'report.md'))).mtimeMs
  await openStep(page, '9952')
  await expect(page.getByText('Show it in cm, not in mm.').first()).toBeVisible()
  await page.keyboard.press('s')
  await expect.poll(states(page), { timeout: 20_000 }).toEqual(['done checked', 'done', 'done checked'])
  expect((await p.step(page.request, '9952')).runs).toHaveLength(2)
  expect((await stat(join(folder('9952'), 'report.md'))).mtimeMs).toBeGreaterThan(first)

  // The list went on to the next project meanwhile: k walks back to it.
  await page.keyboard.press('0')
  await expect(page.locator('.list .row', { hasText: '9952' })).toBeVisible()
  for (let i = 0; i < 20 && (await head(page).textContent()) !== '9952'; i++) await page.keyboard.press('k')
  await expect(head(page)).toHaveText('9952')
  await reads(page)
  await page.keyboard.press('y')
  await expect(page.locator('.list .row.go.f')).toHaveText(/Approve sprint/)
  expect(await states(page)()).toEqual(['done checked', 'done checked', 'done checked'])
  await shoot(page, '4-to-approve')

  // Approve the sprint: merged, and the videos are on the laptop only.
  await page.keyboard.press('Enter')
  await expect(page.getByText('3/3 steps merged')).toBeVisible()
  await page.keyboard.press('a')
  await expect(page.getByRole('dialog', { name: 'Approve sprint 1' })).toContainText('sprint/1 into main')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`#/projects/${name}$`))
  expect(await states(page)()).toEqual(['approved checked', 'approved checked', 'approved checked'])
  expect(p.git('show', 'main:9952.txt')).toBe('from 9952')
  for (const id of IDS) {
    expect((await readdir(folder(id))).sort()).toEqual(['1.png', 'report.md'])
    expect(await readdir(join(p.repo, 'sprint', 'archive', 'sprint-1', 'media', id))).toEqual(['demo.webm'])
  }
  expect(await readFile(join(folder('9952'), 'report.md'), 'utf8')).toContain('![The mark goes down the rows](demo.webm)')

  // The report still reads, and says where the video went.
  await openStep(page, '9952')
  await reads(page)
  await expect(page.getByText('demo.webm: on the laptop only.')).toBeVisible()
  await expect(page.locator('video')).toHaveCount(0)
  await shoot(page, '5-approved')
})
