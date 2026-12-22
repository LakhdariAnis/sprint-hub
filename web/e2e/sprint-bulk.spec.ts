import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project.ts'

// Step 814a, spec 7 (803, 804): bulk runs with FakeRunner. `queuey` runs three steps one after the other and
// stops before its `Bulk: no` step; in `stoppy` a run that ends with its checklist not done stops the queue.
let queuey: Awaited<ReturnType<typeof sprintProject>>
let stoppy: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  // Only 1001 has work: the branches of 1002 and 1003 are made when their runs start, from sprint/1 as it is then.
  queuey = await sprintProject(request, 'queuey', [{ id: '1001', work: { file: '1001.txt', text: 'from 1001\n' } }, { id: '1002' }, { id: '1003' }, { id: '1004', spec: 'Bulk: no — Anis picks the layout\n\n' }, { id: '1005' }])
  // Ids with no demo id in them: other specs find demo steps by /101/ and the like.
  stoppy = await sprintProject(request, 'stoppy', [{ id: '1081', tasks: 8 }, { id: '1082' }])
})

test.afterAll(async () => {
  await queuey.cleanup()
  await stoppy.cleanup()
})

async function queue(page: Page, name: string, steps: RegExp[]) {
  await page.goto(`/#/projects/${name}`)
  await expect(page.getByRole('button', { name: 'Sprint 1' })).toBeVisible()
  await page.keyboard.press('B')
  const panel = page.getByRole('dialog', { name: 'Bulk run' })
  await expect(panel.getByRole('list', { name: 'Steps it will run' }).getByRole('listitem')).toHaveText(steps)
  return panel
}

test('three queued steps run one after the other, each from the merged one before; Bulk: no is not run', async ({ page, request }) => {
  const panel = await queue(page, 'queuey', [/1001/, /1002/, /1003/])
  await expect(panel).toContainText('1004 ends the list')
  await page.keyboard.press('Enter')

  // The line follows the queue: one run at a time, in id order.
  const line = page.getByRole('status').filter({ hasText: 'Bulk:' })
  await expect(line).toContainText('Bulk: 1001 · next 1002 1003')
  await expect(line).toContainText('Bulk: 1002 · next 1003', { timeout: 15_000 })
  await expect(line).toContainText('Bulk: 1003 · next none', { timeout: 15_000 })
  await expect(line).toHaveCount(0, { timeout: 15_000 })

  for (const [id, merged, note] of [['1001', 1, null], ['1002', 0, 'nothing to merge'], ['1003', 0, 'nothing to merge']] as const) {
    const s = await queuey.step(request, id)
    expect([s.state, s.runs.length, s.sprint_commit.length, s.sprint_note]).toEqual(['done', 1, merged, note])
  }
  for (const id of ['1004', '1005']) expect((await queuey.step(request, id)).state).toBe('todo')
  // The later runs started after 1001 had merged: their branches hold its work.
  for (const b of ['step/1002-s', 'step/1003-s']) expect(queuey.git('show', `${b}:1001.txt`)).toBe('from 1001')
  expect((await (await request.get('/projects/queuey/bulk')).json()).stopped).toBeNull()
})

test('a run finished with its checklist not done stops the queue; the next step stays todo', async ({ page, request }) => {
  await queue(page, 'stoppy', [/1081/, /1082/])
  await page.keyboard.press('Enter')
  await expect(page.getByRole('status').filter({ hasText: 'Bulk: 1081' })).toBeVisible()

  // f, y on the Step screen ends the run halfway through its 8 tasks.
  await page.goto('/#/steps/stoppy/1081')
  await expect(page.locator('.hd .chip:not(.ws)')).toHaveText(/running/)
  await page.keyboard.press('f')
  await page.keyboard.press('y')
  await expect(page.locator('.hd .chip:not(.ws)')).toHaveText(/done/)

  await page.goto('/#/projects/stoppy')
  await expect(page.getByRole('status').filter({ hasText: 'Bulk stopped at 1081: checklist not done' })).toBeVisible()
  // The fake run still ticks to its end; its late end must not start 1082 either.
  await expect.poll(async () => (await stoppy.step(request, '1081')).tasks.every((t: { state: string }) => t.state === 'done'), { timeout: 15_000 }).toBe(true)
  await page.waitForTimeout(1000)
  expect((await stoppy.step(request, '1082')).state).toBe('todo')
  expect((await (await request.get('/projects/stoppy/bulk')).json())).toMatchObject({ queue: [], running: null, stopped: { step: '1081', reason: 'checklist not done' } })
})
