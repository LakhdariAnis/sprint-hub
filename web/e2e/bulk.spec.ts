import { execFileSync } from 'node:child_process'
import { mkdir, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

// Step 804: B on a `review: sprint` project queues the next steps, the line follows the queue.
// Its own project and git repo in the demo's throwaway vault (the demo's notes steps belong to loop.spec).
let vault = ''
const repo = () => join(vault, 'bulky-repo')
const git = (...args: string[]) => execFileSync('git', args, { cwd: repo(), encoding: 'utf8' })

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  await mkdir(join(repo(), 'sprint'), { recursive: true })
  await writeFile(join(repo(), '.gitignore'), 'sprint/\n')
  git('init', '-q', '-b', 'main')
  git('config', 'user.name', 'e2e')
  git('config', 'user.email', 'e2e@hubd.invalid')
  git('add', '.')
  git('commit', '-q', '-m', 'start')
  await mkdir(join(vault, 'projects', 'bulky', 'steps'), { recursive: true })
  await writeFile(join(vault, 'projects', 'bulky', 'project.md'), '---\nname: bulky\nrepo: bulky-repo\nmodel: haiku\nmerge: manual\nreview: sprint\n---\n')
  // 931 has many tasks: the fake run ticks one every 0.5 s, so the line stays up for a few seconds.
  const tasks = (n: number) => Array.from({ length: n }, (_, i) => `- Task ${i + 1}\n`).join('')
  for (const [id, title, n, extra] of [['931', 'First', 14, ''], ['932', 'Second', 4, ''], ['933', 'Third', 2, 'Bulk: no — discussion\n\n']] as const) {
    await writeFile(join(repo(), 'sprint', `${id}-s.md`), `# Step ${id} — ${title}\n\n${extra}## Tasks\n${tasks(n)}`)
    await writeFile(join(vault, 'projects', 'bulky', 'steps', `${id}.md`), `---\nstep: ${id}\ntitle: ${title} step\nstate: todo\nby: claude\nsprint: 9\n---\n\n## Runs\n\n## Review\nverdict:\ncomment:\n`)
  }
  await expect.poll(async () => (await (await request.get('/projects/bulky/steps')).json()).length).toBe(3)
})

test.afterAll(async () => {
  await rm(join(vault, 'projects', 'bulky'), { recursive: true })
  await rm(repo(), { recursive: true })
})

test('B lists the steps up to Bulk: no, Enter queues, the line on Today follows it', async ({ page }) => {
  await page.goto('/#/projects/bulky')
  const badge = page.locator('.need', { hasText: 'needs you' })
  await expect(badge).toHaveCount(1)
  await expect(badge).toHaveAttribute('title', 'discussion')

  await page.keyboard.press('B')
  const panel = page.getByRole('dialog', { name: 'Bulk run' })
  await expect(panel.getByRole('list', { name: 'Steps it will run' }).getByRole('listitem')).toHaveText([/931 First step/, /932 Second step/])
  await expect(panel).toContainText('933 ends the list')
  await expect(panel).toContainText('discussion')
  await page.keyboard.press('Enter')
  await expect(panel).toHaveCount(0)

  const line = page.getByRole('status').filter({ hasText: 'Bulk:' })
  await expect(line).toHaveText('Bulk: 931 · next 932')
  await page.keyboard.press('B') // a queue goes: B offers to stop it, asks first, and cancel keeps it
  await expect(page.getByRole('alertdialog', { name: 'Stop the queue of bulky?' })).toContainText('932')
  await page.keyboard.press('n')
  await expect(line).toHaveText('Bulk: 931 · next 932')

  await page.goto('/#/today')
  await expect(page.getByRole('status').filter({ hasText: 'bulky' }).filter({ hasText: 'Bulk:' })).toHaveText(/^bulkyBulk: (931 · next 932|932 · next none)$/)
  await expect(page.getByRole('status').filter({ hasText: 'Bulk: 932' })).toBeVisible({ timeout: 30_000 }) // the line moved on when 931 ended
  await expect(page.getByRole('status').filter({ hasText: 'Bulk:' })).toHaveCount(0, { timeout: 30_000 }) // and is gone when the queue is done
})

test('B on a project without review: sprint says so', async ({ page }) => {
  await page.goto('/#/projects/demo')
  await expect(page.getByRole('heading', { name: /demo/ })).toBeVisible()
  await page.keyboard.press('B')
  await expect(page.getByText('bulk needs review: sprint')).toBeVisible()
})
