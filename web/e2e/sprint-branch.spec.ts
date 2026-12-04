import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project.ts'

// Step 814a, spec 1 (801, 802): two steps of a `review: sprint` sprint, started from the page one after the other.
// The run of 941 ends, hubd merges its branch into sprint/1, so 942's branch starts with 941's commit.
let p: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, 'branchy', [{ id: '941', work: { file: 'one.txt', text: 'step 941\n' } }, { id: '942' }])
})

test.afterAll(async () => p.cleanup())

async function run(page: Page, id: string) {
  await page.goto(`/#/steps/branchy/${id}`)
  const chip = page.locator('.hd .chip:not(.ws)')
  await expect(chip).toHaveText(/todo/)
  await page.keyboard.press('s')
  await expect(chip).toHaveText(/done/, { timeout: 20_000 })
}

test('the second step of the sprint starts from the first one\'s merged work', async ({ page, request }) => {
  await run(page, '941')
  const one = await p.step(request, '941')
  expect(one.sprint_note).toBeNull()
  expect(one.sprint_commit).toHaveLength(1)
  const work = p.git('rev-parse', 'step/941-s')
  p.git('merge-base', '--is-ancestor', work, 'sprint/1') // throws when it is not
  expect(p.git('rev-parse', 'main')).toBe(p.git('rev-parse', 'origin/main')) // base untouched
  expect(p.git('branch', '--show-current')).toBe('main') // the merge never moved HEAD

  await run(page, '942')
  p.git('merge-base', '--is-ancestor', work, 'step/942-s')
  expect(p.git('show', 'step/942-s:one.txt')).toBe('step 941')
  expect((await p.step(request, '942')).sprint_note).toBe('nothing to merge') // the fake run committed nothing
  expect(await readFile(join(p.repo, 'base.txt'), 'utf8')).toBe('base\n')
})
