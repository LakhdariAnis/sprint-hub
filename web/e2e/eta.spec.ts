import { mkdir, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'

// Steps 514d, 1110. Its own project in the demo's throwaway vault, with a sprint table whose weeks are long past: none may show.
test.describe.configure({ mode: 'serial' })
let vault = ''
const readme = () => join(vault, 'weekly-repo', 'sprint', 'README.md')

const HEAD = '## Sprints\n\n| Sprint | Track | Week | Version | Goal | Planned | Actual | Status |\n|---|---|---|---|---|---|---|---|\n'
const table = (...rows: string[]) => HEAD + rows.join('\n') + '\n'
const row = (n: number, track: string, week: string, planned: string, status: string, actual = '') => `| ${n} | ${track} | ${week} | 0.1.0 | Goal of weekly ${n} | ${planned} | ${actual} | ${status} |`

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  await mkdir(join(vault, 'weekly-repo', 'sprint'), { recursive: true })
  await mkdir(join(vault, 'projects', 'weekly', 'steps'), { recursive: true })
  await writeFile(join(vault, 'projects', 'weekly', 'project.md'), '---\nname: weekly\nrepo: weekly-repo\nmodel: haiku\nmerge: manual\n---\n')
  await expect.poll(async () => (await request.get('/projects/weekly/steps')).status()).toBe(200)
})

test.afterAll(async () => {
  await rm(join(vault, 'projects', 'weekly'), { recursive: true })
  await rm(join(vault, 'weekly-repo'), { recursive: true })
})

test('the hours left, their factor and a live edit; no week, date or flag', async ({ page }) => {
  const rows = (planned: string) => [
    row(1, 'personal', '2026-W01', '10 h', 'closed', '5 h'),
    row(2, 'personal', '2026-W01', '8 h', 'current'), // late
    row(3, 'personal', '2026-W01', planned, 'planned'),
    row(4, 'personal', '2026-W01', '~6 h', 'planned'),
  ]
  await writeFile(readme(), table(...rows('~14 h')))
  const asked: string[] = []
  page.on('request', (r) => asked.push(new URL(r.url()).pathname))
  await page.goto('/#/projects/weekly')
  const eta = page.locator('.eta')
  // 28 h open × 0.5 (5 h of 10 h) = 14 h.
  await expect(eta.locator('.line')).toHaveText('3 sprints, ~14 h left')
  await expect(eta.locator('.note')).toHaveText('28 h planned × 0.5 (1 closed sprint)')
  await expect(eta).not.toContainText(/W\d\d|\d{4}-\d\d|overdue|⚠/)

  await writeFile(readme(), table(...rows('~24 h'))) // +10 h planned, no reload
  await expect(eta.locator('.line')).toContainText('~19 h left', { timeout: 5000 })
  await expect(eta.locator('.note')).toContainText('38 h planned')
  expect(asked).toContain('/projects/weekly/eta')
  expect(asked).not.toContain('/week')
})

test('a broken row is a warning in the status line, the app keeps working', async ({ page }) => {
  await writeFile(readme(), table(row(1, 'personal', '2026-W01', '4 h', 'planned'), '| x |'))
  await page.goto('/#/projects/weekly')
  await expect(page.getByRole('button', { name: /1 warning/ })).toBeVisible({ timeout: 5000 })
  await expect(page.locator('.eta .line')).toHaveText(/^1 sprint, ~[\d.]+ h left$/)
  await page.getByRole('button', { name: /1 warning/ }).click()
  await expect(page.getByRole('dialog')).toContainText('sprint row skipped')
  await page.keyboard.press('Escape')
  await writeFile(readme(), table(row(1, 'personal', '2026-W01', '4 h', 'planned')))
  await expect(page.getByRole('button', { name: /warning/ })).toHaveCount(0, { timeout: 5000 })
})

test('no sprint table, no data, and no factor either', async ({ page }) => {
  await writeFile(readme(), '# weekly\n\nNo table here.\n')
  await page.goto('/#/projects/weekly')
  await expect(page.locator('.eta .line')).toHaveText('No sprint table, no estimate.')
  await writeFile(readme(), table(row(1, 'work', '2026-W01', '4 h', 'planned', 'not recorded'))) // work: no closed sprint anywhere in the demo
  await expect(page.locator('.eta .note')).toHaveText('no closed sprint with recorded hours: factor 1.0')
})

async function fits(page: Page, selector: string, label: string) {
  const bad = await page.locator(selector).evaluateAll((els) =>
    els.flatMap((el) => {
      const r = el.getBoundingClientRect()
      const box = (el.closest('.pn') ?? document.body).getBoundingClientRect()
      return el.scrollWidth > el.clientWidth + 1 || r.right > box.right + 1 ? [el.textContent?.slice(0, 40)] : []
    }),
  )
  expect(bad, label).toEqual([])
}

test('Project reads in full at 743 px, 960 px and 1920 px', async ({ page }) => {
  await writeFile(readme(), table(row(1, 'work', '2026-W01', '4 h', 'current'), row(2, 'personal', '2026-W01', '8 h', 'planned'), row(3, 'personal', '2026-W01', '~14 h', 'planned')))
  for (const [width, height] of [[743, 730], [743, 540], [960, 540], [1920, 1080]]) {
    const label = `${width}x${height}`
    await page.setViewportSize({ width, height })
    await page.goto('/#/projects/weekly')
    await expect(page.locator('.eta .line')).toBeVisible()
    await fits(page, '.eta .line, .eta .note', label)
    const eta = await page.locator('.eta').boundingBox()
    const body = await page.locator('.body').boundingBox()
    expect(eta!.y + eta!.height, label).toBeLessThanOrEqual(body!.y + 1)
    expect(body!.height, label).toBeGreaterThan(200) // the columns keep room
  }
})

test('half screen: under a wrapped hours line the Open button of Step info is whole (1118)', async ({ page }) => {
  await page.setViewportSize({ width: 743, height: 730 })
  await page.goto('/#/projects/demo')
  await expect(page.locator('.eta .line')).toContainText('h left')
  const pane = page.locator('.body > .pn').last()
  const open = (await pane.getByRole('link', { name: /Open/ }).boundingBox())!
  const box = (await pane.boundingBox())!
  expect(open.y + open.height).toBeLessThanOrEqual(box.y + box.height)
})
