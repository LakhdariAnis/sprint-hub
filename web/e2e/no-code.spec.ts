import { expect, test } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1109: a step that changed no code says so, and its sprint can still be approved.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/1109'
let p: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  const work = { file: 'car.txt', text: 'the car stops at the wall\n' }
  p = await sprintProject(request, 'aa-nocode', [{ id: '9741', title: 'Stop at the wall', work }, { id: '9742', title: 'Measure the track' }])
  for (const id of ['9741', '9742']) await p.run(request, id)
})
test.afterAll(async () => p.cleanup())

for (const [width, height] of [[1440, 900], [743, 730]]) {
  test(`no code changes at ${width}x${height}: Review page and sprint review`, async ({ page }) => {
    await page.setViewportSize({ width, height })
    await page.goto('/#/review')
    const head = page.locator('.pn h2 .id')
    // j / k walk every project's steps: go down to the no-code one.
    await expect(head).toBeVisible()
    for (let i = 0; i < 20 && (await head.textContent()) !== '9742'; i++) await page.keyboard.press('j')
    await expect(head).toHaveText('9742')
    await page.keyboard.press('d')
    await expect(page.locator('.rep')).toHaveText('No code changes.')
    await page.screenshot({ path: `${shots}/review-${width}.png` })

    await page.goto('/#/projects/aa-nocode/sprints/1/review')
    await page.getByRole('tab', { name: '9742' }).click()
    await expect(page.getByText('No code changes.')).toBeVisible()
    await expect(page.locator('.warn')).toHaveCount(0)
    await page.screenshot({ path: `${shots}/sprint-step-${width}.png`, fullPage: true })
    await page.getByRole('tab', { name: 'All' }).click()
    await expect(page.getByText('2/2 steps merged')).toBeVisible()
  })
}

test('a approves the sprint with the no-code step', async ({ page, request }) => {
  await page.goto('/#/projects/aa-nocode/sprints/1/review')
  await expect(page.getByText('2/2 steps merged')).toBeVisible()
  await page.keyboard.press('a')
  const dialog = page.getByRole('dialog')
  await expect(dialog).toBeVisible()
  await page.screenshot({ path: `${shots}/approve-1440.png` })
  await dialog.getByRole('button', { name: /Approve/ }).click()
  await expect.poll(async () => (await p.step(request, '9742')).state).toBe('approved')
  expect((await p.step(request, '9741')).state).toBe('approved')
})
