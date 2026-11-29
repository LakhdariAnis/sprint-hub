import { execFileSync } from 'node:child_process'
import { mkdir, readFile, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type APIRequestContext } from '@playwright/test'

// Step 705: a verdict typed into the step file (Obsidian on the phone) acts like the page's approve or changes.
// Its own project and git repo in the demo's throwaway vault, so no demo step changes.
let vault = ''
const step = (id: string) => join(vault, 'projects', 'filever', 'steps', `${id}.md`)
const git = (...args: string[]) => execFileSync('git', args, { cwd: join(vault, 'filever-repo'), encoding: 'utf8' })

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  await mkdir(join(vault, 'filever-repo'))
  git('init', '-q', '-b', 'main')
  git('config', 'user.name', 'e2e')
  git('config', 'user.email', 'e2e@hubd.invalid')
  git('commit', '-q', '--allow-empty', '-m', 'start')
  git('checkout', '-q', '-b', 'step/921-file')
  await writeFile(join(vault, 'filever-repo', 'a.txt'), 'step 921\n')
  git('add', '.')
  git('commit', '-q', '-m', 'step 921')
  git('checkout', '-q', 'main')
  await mkdir(join(vault, 'projects', 'filever', 'steps'), { recursive: true })
  await writeFile(join(vault, 'projects', 'filever', 'project.md'), '---\nname: filever\nrepo: filever-repo\nmodel: haiku\nmerge: manual\n---\n')
  const file = (id: string, state: string, branch: string) =>
    `---\nstep: ${id}\ntitle: File ${id}\nstate: ${state}\nby: claude\n${branch}---\n\n## Runs\n\n## Review\nverdict:\ncomment:\n`
  await writeFile(step('921'), file('921', 'done', 'branch: step/921-file\n'))
  await writeFile(step('922'), file('922', 'done', ''))
  await writeFile(step('923'), file('923', 'todo', ''))
  // The watcher acts only on a verdict that is new to a step it already knows.
  await expect.poll(async () => (await (await request.get('/projects/filever/steps')).json()).length).toBe(3)
})

test.afterAll(async () => {
  await rm(join(vault, 'projects', 'filever'), { recursive: true })
  await rm(join(vault, 'filever-repo'), { recursive: true })
})

async function verdict(id: string, lines: string) {
  const text = await readFile(step(id), 'utf8')
  await writeFile(step(id), text.replace('verdict:\ncomment:\n', lines))
}

test('verdict: approve in the file merges the step; the page shows it without a reload', async ({ page }) => {
  await page.goto('/#/steps/filever/921')
  await expect(page.locator('.chip.s-done')).toBeVisible()
  await verdict('921', 'verdict: approve\nhours: 0.5\ncomment:\n')
  await expect(page.locator('.chip.s-approved')).toBeVisible()
  expect(git('branch', '--merged', 'main')).toContain('step/921-file')
  expect(await readFile(step('921'), 'utf8')).toMatch(/^state: approved/m)
})

test('verdict: changes with a comment in the file asks for changes', async ({ page }) => {
  await page.goto('/#/steps/filever/922')
  await expect(page.locator('.chip.s-done')).toBeVisible()
  await verdict('922', 'verdict: changes\ncomment: rename the list\n')
  await expect(page.locator('.chip.s-changes')).toBeVisible()
  await expect(page.getByText('YOUR LAST COMMENT rename the list')).toBeVisible()
})

async function notified(request: APIRequestContext, body: string) {
  const sent = (await (await request.get('/demo/notifications')).json()) as { title: string; body: string }[]
  return sent.some((n) => n.title === 'Verdict ignored' && n.body.startsWith(body))
}

test('a verdict on a todo step is ignored: it stays todo', async ({ page, request }) => {
  await page.goto('/#/steps/filever/923')
  await expect(page.locator('.chip.s-todo')).toBeVisible()
  await verdict('923', 'verdict: approve\ncomment:\n')
  await expect.poll(() => notified(request, 'filever 923: the step is todo')).toBe(true)
  await expect(page.locator('.chip.s-todo')).toBeVisible()
  expect(await readFile(step('923'), 'utf8')).toMatch(/^state: todo/m)
})
