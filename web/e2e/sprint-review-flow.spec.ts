import { writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project.ts'

// Step 814a, spec 2 (805-807): the review of a sprint whose steps hubd merged itself.
// 951 and 952 merge, 953 changes the same line of shared.txt as 952: its merge conflicts while the review is open.
let p: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, 'reviewy', [
    { id: '951', work: { file: 'a.txt', text: 'from 951\n' } },
    { id: '952', work: { file: 'shared.txt', text: 'from 952\n' } },
    { id: '953', work: { file: 'shared.txt', text: 'from 953\n' } },
  ])
  await writeFile(join(p.repo, 'sprint', 'PROGRESS.md'), '# Progress\n\n## 2026-12-04 — Step 951 a.txt\n\nBuilt: a.txt for the review.\n')
})

test.afterAll(async () => p.cleanup())

test('All has the whole diff, each step tab its own; a conflict shows without a reload', async ({ page, request }) => {
  await p.run(request, '951')
  await p.run(request, '952')
  await page.goto('/#/projects/reviewy/sprints/1/review')

  // All: both merged steps in the whole diff, 953 not run yet, approve disabled.
  await expect(page.getByText('2/3 steps merged')).toBeVisible()
  await expect(page.locator('.diff .p', { hasText: 'a.txt' }).first()).toBeVisible()
  await expect(page.locator('.diff .p', { hasText: 'shared.txt' }).first()).toBeVisible()
  const stuck = page.getByRole('status').filter({ hasText: 'Not in the sprint yet' })
  await expect(stuck).toContainText('953 Step 953: not run yet (todo)')
  await expect(page.getByRole('button', { name: 'Approve sprint' })).toBeDisabled()

  // Live: 953 runs and ends while the page is open; its conflict replaces "not run yet".
  expect((await request.post('/steps/reviewy/953/start')).status()).toBe(200)
  await expect(stuck).toContainText('953 Step 953: merge conflict in shared.txt', { timeout: 20_000 })
  await expect(page.getByText('2/3 steps merged')).toBeVisible()
  await expect(page.getByRole('tab', { name: /953/ })).toContainText('!')

  // Step tabs: report, checklist, and only the step's own diff.
  await page.keyboard.press('l')
  await expect(page.getByRole('tab', { name: /951/ })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByText('Built: a.txt for the review.')).toBeVisible()
  await expect(page.getByText('Task 2 of 951')).toBeVisible()
  await expect(page.locator('.diff .p', { hasText: 'a.txt' }).first()).toBeVisible()
  await expect(page.locator('.diff .p', { hasText: 'shared.txt' })).toHaveCount(0)
  await page.keyboard.press('l')
  await expect(page.getByRole('tab', { name: /952/ })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByText('No report.')).toBeVisible()
  await expect(page.locator('.diff .p', { hasText: 'shared.txt' }).first()).toBeVisible()
  await expect(page.locator('.diff .p', { hasText: 'a.txt' })).toHaveCount(0)
  await page.keyboard.press('l')
  await expect(page.getByRole('status').filter({ hasText: 'merge conflict in shared.txt' })).toBeVisible()
  await expect(page.getByText('No diff: 953 is not merged into sprint/1.')).toBeVisible()
  expect(p.git('show', 'sprint/1:shared.txt')).toBe('from 952') // the failed merge left sprint/1 as it was
})
