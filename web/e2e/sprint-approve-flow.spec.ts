import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project.ts'

// Step 814a, spec 4 (809, 810): approve a sprint hubd merged step by step; base gets it locally, the remote never does.
let p: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, 'approvy', [
    { id: '971', work: { file: 'a.txt', text: 'from 971\n' } },
    { id: '972', work: { file: 'b.txt', text: 'from 972\n' } },
  ])
})

test.afterAll(async () => p.cleanup())

test('a shows the panel, Enter merges sprint/1 into main, approves both steps, closes the sprint, pushes nothing', async ({ page, request }) => {
  for (const id of ['971', '972']) await p.run(request, id)
  const remote = p.remote('rev-parse', 'main')

  await page.goto('/#/projects/approvy/sprints/1/review')
  await expect(page.getByText('2/2 steps merged')).toBeVisible()
  await page.keyboard.press('a')
  const panel = page.getByRole('dialog', { name: 'Approve sprint 1' })
  await expect(panel).toContainText(/sprint\/1 into main: 4 commits/) // two step commits, two merges
  await expect(panel).toContainText('step 971: a.txt')
  await expect(panel).toContainText('Not pushed: push tonight from Push')
  await expect(panel).not.toContainText('Client report') // no `client:` in this project
  await page.keyboard.type('1')
  await expect(panel).toContainText(/actual\s*1(\.\d+)? h/) // 1 h of Anis's, plus the fake runs' minutes
  await page.keyboard.press('Enter')

  await expect(page).toHaveURL(/#\/projects\/approvy$/)
  await expect(page.getByText('Sprint 1 merged, not pushed')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sprint 1' })).toContainText('closed')
  for (const id of ['971', '972']) expect((await p.step(request, id)).state).toBe('approved')

  // Merged on base, locally only.
  expect(p.git('branch', '--show-current')).toBe('main')
  expect(p.git('log', '-1', '--format=%s', 'main')).toMatch(/^Merge branch 'sprint\/1'/)
  expect(await readFile(join(p.repo, 'a.txt'), 'utf8')).toBe('from 971\n')
  expect(await readFile(join(p.repo, 'b.txt'), 'utf8')).toBe('from 972\n')
  expect(p.remote('rev-parse', 'main')).toBe(remote)
  expect(p.git('rev-list', '--count', 'origin/main..main')).toBe('5')
  expect(await readFile(join(p.repo, 'sprint', 'README.md'), 'utf8')).toMatch(/\| 1 \|.*\| closed \|/)
})
