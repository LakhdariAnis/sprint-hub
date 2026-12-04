import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project.ts'

// Step 814a, spec 6 (812, 813): two approved sprints wait for the night push. `pushy` goes to its remote
// from the Push panel; `localy` is `push: false` and never does, by the panel or by the API.
let pushy: Awaited<ReturnType<typeof sprintProject>>
let localy: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  pushy = await sprintProject(request, 'pushy', [{ id: '991', work: { file: 'a.txt', text: 'from 991\n' } }])
  localy = await sprintProject(request, 'localy', [{ id: '992', work: { file: 'b.txt', text: 'from 992\n' } }], 'push: false\n')
  for (const [p, name, id] of [[pushy, 'pushy', '991'], [localy, 'localy', '992']] as const) {
    await p.run(request, id)
    expect((await request.post(`/projects/${name}/sprints/1/approve`, { data: {} })).status()).toBe(200)
  }
})

test.afterAll(async () => {
  await pushy.cleanup()
  await localy.cleanup()
})

test('P lists both merged sprints, Push sends pushy to its remote, localy stays local', async ({ page, request }) => {
  const before = localy.remote('rev-parse', 'main')
  await page.goto('/#/today')
  await page.keyboard.press('Shift+P')
  const panel = page.getByRole('dialog', { name: 'Push' })
  const row = panel.locator('[data-project="pushy"]')
  const local = panel.locator('[data-project="localy"]')
  await expect(row).toContainText('main → origin/main')
  await expect(row).toContainText('3 commits') // the step's commit, its merge into sprint/1, the sprint's merge
  await row.getByRole('button', { name: /main → origin\/main/ }).click()
  await expect(row).toContainText("Merge branch 'sprint/1'")
  await expect(local).toContainText('local only')
  await expect(local.getByRole('button', { name: /^Push/ })).toHaveCount(0)

  await row.getByRole('button', { name: /^Push/ }).click()
  await expect(panel.getByRole('alertdialog')).toContainText('Push 3 commits of pushy to origin/main?')
  await page.keyboard.press('y')
  await expect(row).toContainText('pushed ✔')
  expect(pushy.remote('rev-parse', 'main')).toBe(pushy.git('rev-parse', 'main'))
  expect(pushy.git('rev-list', '--count', 'origin/main..main')).toBe('0')
  expect(pushy.remote('branch', '--list')).not.toContain('sprint/1') // only base goes

  // `push: false`: the API refuses too, and the remote never moved.
  const r = await request.post('/projects/localy/push')
  expect(r.status()).toBe(409)
  expect((await r.json()).detail).toBe('localy: local only')
  expect(localy.remote('rev-parse', 'main')).toBe(before)
  expect(localy.git('rev-list', '--count', 'origin/main..main')).toBe('3')
})
