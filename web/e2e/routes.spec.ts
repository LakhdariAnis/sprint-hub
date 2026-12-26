import { expect, test } from '@playwright/test'

// Step 909: Now is home. Today and Review are gone: old links land on Now. 1107 added Review (the reports) on `0`.
test('the app opens on Now', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Now' })).toBeVisible() // the bare URL shows Now
})

for (const old of ['today', 'review/demo/103', 'review/hours/801']) {
  test(`#/${old} lands on Now`, async ({ page }) => {
    await page.goto(`/#/${old}`)
    await expect(page).toHaveURL(/#\/now$/)
    await expect(page.getByRole('heading', { name: 'Now' })).toBeVisible()
    await page.goto('/#/projects')
    await page.evaluate((h) => (location.hash = h), `#/${old}`) // a link followed inside the app
    await expect(page).toHaveURL(/#\/now$/)
  })
}

test('1…6, 0 and ? : the nav, the keys and Help agree', async ({ page }) => {
  await page.goto('/#/projects')
  const tabs = page.locator('nav.sb .sl > a.tb').filter({ has: page.locator('svg') })
  await expect(tabs).toHaveText([/^Chat\s*1$/, /^Now\s*(\d+\s*)?2$/, /^Tomorrow\s*3$/, /^Projects\s*4$/, /^Questions\s*(\d+\s*)?5$/, /^Settings\s*6$/, /^Usage\s*U$/, /^Review\s*(\d+\s*)?0$/])
  for (const [key, url, tab] of [['1', /#\/chat$/, 'Chat'], ['2', /#\/now$/, 'Now'], ['3', /#\/tomorrow$/, 'Tomorrow'], ['4', /#\/projects$/, 'Projects'], ['5', /#\/questions$/, 'Questions'], ['6', /#\/settings$/, 'Settings'], ['0', /#\/review$/, 'Review']] as const) {
    await page.goto('/#/projects')
    await page.keyboard.press(key)
    await expect(page).toHaveURL(url)
    await expect(page.locator('nav.sb a.tb.on').first()).toContainText(tab)
  }
  await page.goto('/#/now')
  await page.keyboard.press('?')
  const help = page.getByRole('dialog', { name: 'Key help' })
  await expect(help).toContainText('Chat, Now, Tomorrow, Projects, Questions, Settings')
  await expect(help).not.toContainText('go to Today')
  await expect(help).not.toContainText('go to Review')
  // Longer than the window: it stays inside and j / k scroll it (1118).
  await page.setViewportSize({ width: 743, height: 730 })
  const box = (await help.boundingBox())!
  expect(box.y).toBeGreaterThanOrEqual(0)
  expect(box.y + box.height).toBeLessThanOrEqual(730)
  for (let i = 0; i < 80; i++) await page.keyboard.press('j')
  await expect(help.getByText('scroll this list')).toBeInViewport()
  await page.keyboard.press('k')
  await expect(help.getByText('scroll this list')).not.toBeInViewport()
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.keyboard.press('Escape')
  for (const [g, url] of [['n', /#\/now$/], ['m', /#\/tomorrow$/], ['p', /#\/projects$/], ['q', /#\/questions$/], ['s', /#\/settings$/], ['c', /#\/chat$/]] as const) {
    await page.keyboard.press('g')
    await page.keyboard.press(g)
    await expect(page).toHaveURL(url)
  }
  await page.goto('/#/now')
  await expect(page.locator('main')).toHaveAttribute('data-shown', '#/now')
  await page.keyboard.press('g')
  await page.keyboard.press('t') // Today is gone: g t does nothing
  await expect(page).toHaveURL(/#\/now$/)
})

test('deadlines show on Now', async ({ page }) => {
  await page.goto('/#/now')
  const rows = page.getByLabel('Deadlines, next 7 days').locator('.dl')
  await expect(rows.first()).toContainText('d late')
  await page.screenshot({ path: '../sprint/shots/909/e2e-now-deadlines.png' })
})
