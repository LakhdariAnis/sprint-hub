import { existsSync } from 'node:fs'
import { readFile, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject, type StepDef } from './sprint-project'

// Step 1208, by keyboard: two sprints of one project run in bulk together, each in its own folder, then both are
// approved. In the second case both changed the same line: the second approve names the file and loses nothing.
// A new name each run: hubd keeps a parallel sprint's folder and queue by name.
const shots = '../sprint/shots/1208'
let p: Awaited<ReturnType<typeof sprintProject>> | undefined
let name = ''
let folder = ''

async function project(page: Page, steps: StepDef[]) {
  name = `aa-two-${Date.now().toString(36).slice(-6)}`
  folder = join((await (await page.request.get('/health')).json()).vault, 'worktrees', name, 'sprint-2')
  return (p = await sprintProject(page.request, name, steps))
}
test.afterEach(async () => {
  await p?.cleanup()
  p = undefined
})

async function shoot(page: Page, shot: string) {
  await page.screenshot({ path: `${shots}/${shot}-1440.png` })
  await page.setViewportSize({ width: 743, height: 730 })
  await page.screenshot({ path: `${shots}/${shot}-743.png` })
  await page.setViewportSize({ width: 1440, height: 900 })
}

// h j m marks sprint 2 parallel; B Enter starts sprint 1, B Enter again sprint 2 beside it.
async function startBoth(page: Page, first: RegExp, second: RegExp, shot = false) {
  await page.setViewportSize({ width: 1440, height: 900 })
  await page.goto(`/#/projects/${name}`)
  await expect(page.getByRole('button', { name: 'Sprint 2' })).toBeVisible()
  for (const k of ['h', 'j', 'm']) await page.keyboard.press(k)
  await expect(page.locator('.ph .par')).toHaveText('parallel')
  const panel = page.getByRole('dialog', { name: 'Bulk run' })
  for (const list of [first, second]) {
    await page.keyboard.press('B')
    await expect(panel.getByRole('list', { name: 'Steps it will run' })).toContainText(list)
    await page.keyboard.press('Enter')
    await expect(panel).toBeHidden()
  }
  const lines = page.getByRole('status').filter({ hasText: 'Bulk' })
  await expect(lines).toHaveText([/Bulk sprint 1: /, /Bulk sprint 2: /])
  expect(existsSync(join(folder, '.git'))).toBe(true)
  if (shot) await shoot(page, 'both-run')
  await expect(lines).toHaveCount(0, { timeout: 30_000 })
}

// Review: j to each step of the sprint, y; then Enter on its `Approve sprint` row, a, Enter.
async function approve(page: Page, sprint: number, ids: string[]) {
  await page.keyboard.press('0')
  await expect(page).toHaveURL(/#\/review$/)
  const row = page.locator('.list .row.f')
  const walkTo = async (text: string) => {
    for (let i = 0; i < 20; i++) await page.keyboard.press('k')
    for (let i = 0; i < 20 && !(await row.textContent())?.includes(text); i++) await page.keyboard.press('j')
    await expect(row).toContainText(text)
  }
  for (const id of ids) {
    await expect(page.locator('.list .row', { hasText: id })).toBeVisible()
    await walkTo(id)
    await page.keyboard.press('y')
    await expect(page.locator('.list .row', { hasText: id })).toHaveCount(0)
  }
  await walkTo('Approve sprint')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`${name}/sprints/${sprint}/review$`))
  await expect(page.getByText(`${ids.length}/${ids.length} steps merged`)).toBeVisible()
  await page.keyboard.press('a')
  const panel = page.getByRole('dialog', { name: `Approve sprint ${sprint}` })
  await expect(panel).toContainText(`sprint/${sprint} into main`)
  await page.keyboard.press('Enter')
  return panel
}
const states = (page: Page, ids: string[]) => Promise.all(ids.map(async (id) => (await p!.step(page.request, id)).state))
const work = (id: string) => ({ file: `${id}.txt`, text: `from ${id}\n` })

test('two sprints run together; the parallel one is approved first, then the other', async ({ page }) => {
  const one = ['9101', '9102']
  const two = ['9201', '9202']
  const { git, repo } = await project(page, [...one.map((id) => ({ id, work: work(id) })), ...two.map((id) => ({ id, sprint: 2, work: work(id) }))])
  await startBoth(page, /9101.*9102/s, /9201.*9202/s, true)
  expect(await states(page, [...one, ...two])).toEqual(Array(4).fill('done'))
  // Neither sprint holds the other's work, and the folder of Anis kept its branch.
  const files = (ref: string) => git('ls-tree', '--name-only', ref).split('\n').filter((f) => /^\d/.test(f))
  expect(files('sprint/1')).toEqual(['9101.txt', '9102.txt'])
  expect(files('sprint/2')).toEqual(['9201.txt', '9202.txt'])
  expect(git('branch', '--show-current')).toBe('main')

  await approve(page, 2, two)
  await expect(page).toHaveURL(new RegExp(`#/projects/${name}$`))
  expect(existsSync(folder)).toBe(false)
  expect(git('worktree', 'list').split('\n')).toHaveLength(1)
  expect(files('main')).toEqual(['9201.txt', '9202.txt'])
  expect(await states(page, [...one, ...two])).toEqual(['done', 'done', 'approved', 'approved'])

  await approve(page, 1, one)
  await expect(page).toHaveURL(new RegExp(`#/projects/${name}$`))
  expect(files('main')).toEqual(['9101.txt', '9102.txt', '9201.txt', '9202.txt'])
  for (const id of [...one, ...two]) expect(await readFile(join(repo, `${id}.txt`), 'utf8')).toBe(`from ${id}\n`)
  expect(await states(page, [...one, ...two])).toEqual(Array(4).fill('approved'))
  expect((await readFile(join(repo, 'sprint', 'README.md'), 'utf8')).match(/\| closed \|/g)).toHaveLength(2)
})

test('both change the same line: the second approve names the file, and nothing is lost', async ({ page }) => {
  const change = (text: string) => ({ file: 'base.txt', text })
  const { git } = await project(page, [{ id: '9301', work: change('from sprint 1\n') }, { id: '9401', sprint: 2, work: change('from sprint 2\n') }])
  await startBoth(page, /9301/, /9401/)
  await approve(page, 1, ['9301'])
  await expect(page).toHaveURL(new RegExp(`#/projects/${name}$`))
  const refs = () => ['main', 'sprint/1', 'sprint/2', 'step/9401-s'].map((b) => git('rev-parse', b))
  const before = refs()

  const panel = await approve(page, 2, ['9401'])
  const why = panel.getByRole('alert')
  await expect(why).toContainText('sprint/2 into main: conflict in base.txt; nothing merged.')
  await expect(why).toContainText(`cd ${folder} && git switch sprint/2 && git merge main`)
  await shoot(page, 'conflict')
  expect(await page.evaluate(() => [...document.querySelectorAll('.box, .box .err')].every((e) => e.scrollWidth <= e.clientWidth + 1))).toBe(true)
  expect(refs()).toEqual(before)
  expect(git('status', '--porcelain')).toBe('')
  expect(git('show', 'main:base.txt')).toBe('from sprint 1')
  expect(git('show', 'sprint/2:base.txt')).toBe('from sprint 2')
  expect(await states(page, ['9301', '9401'])).toEqual(['approved', 'done'])

  // What it says to do, then the same panel approves.
  git('-C', folder, 'switch', '-q', 'sprint/2')
  expect(() => git('-C', folder, 'merge', '-q', 'main')).toThrow()
  await writeFile(join(folder, 'base.txt'), 'from sprint 1\nfrom sprint 2\n')
  git('-C', folder, 'commit', '-q', '-a', '-m', 'both lines')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`#/projects/${name}$`))
  expect(git('show', 'main:base.txt')).toBe('from sprint 1\nfrom sprint 2')
  expect(await states(page, ['9301', '9401'])).toEqual(['approved', 'approved'])
  expect(existsSync(folder)).toBe(false)
})
