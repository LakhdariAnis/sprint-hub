import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project.ts'

// Step 814a, spec 5 (811a, 811b): a work project's sprint review. Approve without a report asks first;
// FakeChat writes the report, Anis edits and saves it, then approve goes through with no question.
let p: Awaited<ReturnType<typeof sprintProject>>
let vault = ''

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, 'clienty', [{ id: '981', work: { file: 'a.txt', text: 'from 981\n' } }], 'client: Test client\n')
  vault = (await (await request.get('/health')).json()).vault
})

test.afterAll(async () => p.cleanup())

test('approve without a report asks first; write, edit, save it, then approve', async ({ page, request }) => {
  await p.run(request, '981')
  await page.goto('/#/projects/clienty/sprints/1/review')
  await expect(page.getByText('1/1 steps merged')).toBeVisible()

  // No report yet: the first Enter asks, Esc cancels and nothing is approved.
  await page.keyboard.press('a')
  const panel = page.getByRole('dialog', { name: 'Approve sprint 1' })
  await expect(panel).toContainText('Client report: not written')
  await expect(panel).toContainText('sprint/1 into main: 2 commits')
  await page.keyboard.press('Enter')
  await expect(panel.getByRole('alert')).toContainText('Approve without a report? Enter = yes, Esc = cancel')
  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  await expect(page).toHaveURL(/sprints\/1\/review$/)
  expect((await p.step(request, '981')).state).toBe('done')

  // Write with FakeChat, edit in place, save: the vault file changes.
  await page.getByRole('tab', { name: 'Report' }).click()
  await page.getByRole('button', { name: 'Write report' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Write report' }).click()
  await expect(page.getByText('Notes in order.', { exact: true })).toBeVisible({ timeout: 20_000 })
  await page.keyboard.press('E')
  const box = page.getByRole('textbox', { name: 'Report text' })
  await expect(box).toBeFocused()
  await box.fill('# Test client: sprint 1\n\nThe a file is in.')
  await page.keyboard.press('Control+s')
  await expect(page.getByText('The a file is in.')).toBeVisible()
  const file = await readFile(join(vault, 'projects', 'clienty', 'reports', 'sprint-1.md'), 'utf8')
  expect(file).toContain('The a file is in.')

  // Written: a shows its state and one Enter approves.
  await page.keyboard.press('a')
  await expect(panel).toContainText('Client report: edited')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/projects\/clienty$/)
  await expect(page.getByRole('button', { name: 'Sprint 1' })).toContainText('closed')
  expect((await p.step(request, '981')).state).toBe('approved')
})
