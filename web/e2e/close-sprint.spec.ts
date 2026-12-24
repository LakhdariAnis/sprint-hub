import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Step 702. Two projects of their own in the demo's throwaway vault: `closer` has a next sprint row, `lone` has none.
test.describe.configure({ mode: 'serial' })
let vault = ''
const HEAD = '# P\n\n## Sprints\n\n| Sprint | Track | Week | Version | Goal | Planned | Actual | Status |\n|---|---|---|---|---|---|---|---|\n'
const readme = (name: string) => join(vault, `${name}-repo`, 'sprint', 'README.md')

async function project(request: APIRequestContext, name: string, rows: string, steps: [string, string, number][]) {
  await mkdir(join(vault, `${name}-repo`, 'sprint'), { recursive: true })
  await mkdir(join(vault, 'projects', name, 'steps'), { recursive: true })
  await writeFile(readme(name), HEAD + rows)
  await writeFile(join(vault, 'projects', name, 'project.md'), `---\nname: ${name}\nrepo: ${name}-repo\nmodel: haiku\nmerge: manual\n---\n`)
  for (const [id, state, sprint] of steps)
    await writeFile(join(vault, 'projects', name, 'steps', `${id}.md`), `---\nstep: ${id}\ntitle: Step ${id}\nstate: ${state}\nby: me\nsprint: ${sprint}\n---\n\n## Tasks\n- [ ] Do it\n`)
  await expect.poll(async () => (await (await request.get(`/projects/${name}/steps`)).json()).length).toBe(steps.length)
}

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  await project(request, 'closer', '| 1 | personal | 2026-W47 | 0.2.0 | Core | 10 h | | current |\n| 2 | personal | 2026-W48 | 0.2.0 | Next | 8 h | | planned |\n', [['901', 'approved', 1], ['902', 'todo', 1]])
  await project(request, 'lone', '| 1 | personal | 2026-W47 | 0.2.0 | Core | 10 h | | current |\n', [['911', 'todo', 1]])
})

test.afterAll(async () => {
  for (const n of ['closer', 'lone']) {
    await rm(join(vault, 'projects', n), { recursive: true })
    await rm(join(vault, `${n}-repo`), { recursive: true })
  }
})

// Keyboard only: Ctrl+K, the entry, Enter.
async function open(page: Page, name: string) {
  await page.goto(`/#/projects/${name}`)
  await expect(page.getByRole('button', { name: 'Sprint 1' })).toBeVisible()
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill('close sprint')
  await page.keyboard.press('Enter')
}
const panel = (page: Page) => page.getByRole('dialog', { name: /Close sprint/ })

test('the panel shows the moved step; Esc cancels and writes nothing', async ({ page }) => {
  const before = await readFile(readme('closer'), 'utf8')
  await open(page, 'closer')
  await expect(panel(page)).toContainText('moves to 2')
  await expect(panel(page)).toContainText('902')
  await expect(panel(page).getByLabel('Your hours not in a run')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(panel(page)).toBeHidden()
  await expect(page).toHaveURL(/#\/projects\/closer$/) // Esc did not leave the screen
  await expect(page.getByRole('button', { name: 'Sprint 1' })).toContainText('current')
  expect(await readFile(readme('closer'), 'utf8')).toBe(before)
})

test('a sprint table that loads after the panel opened still gives its numbers (1118)', async ({ page }) => {
  await page.route('**/projects/closer/eta', async (r) => {
    await new Promise((ok) => setTimeout(ok, 1500))
    await r.continue()
  })
  await open(page, 'closer')
  await expect(panel(page)).toContainText('not in the sprint table')
  await expect(panel(page)).toContainText('moves to 2')
})

test('your hours close it: the row says closed, the step moved, a second try says already closed', async ({ page }) => {
  await open(page, 'closer')
  await expect(panel(page).getByLabel('Your hours not in a run')).toBeFocused() // shows once the sprint table is read
  await page.keyboard.type('1,5')
  await expect(panel(page)).toContainText('1.5 h') // the numbers follow the field
  await page.keyboard.press('Enter')
  await expect(panel(page)).toBeHidden()
  await expect(page.getByText(/Sprint 1 closed: 1.5 h/)).toBeVisible()
  const row = page.getByRole('button', { name: 'Sprint 1' })
  await expect(row).toContainText('closed')
  await expect(row).toHaveAttribute('aria-pressed', 'true') // the cursor stayed on it
  await expect(page.getByRole('button', { name: 'Sprint 2' })).toContainText('0/1 steps')
  expect(await readFile(readme('closer'), 'utf8')).toMatch(/\| 1 \|.*\| 1\.5 h \| closed \|/)
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill('close sprint')
  await page.keyboard.press('Enter')
  await expect(panel(page)).toContainText('already closed')
  await page.keyboard.press('Escape')
  await expect(panel(page)).toBeHidden()
})

test('a refusal shows as the error line and the panel stays', async ({ page }) => {
  await open(page, 'lone')
  await expect(panel(page).getByRole('alert')).toContainText('Sprint 2 has no row')
  await page.keyboard.press('Enter')
  await expect(panel(page).getByRole('alert')).toContainText('Sprint 2 has no row')
  await expect(panel(page)).toBeVisible()
})

test('half screen: the panel fits and the field is reachable', async ({ page }) => {
  await page.setViewportSize({ width: 743, height: 500 })
  await open(page, 'lone')
  const box = (await panel(page).boundingBox())!
  expect(box.y).toBeGreaterThanOrEqual(0)
  expect(box.y + box.height).toBeLessThanOrEqual(500)
  await expect(panel(page).getByLabel('Your hours not in a run')).toBeInViewport()
})
