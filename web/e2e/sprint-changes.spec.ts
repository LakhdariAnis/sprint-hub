import { writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project.ts'

// Step 814a, spec 3 (808): changes on the middle step of a merged sprint rerun only that step; its fix merges again.
let p: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, 'changey', [
    { id: '961', work: { file: 'a.txt', text: 'from 961\n' } },
    { id: '962', work: { file: 'b.txt', text: 'from 962\n' } },
    { id: '963', work: { file: 'c.txt', text: 'from 963\n' } },
  ])
})

test.afterAll(async () => p.cleanup())

test('request changes on 962: 961 and 963 stay done, the rerun merges its fix into the sprint', async ({ page, request }) => {
  for (const id of ['961', '962', '963']) await p.run(request, id)
  await page.goto('/#/projects/changey/sprints/1/review')
  await expect(page.getByText('3/3 steps merged')).toBeVisible()

  await page.getByRole('tab', { name: /962/ }).click()
  await page.keyboard.press('c')
  const box = page.getByRole('textbox', { name: 'Review comment' })
  await expect(box).toBeFocused()
  await box.fill('b.txt needs a second line')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('status').filter({ hasText: 'changes requested, not rerun yet' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Approve sprint' })).toBeDisabled()
  expect((await p.step(request, '961')).state).toBe('done')
  expect((await p.step(request, '963')).state).toBe('done')

  // What Claude commits in the rerun, made before it as in the first run.
  p.git('checkout', '-q', 'step/962-s')
  await writeFile(join(p.repo, 'b.txt'), 'from 962\nsecond line\n')
  p.git('commit', '-q', '-am', 'step 962: second line')
  p.git('checkout', '-q', 'main')

  await page.goto('/#/steps/changey/962')
  const chip = page.locator('.hd .chip:not(.ws)')
  await expect(chip).toHaveText(/changes/)
  await page.keyboard.press('s') // resumes the run's chat with the comment
  await expect(chip).toHaveText(/done/, { timeout: 20_000 })

  const step = await p.step(request, '962')
  expect(step.sprint_commit).toHaveLength(2)
  expect(step.sprint_note).toBeNull()
  for (const id of ['961', '963']) {
    const s = await p.step(request, id)
    expect([s.state, s.runs.length, s.sprint_commit.length]).toEqual(['done', 1, 1])
  }
  // sprint/1 has the fix and kept the later step's work.
  expect(p.git('show', 'sprint/1:b.txt')).toBe('from 962\nsecond line')
  expect(p.git('show', 'sprint/1:c.txt')).toBe('from 963')
  expect(p.git('show', 'sprint/1:a.txt')).toBe('from 961')

  await page.goto('/#/projects/changey/sprints/1/review')
  await expect(page.getByText('3/3 steps merged')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Approve sprint' })).toBeEnabled()
})
