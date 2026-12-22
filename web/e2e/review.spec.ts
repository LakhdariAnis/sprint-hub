import { copyFile, mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1107: the Review page. Its projects sort first, other specs' finished steps come after them.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/1107'
let a: Awaited<ReturnType<typeof sprintProject>>
let b: Awaited<ReturnType<typeof sprintProject>>

const report = (id: string, title: string, needs: string) => `# ${id} — ${title}

You can do the thing of step ${id} now.

## What changed
- One thing changed in step ${id}.
- And a second one.

## See it
![The page of ${id}](1.png)
![It moves](demo.webm)

## Not checked
Nothing left out.

## Needs from you
${needs}

## Details
${Array.from({ length: 30 }, (_, i) => `- check ${i + 1} passed`).join('\n')}
`
async function write(vault: string, project: string, id: string, title: string, needs = 'Nothing.') {
  const dir = join(vault, 'projects', project, 'reports', id)
  await mkdir(dir, { recursive: true })
  for (const name of ['1.png', 'demo.webm']) await copyFile(join('..', 'src', 'hubd', 'runners', 'fake_report', name), join(dir, name))
  await writeFile(join(dir, 'report.md'), report(id, title, needs))
}

test.beforeAll(async ({ request }) => {
  a = await sprintProject(request, 'aa-rv-a', [{ id: '9700', title: 'Joins later' }, { id: '9701', title: 'Sidebar, readable steps' }, { id: '9702', title: 'Chat keyboard' }])
  b = await sprintProject(request, 'aa-rv-b', [{ id: '9711', title: 'Car in the map' }])
  const vault: string = (await (await request.get('/health')).json()).vault
  await a.run(request, '9701')
  await a.run(request, '9702')
  await b.run(request, '9711')
  // After the runs: a fake run leaves a report of its own.
  await write(vault, 'aa-rv-a', '9701', 'Sidebar, readable steps')
  await write(vault, 'aa-rv-a', '9702', 'Chat keyboard', '- Keep `i` to type? Recommended: yes.')
  await write(vault, 'aa-rv-b', '9711', 'Car in the map')
})
test.afterAll(async () => {
  await a.cleanup()
  await b.cleanup()
})

const selected = (page: Page) => page.locator('.list .row.f .id')
const head = (page: Page) => page.locator('.pn h2 .id')

test('key 0, the count, j / k / Space / Enter; a step that finishes joins without moving the selection', async ({ page, request }) => {
  await page.goto('/#/projects')
  await page.keyboard.press('0')
  await expect(page).toHaveURL(/#\/review$/)
  await expect(selected(page)).toHaveText('9701')
  const count = await page.locator('.list .row').count()
  await expect(page.getByRole('link', { name: 'Review' }).locator('.bd')).toHaveText(String(count))
  await expect(page.locator('h1')).toHaveText(`Review · ${count} to check`)
  await expect(page.locator('.list h2').nth(0)).toContainText('aa-rv-a · Sprint 1')
  await expect(page.locator('.list h2').nth(1)).toContainText('aa-rv-b · Sprint 1')

  // Space and Shift+Space scroll the report; the next step starts at its top.
  const rep = page.locator('.rep')
  await expect(page.getByText('You can do the thing of step 9701 now.')).toBeVisible()
  await expect(page.locator('.asks')).toHaveCount(0)
  await page.keyboard.press('Space')
  await expect.poll(() => rep.evaluate((e) => e.scrollTop)).toBeGreaterThan(100)
  await page.keyboard.press('Shift+Space')
  await expect.poll(() => rep.evaluate((e) => e.scrollTop)).toBe(0)
  await page.keyboard.press('Space')
  await expect.poll(() => rep.evaluate((e) => e.scrollTop)).toBeGreaterThan(100)

  await page.keyboard.press('j')
  await expect(head(page)).toHaveText('9702')
  await expect.poll(() => rep.evaluate((e) => e.scrollTop)).toBe(0)
  await expect(page.locator('.asks')).toContainText('Keep i to type?')
  await expect(page.locator('.list .row.f .mark')).toBeVisible()
  await expect(page.locator('.list .row', { hasText: '9701' }).locator('.mark')).toHaveCount(0)
  await page.locator('.asks').scrollIntoViewIfNeeded()
  await page.screenshot({ path: `${shots}/review-needs-1440.png` })
  await rep.evaluate((e) => (e.scrollTop = 0))
  await page.screenshot({ path: `${shots}/review-1440.png` })
  await page.keyboard.press('ArrowDown')
  await expect(head(page)).toHaveText('9711')
  await page.keyboard.press('k')
  await expect(head(page)).toHaveText('9702')

  // 9700 finishes and sorts above: it joins, 9702 stays.
  await a.run(request, '9700')
  await expect(page.locator('.list .row')).toHaveCount(count + 1)
  await expect(selected(page)).toHaveText('9702')

  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/steps\/aa-rv-a\/9702$/)
  await expect(page.locator('main')).toHaveAttribute('data-shown', '#/steps/aa-rv-a/9702')
  await page.keyboard.press('0')
  await expect(selected(page)).toHaveText('9702') // still the same after coming back

  // A click selects too, and ↵ then opens the step.
  await page.locator('.list .row', { hasText: '9711' }).click()
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/steps\/aa-rv-b\/9711$/)
})

test('a step checked elsewhere leaves the list; the next one takes its place', async ({ page, request }) => {
  await page.goto('/#/review')
  await page.locator('.list .row', { hasText: '9702' }).click()
  expect((await request.post('/steps/aa-rv-a/9702/checked')).status()).toBe(200)
  await expect(selected(page)).toHaveText('9711')
  await expect(page.locator('.list .row', { hasText: '9702' })).toHaveCount(0)
})

test('half screen: one line above the report, j / k still work', async ({ page }) => {
  await page.setViewportSize({ width: 743, height: 730 })
  await page.goto('/#/review')
  await expect(head(page)).toHaveText('9700')
  await expect(page.locator('.list')).toBeHidden()
  await expect(page.locator('.one')).toContainText(/1 of \d+/)
  await page.keyboard.press('j')
  await expect(head(page)).toHaveText('9701')
  await expect(page.locator('.one')).toContainText(/2 of \d+/)
  await expect(page.getByText('You can do the thing of step 9701 now.')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(743)
  await page.screenshot({ path: `${shots}/review-half.png` })
  await page.keyboard.press('k')
  await expect(head(page)).toHaveText('9700')
})

test('nothing to check: one line and a link to Now', async ({ page }) => {
  await page.route(/\/projects\/[^/]+\/steps$/, (r) => r.fulfill({ json: [] }))
  await page.route('**/today', (r) => r.fulfill({ json: { running: [], review: [], next: [] } }))
  await page.goto('/#/review')
  await expect(page.getByText('Nothing to check.')).toBeVisible()
  await page.screenshot({ path: `${shots}/review-empty.png` })
  await page.getByRole('link', { name: 'Go to Now' }).click()
  await expect(page).toHaveURL(/#\/now$/)
})
