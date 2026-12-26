import { mkdir, rm, truncate, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

// Step 1608. Own project in the demo's throwaway vault, so other specs keep their steps.
let vault = ''
const files = () => join(vault, 'projects', 'fil', 'reports', '1', 'files')

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  const project = join(vault, 'projects', 'fil')
  await mkdir(join(vault, 'fil-repo', 'sprint'), { recursive: true })
  await mkdir(join(project, 'steps'), { recursive: true })
  await mkdir(files(), { recursive: true })
  await writeFile(join(project, 'reports', '1', 'report.md'), '# 1 — Walk the list\n\nYou can walk the list.\n')
  await writeFile(join(files(), 'report for client.pdf'), '%PDF-1.4\n')
  await writeFile(join(files(), 'demo-full.mp4'), '')
  await truncate(join(files(), 'demo-full.mp4'), 48_200_000) // no disk space: it is a hole
  await writeFile(join(project, 'project.md'), '---\nname: fil\nrepo: fil-repo\nmodel: haiku\nmerge: manual\n---\n')
  await writeFile(join(project, 'steps', '1.md'), '---\nstep: 1\ntitle: Walk the list\nstate: done\nby: claude\nmodel: haiku\n---\n\n## Runs\n- 2026-11-02 09:00 · haiku · session s-1 · task all\n\n## Review\nverdict:\ncomment:\n')
  await expect.poll(async () => (await request.get('/steps/fil/1')).status()).toBe(200)
})

test.afterAll(async () => {
  await rm(join(vault, 'projects', 'fil'), { recursive: true })
  await rm(join(vault, 'fil-repo'), { recursive: true })
})

test('the report ends with the files, and a new one appears', async ({ page, request }) => {
  await page.goto('/#/steps/fil/1')
  const list = page.getByRole('region', { name: 'Files to send' })
  await expect(list.getByRole('listitem')).toHaveCount(2)
  await expect(list.getByRole('listitem').filter({ hasText: 'demo-full.mp4' })).toContainText('48.2 MB, too big: only on the laptop')
  const pdf = list.getByRole('listitem').filter({ hasText: 'report for client.pdf' })
  await expect(pdf).toContainText('9 B')
  await expect(pdf).not.toContainText('laptop')
  const got = await request.get((await pdf.getByRole('link').getAttribute('href'))!)
  expect(got.headers()['content-type']).toBe('application/pdf')
  await writeFile(join(files(), 'new.txt'), 'new')
  await expect(list.getByRole('listitem')).toHaveCount(3)
})
