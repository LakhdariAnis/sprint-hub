import { execFileSync } from 'node:child_process'
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

// Step 810, smoke only (the full e2e is 814a). Own project `shipper` in the demo's throwaway vault, a real git repo with `sprint/1` ready.
let vault = ''
const git = (cwd: string, ...a: string[]) => execFileSync('git', ['-c', 'user.name=t', '-c', 'user.email=t@t.invalid', ...a], { cwd, encoding: 'utf8' }).trim()

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  const repo = join(vault, 'shipper-repo')
  await mkdir(join(repo, 'sprint'), { recursive: true })
  await mkdir(join(vault, 'projects', 'shipper', 'steps'), { recursive: true })
  await writeFile(join(repo, '.gitignore'), 'sprint/\n')
  await writeFile(join(repo, 'sprint', 'README.md'), '# P\n\n## Sprints\n\n| Sprint | Track | Week | Version | Goal | Planned | Actual | Status |\n|---|---|---|---|---|---|---|---|\n| 1 | personal | 2026-W47 | 0.2.0 | Core | 10 h | | current |\n')
  git(repo, 'init', '-q', '-b', 'main')
  git(repo, 'add', '.')
  git(repo, 'commit', '-q', '-m', 'base')
  git(repo, 'checkout', '-q', '-b', 'sprint/1')
  await writeFile(join(repo, 'a.txt'), 'a\n')
  git(repo, 'add', 'a.txt')
  git(repo, 'commit', '-q', '-m', 'step 901: a')
  const sha = git(repo, 'rev-parse', 'HEAD')
  git(repo, 'checkout', '-q', 'main')
  await writeFile(join(vault, 'projects', 'shipper', 'project.md'), '---\nname: shipper\nrepo: shipper-repo\nmodel: haiku\nmerge: manual\nreview: sprint\n---\n')
  await writeFile(join(vault, 'projects', 'shipper', 'steps', '901.md'), `---\nstep: 901\ntitle: Ship it\nstate: done\nby: claude\nbranch: step/901-ship\nsprint: 1\nsprint_commit: ${sha}\n---\n\n## Runs\n\n## Review\nverdict:\ncomment:\n`)
  await expect.poll(async () => (await (await request.get('/projects/shipper/steps')).json()).length).toBe(1)
})

test.afterAll(async () => {
  await rm(join(vault, 'projects', 'shipper'), { recursive: true })
  await rm(join(vault, 'shipper-repo'), { recursive: true })
})

test('a opens the panel on a ready sprint, Enter merges and closes it', async ({ page }) => {
  await page.goto('/#/projects/shipper/sprints/1/review')
  await expect(page.getByRole('tab', { name: 'All' })).toBeVisible()
  await page.keyboard.press('a')
  const panel = page.getByRole('dialog', { name: 'Approve sprint 1' })
  await expect(panel).toContainText('sprint/1 into main: 1 commit')
  await expect(panel).toContainText('Not pushed: push tonight from Push')
  await page.keyboard.type('0.5')
  await expect(panel).toContainText('0.5 h')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/projects\/shipper$/)
  await expect(page.getByText('Sprint 1 merged, not pushed')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Sprint 1' })).toContainText('closed')
  expect(git(join(vault, 'shipper-repo'), 'log', '--format=%s', 'main')).toContain('Merge')
  expect(await readFile(join(vault, 'shipper-repo', 'a.txt'), 'utf8')).toBe('a\n')
})

test('a on a sprint that is not ready names the step instead of opening', async ({ page }) => {
  await page.goto('/#/projects/notes/sprints/2/review')
  await expect(page.getByRole('tab', { name: 'All' })).toBeVisible()
  await page.keyboard.press('a')
  await expect(page.getByText(/Sprint 2 is not ready: step 204/)).toBeVisible()
  await expect(page.getByRole('dialog', { name: /Approve sprint/ })).toHaveCount(0)
})
