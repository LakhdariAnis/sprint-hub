import { copyFile, mkdir, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

// Step 1106. Own project in the demo's throwaway vault, so other specs keep their steps.
const step = (id: string) => `---\nstep: ${id}\ntitle: Walk the list\nstate: done\nby: claude\nmodel: haiku\n---\n\n## Runs\n- 2026-11-02 09:00 · haiku · session s-${id} · task all\n\n## Review\nverdict:\ncomment:\n`
const REPORT = `# 1 — Walk the list

You can walk the demo list row by row.

## What changed
- The selected row has a blue mark.
- A second line, so there is something to scroll.

## See it
![The list, first row selected](1.png)
![The mark goes down the rows](demo.webm)
![outside](https://example.org/x.png)
![up](../../x.png)
![never made](2.png)

## Not checked
Nothing left out.

## Needs from you
Nothing.

## Details
${Array.from({ length: 30 }, (_, i) => `- check ${i + 1} passed`).join('\n')}
`
let vault = ''

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  const project = join(vault, 'projects', 'rep')
  await mkdir(join(vault, 'rep-repo', 'sprint'), { recursive: true })
  await mkdir(join(project, 'steps'), { recursive: true })
  await mkdir(join(project, 'reports', '1'), { recursive: true })
  for (const name of ['1.png', 'demo.webm']) await copyFile(join('..', 'src', 'hubd', 'runners', 'fake_report', name), join(project, 'reports', '1', name))
  await writeFile(join(project, 'reports', '1', 'report.md'), REPORT)
  await writeFile(join(vault, 'rep-repo', 'sprint', '1-walk.md'), '# Step 1\n\n## Goal\nThe spec of the step.\n\n![spec picture](1.png)\n')
  await writeFile(join(project, 'project.md'), '---\nname: rep\nrepo: rep-repo\nmodel: haiku\nmerge: manual\n---\n')
  for (const id of ['1', '2']) await writeFile(join(project, 'steps', `${id}.md`), step(id))
  await expect.poll(async () => (await request.get('/steps/rep/2')).status()).toBe(200)
})

test.afterAll(async () => {
  await rm(join(vault, 'projects', 'rep'), { recursive: true })
  await rm(join(vault, 'rep-repo'), { recursive: true })
})

test('a done step shows its report: picture, video that plays and seeks, nothing from outside', async ({ page }) => {
  const asked: string[] = []
  page.on('request', (r) => asked.push(r.url()))
  await page.goto('/#/steps/rep/1')
  const img = page.getByRole('img', { name: 'The list, first row selected' })
  await expect(img).toBeVisible()
  await expect.poll(() => img.evaluate((e: HTMLImageElement) => e.naturalWidth)).toBeGreaterThan(0)
  await expect(page.getByText('![outside](https://example.org/x.png)')).toBeVisible()
  await expect(page.getByText('![up](../../x.png)')).toBeVisible()
  await expect(page.getByText('2.png: missing from the report folder.')).toBeVisible()

  const video = page.locator('video')
  await expect(video).toHaveJSProperty('autoplay', false)
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThan(0)
  await video.evaluate((v: HTMLVideoElement) => v.play())
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(0)
  const at = await video.evaluate(async (v: HTMLVideoElement) => {
    v.pause()
    const to = v.duration / 2
    await new Promise((r) => ((v.onseeked = r), (v.currentTime = to)))
    return [v.currentTime, to]
  })
  expect(at[0]).toBeCloseTo(at[1], 1)
  // The video's arrows are its own: ← does not leave the page.
  await video.focus()
  await page.keyboard.press('ArrowLeft')
  await expect(page).toHaveURL(/#\/steps\/rep\/1$/)

  expect(asked.filter((u) => u.includes('x.png') || u.includes('2.png'))).toEqual([])
})

test('Enter or a click opens a picture large, Esc closes it and stays on the step', async ({ page }) => {
  await page.goto('/#/steps/rep/1')
  const thumb = page.getByRole('button', { name: 'The list, first row selected' })
  const large = page.getByRole('dialog', { name: 'The list, first row selected' })
  await thumb.focus()
  await page.keyboard.press('Enter')
  await expect(large).toBeVisible()
  await page.keyboard.press('r') // keys wait while it is open
  await page.keyboard.press('Escape')
  await expect(large).toHaveCount(0)
  await expect(page).toHaveURL(/#\/steps\/rep\/1$/)
  await expect(thumb).toBeVisible()
  await thumb.click()
  await expect(large).toBeVisible()
  await large.click()
  await expect(large).toHaveCount(0)
})

test('r switches to the spec and back, j scrolls the report; specs load no images', async ({ page }) => {
  await page.goto('/#/steps/rep/1')
  const title = page.getByText('You can walk the demo list row by row.')
  await expect(title).toBeVisible()
  const pane = page.locator('.right .spec')
  await page.keyboard.press('j')
  await expect.poll(() => pane.evaluate((e) => e.scrollTop)).toBeGreaterThan(0)
  await page.keyboard.press('k')
  await expect.poll(() => pane.evaluate((e) => e.scrollTop)).toBe(0)
  await page.keyboard.press('r')
  await expect(pane.getByText('The spec of the step.')).toBeVisible()
  await expect(pane.locator('img')).toHaveCount(0)
  await expect(title).toHaveCount(0)
  await page.keyboard.press('r')
  await expect(title).toBeVisible()
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' })).toContainText('switch between its report and its spec')
})

test('no report, or a hubd without the route: one plain line', async ({ page }) => {
  await page.goto('/#/steps/rep/2')
  await expect(page.getByText('No report for this step.')).toBeVisible()
  await page.route('**/steps/rep/1/report', (r) => r.fulfill({ status: 404, json: { detail: 'Not Found' } }))
  await page.goto('/#/steps/rep/1')
  await expect(page.getByText('This hubd does not serve reports yet: restart it.')).toBeVisible()
})

test('half screen: the report takes the width, p shows the checklist, t the report', async ({ page }) => {
  await page.setViewportSize({ width: 743, height: 730 })
  await page.goto('/#/steps/rep/1')
  const title = page.getByText('You can walk the demo list row by row.')
  await expect(title).toBeVisible()
  await expect(page.locator('.pn.ck')).toBeHidden()
  await page.keyboard.press('p')
  await expect(page.locator('.pn.ck')).toBeVisible()
  await expect(title).toBeHidden()
  await page.keyboard.press('t')
  await expect(title).toBeVisible()
})

// 1704: the demo's hubd opens nothing, it keeps what it was asked.
test('V and the button open the report in the browser, from the Step page and from Review', async ({ page, request }) => {
  const opened = async () => ((await (await request.get('/demo/opened')).json()) as string[]).filter((t) => t === 'rep 1 · report').length
  const before = await opened()
  await page.goto('/#/steps/rep/1')
  await expect(page.getByText('You can walk the demo list row by row.')).toBeVisible()
  await page.keyboard.press('V')
  await expect(page.getByText('1: report opened in the browser')).toBeVisible()
  await expect.poll(opened).toBe(before + 1)
  await page.getByRole('button', { name: 'open in browser' }).click()
  await expect.poll(opened).toBe(before + 2)
  await expect(page).toHaveURL(/#\/steps\/rep\/1$/)

  await page.goto('/#/review')
  await page.getByRole('navigation', { name: 'Steps to check' }).getByTitle('Walk the list').first().click()
  await page.keyboard.press('V')
  await expect.poll(opened).toBe(before + 3)
  await page.getByRole('button', { name: 'Open in browser' }).click()
  await expect.poll(opened).toBe(before + 4)
  await expect(page.locator('.row.f')).toContainText('Walk the list') // the same step stays selected

  await page.route('**/report/open', (r) => r.fulfill({ status: 503, json: { detail: 'no default browser found' } }))
  await page.keyboard.press('V')
  await expect(page.getByText('Cannot open the report: no default browser found')).toBeVisible()
})

test('a running step with a report shows it as not finished, and stays out of Review', async ({ page, request }) => {
  const project = join(vault, 'projects', 'rep')
  await writeFile(join(project, 'steps', '3.md'), step('3').replace('state: done', 'state: doing'))
  await expect.poll(async () => (await request.get('/steps/rep/3')).status()).toBe(200)
  await page.goto('/#/steps/rep/3')
  await expect(page.getByText('Spec missing')).toBeVisible()
  await expect(page.getByRole('button', { name: 'r report' })).toHaveCount(0)
  await mkdir(join(project, 'reports', '3'), { recursive: true })
  await writeFile(join(project, 'reports', '3', 'report.md'), '# 3 — Walk the list\n\nHalf of it works.\n')
  await expect(page.getByRole('button', { name: 'r report' })).toBeVisible() // the spec stays until he asks
  await page.keyboard.press('r')
  await expect(page.getByText('not finished', { exact: true })).toBeVisible()
  await expect(page.getByText('Half of it works.')).toBeVisible()
  expect((await (await request.get('/steps/rep/3')).json()).state).toBe('doing')
  await page.keyboard.press('r')
  await expect(page.getByText('Spec missing')).toBeVisible()
  await page.keyboard.press('r')
  await writeFile(join(project, 'steps', '3.md'), step('3'))
  await expect(page.getByText('not finished', { exact: true })).toHaveCount(0)
  await expect(page.getByText('Half of it works.')).toBeVisible()
})
