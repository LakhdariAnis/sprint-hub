import { expect, test, type Page } from '@playwright/test'
import { writeFile, mkdir } from 'node:fs/promises'

// Step 1610: while the phone has the screen, every page of the PC app says so, and `S` turns it off. The demo shares nothing (FakeShare).
test.describe.configure({ mode: 'serial' })
test.beforeAll(async ({ request }) => {
  const { vault } = await (await request.get('/health')).json()
  await mkdir(`${vault}/projects/demo/reports/103`, { recursive: true })
  await writeFile(`${vault}/projects/demo/reports/103/report.md`, '# 103\n\n## What changed\n- The list\n\nTest: http://127.0.0.1:5173/\n')
})
test.afterEach(({ request }) => request.post('/screen/off'))

const bar = (page: Page) => page.getByRole('alert').filter({ hasText: 'Your phone' })
const share = (page: Page, show: string) => page.request.post(`/demo/screen?project=demo&step=103&show=${show}`)

test('the bar comes by itself, stays on every page and after a reload, and S turns it off', async ({ page, request }) => {
  await page.goto('/#/now')
  await expect(page.locator('main[data-shown="#/now"]')).toBeVisible()
  await expect(bar(page)).toHaveCount(0)
  expect((await share(page, 'whole')).status()).toBe(200)
  await expect(bar(page)).toContainText(/Your phone sees and uses this screen: demo 103, until \d\d:\d\d/)
  await page.keyboard.press('4')
  await expect(page.locator('main[data-shown="#/projects"]')).toBeVisible()
  await expect(bar(page)).toBeVisible()
  await page.reload()
  await expect(bar(page)).toBeVisible()
  await page.keyboard.press('S')
  await expect(bar(page)).toHaveCount(0)
  await expect(page.getByText('off: the phone does not see this PC any more')).toBeVisible()
  expect(await (await request.get('/screen')).json()).toEqual({ on: null })
  await page.keyboard.press('S')
  await expect(page.getByText('the screen is not shared with the phone')).toBeVisible()
})

test('for an app and for the whole screen there is no step to name', async ({ page }) => {
  await page.goto('/#/now')
  expect((await page.request.post('/demo/screen?app=files')).status()).toBe(200)
  await expect(bar(page)).toContainText(/Your phone uses this PC, on a screen of its own, until \d\d:\d\d/)
  if (process.env.SHOT_APP) await page.screenshot({ path: process.env.SHOT_APP })
  expect((await page.request.post('/demo/screen?show=whole')).status()).toBe(200)
  await expect(bar(page)).toContainText(/Your phone sees and uses this screen, until \d\d:\d\d/)
  await page.keyboard.press('S')
  await expect(bar(page)).toHaveCount(0)
})

test('the button turns it off too, and the help names the key', async ({ page }) => {
  await page.goto('/#/now')
  await share(page, 'apart')
  await expect(bar(page)).toContainText('Your phone uses this PC, on a screen of its own')
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT })
  await bar(page).getByRole('button', { name: 'turn off' }).click()
  await expect(bar(page)).toHaveCount(0)
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' })).toContainText("the phone shares this PC's screen")
})
