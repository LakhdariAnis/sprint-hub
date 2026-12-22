import { readFile, rm, writeFile } from 'node:fs/promises'
import { dirname, join } from 'node:path'
import { expect, test } from '@playwright/test'

// Step 503: a spec written in a repo shows in the open app, a deleted one says it is missing. The demo vault is a throwaway folder; the step's own path tells where.
test('a new spec appears in the open Project screen, a deleted one is marked missing', async ({ page, request }) => {
  const { path } = await (await request.get('/steps/notes/301')).json()
  const vault = dirname(dirname(dirname(dirname(path)))) // <vault>/projects/notes/steps/301.md
  const spec = join(vault, 'notes-repo', 'sprint', '999-live-test.md')

  await page.goto('/#/projects/notes')
  await expect(page.getByRole('button', { name: /Sprint 3/ })).toBeVisible()
  await expect(page.getByRole('button', { name: /Sprint 9/ })).toHaveCount(0)

  // It comes above Sprint 2: the cursor stays on Sprint 2, not on its place (1117).
  const sprint2 = page.getByRole('button', { name: 'Sprint 2' })
  await sprint2.click()
  await writeFile(spec, '# Step 999 — Live test\n\n## Goal\nSee it appear.\n')
  await expect(page.getByRole('button', { name: /Sprint 9/ })).toBeVisible({ timeout: 5000 })
  await expect(sprint2).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('button', { name: /Sprint 9/ }).click()
  await expect(page.locator('.pn', { hasText: /^Steps/ }).getByText('Live test')).toBeVisible()

  await page.goto('/#/steps/notes/999')
  await expect(page.getByText('See it appear.').first()).toBeVisible()
  await rm(spec)
  await expect(page.getByText(/Spec missing/)).toBeVisible({ timeout: 5000 })

  // A vault file goes only by hand; then the step leaves the app.
  await rm(join(vault, 'projects', 'notes', 'steps', '999.md'))
  await page.goto('/#/projects/notes')
  await expect(page.getByRole('button', { name: /Sprint 9/ })).toHaveCount(0, { timeout: 5000 })
})

// Step 1117: a burst of events never piles reads up on hubd, and what came last is on the screen.
test('one read of the counts at a time, however many events come', async ({ page, request }) => {
  const vault: string = (await (await request.get('/health')).json()).vault
  const file = join(vault, 'deadlines.md')
  const text = await readFile(file, 'utf8')
  let now = 0
  let most = 0
  let asked = 0
  await page.route('**/sync', async (r) => {
    asked++
    most = Math.max(most, ++now)
    await new Promise((ok) => setTimeout(ok, 400))
    now--
    await r.continue()
  })
  await page.goto('/#/now')
  await expect.poll(() => asked).toBeGreaterThan(0)
  for (let i = 0; i < 8; i++) {
    await writeFile(file, text)
    await page.waitForTimeout(100)
  }
  await expect.poll(() => asked).toBeGreaterThan(2)
  expect(most).toBe(1)
})
