import { mkdir, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

// Step 1214. Its own project in the demo's throwaway vault: a run whose chat is open, with no hook that listens.
let vault = ''

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  const steps = join(vault, 'projects', 'msgs', 'steps')
  await mkdir(steps, { recursive: true })
  await writeFile(join(vault, 'projects', 'msgs', 'project.md'), '---\nname: msgs\nmodel: haiku\nmerge: manual\n---\n')
  await writeFile(join(steps, '901.md'), '---\nstep: 901\ntitle: Import the notes\nstate: doing\nby: claude\n---\n\n## Runs\n- 2026-10-19 09:00 · sonnet · session msgs-901 · task all\n')
  await expect.poll(async () => (await request.get('/steps/msgs/901')).status()).toBe(200)
})

test.afterAll(async () => {
  await rm(join(vault, 'projects', 'msgs'), { recursive: true })
})

test('the Step screen shows what waits for Claude until Claude has it', async ({ page, request }) => {
  await page.goto('/#/steps/msgs/901')
  await expect(page.getByRole('heading', { name: 'Import the notes' })).toBeVisible()
  const box = page.getByRole('region', { name: 'Messages that wait' })
  await expect(box).toHaveCount(0)
  await request.post('/steps/msgs/901/message', { data: { text: 'Also accept dates like 22.12.2026' } })
  await expect(box).toContainText('Your message waits for Claude')
  await request.post('/steps/msgs/901/message', { data: { text: 'And skip the export, we do it later' } })
  await expect(box).toContainText('Your 2 messages wait for Claude')
  await expect(box).toContainText('Also accept dates like 22.12.2026')
  // What `hubd.hook` does at the end of a turn.
  const who = { session_id: 'msgs-901', step: '901' }
  const { ids } = await (await request.post('/runs/messages', { data: who })).json()
  expect(ids).toHaveLength(2)
  await request.post('/runs/messages/took', { data: { ...who, ids } })
  await expect(box).toHaveCount(0)
})
