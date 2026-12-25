import { execFileSync } from 'node:child_process'
import { writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1611b: `o` on a finished step while another one runs in the project's folder.
let p: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, 'talkp', [
    { id: '971', title: 'Import the notes', tasks: 3, work: { file: 'a.txt', text: 'one\n' } },
    { id: '972', title: 'Search in the notes', tasks: 60 },
  ])
})

test.afterAll(async ({ request }) => {
  await request.post('/steps/talkp/972/stop')
  await p.cleanup()
})

test('the chat of a finished step opens in its own folder, which goes once all is merged', async ({ page, request }) => {
  await p.run(request, '971')
  expect((await request.post('/steps/talkp/972/start')).status()).toBe(200)
  const before = [p.git('rev-parse', 'HEAD'), p.git('status', '--porcelain')]
  await expect.poll(async () => {
    await page.goto('/#/steps/talkp/971')
    return page.getByRole('heading', { name: 'Import the notes' }).isVisible()
  }).toBe(true)
  await page.keyboard.press('o')
  const note = page.getByRole('note')
  await expect(note).toContainText('This chat works in a folder of its own')
  const { folder } = await p.step(request, '971')
  await expect(note).toContainText(folder)
  await writeFile(join(folder, 'a.txt'), 'two\n')
  // The fake run ends: the change is not committed.
  await expect(note).toContainText('stays: uncommitted changes in a.txt', { timeout: 30_000 })
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, '2.png') })
  expect(p.git('show', 'sprint/1:a.txt')).toBe('one')
  execFileSync('git', ['commit', '-qam', 'two'], { cwd: folder })
  await page.keyboard.press('o')
  await expect(note).toContainText('This chat works in a folder of its own')
  if (process.env.SHOTS) await page.screenshot({ path: join(process.env.SHOTS, '1.png') })
  await expect(note).toHaveCount(0, { timeout: 30_000 })
  await expect.poll(async () => (await p.step(request, '971')).own_folder, { timeout: 30_000 }).toBe(false)
  expect(p.git('show', 'sprint/1:a.txt')).toBe('two')
  expect([p.git('rev-parse', 'HEAD'), p.git('status', '--porcelain')]).toEqual(before)
  expect((await p.step(request, '972')).state).toBe('doing')
})
