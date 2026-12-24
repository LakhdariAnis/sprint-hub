import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1406: what waits and why on Now and on the project, the profile, and the sizes before a bulk run.
// The demo's `POST /demo/room` says how much RAM the made-up PC has free.
test.describe.configure({ mode: 'serial' })
let project: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  project = await sprintProject(request, 'roomy', [{ id: '9801', tasks: 4 }, { id: '9802', spec: 'Size: big\n\n' }])
  await request.put('/settings', { data: { runs_ram_gb: 999 } }) // other specs' runs count too; 1000 is no limit
  await request.put('/profile', { data: { choice: 'away' } })
  await request.post('/demo/room', { data: { free: 0.5 } })
})
test.afterAll(async ({ request }) => {
  await request.delete('/projects/roomy/bulk') // first: with room given back, what waits starts at once
  await request.post('/demo/room', { data: { free: null } })
  await request.put('/settings', { data: { runs_ram_gb: 9, laptop_ram_gb: 4.5 } })
  await request.put('/profile', { data: { choice: 'auto' } })
  await project.cleanup()
})

test('a step waits, room comes free, it runs, and the line is gone without a reload', async ({ page, request }) => {
  expect((await request.post('/projects/roomy/bulk', { data: { count: 1 } })).status()).toBe(200)
  await page.goto('/#/projects/roomy')
  const bulk = page.getByRole('status').filter({ hasText: 'Bulk:' })
  await expect(bulk).toContainText('Bulk: 9801 waiting for RAM: needs 3 GB')

  await page.keyboard.press('2') // the Now tab
  const pc = page.getByRole('region', { name: 'This PC' })
  await expect(pc).toContainText(/Away · runs [\d.]+ of 999 GB · 0\.5 GB free/)
  const waits = pc.getByRole('listitem').filter({ hasText: 'roomy 9801' })
  await expect(waits).toContainText('waiting for RAM: needs 3 GB')

  await request.post('/demo/room', { data: { free: 900 } })
  await expect(pc.getByRole('listitem').filter({ hasText: 'waiting for RAM' })).toHaveCount(0)
  await expect.poll(async () => (await project.step(request, '9801')).state, { timeout: 20_000 }).toBe('done')
})

test('v, a click and the palette change the profile, and a reload keeps it', async ({ page, request }) => {
  await page.goto('/#/now')
  const pc = page.getByRole('region', { name: 'This PC' })
  const on = (name: string) => expect(pc.getByRole('button', { name, exact: true })).toHaveAttribute('aria-pressed', 'true')
  await on('Away')
  await page.keyboard.press('v')
  await on('Laptop')
  await expect(pc).toContainText('Laptop · runs')
  await page.reload()
  await on('Laptop')
  await pc.getByRole('button', { name: 'Away', exact: true }).click()
  await on('Away')
  await page.reload()
  await on('Away')
  await page.keyboard.press('Control+k')
  await page.keyboard.type('runs laptop')
  await page.keyboard.press('Enter')
  await on('Laptop')
  expect((await (await request.get('/profile')).json()).choice).toBe('laptop')
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' })).toContainText('how much the runs may take')
})

test('the bulk window says the size and what waits for Away; Settings has the Laptop number', async ({ page }) => {
  await page.goto('/#/projects/roomy')
  await expect(page.getByRole('heading', { name: /roomy/ })).toBeVisible()
  await page.keyboard.press('B')
  const step = page.getByRole('dialog', { name: 'Bulk run' }).getByRole('listitem').filter({ hasText: '9802' })
  await expect(step).toContainText('big · 6 GB')
  await expect(step).toContainText('waits for Away')
  await page.keyboard.press('Escape')

  await page.goto('/#/settings')
  await expect(page.getByText('Laptop: the same while you are at the PC')).toBeVisible()
})

test('half screen: the line and what waits stay inside the window', async ({ page, request }) => {
  await request.post('/demo/room', { data: { free: 0.5 } })
  expect((await request.post('/projects/roomy/bulk', { data: { count: 1 } })).status()).toBe(200)
  for (const width of [960, 640]) {
    await page.setViewportSize({ width, height: 900 })
    await page.goto('/#/now')
    await expect(page.getByRole('region', { name: 'This PC' })).toContainText('waiting for')
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width)
  }
})
