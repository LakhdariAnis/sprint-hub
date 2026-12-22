import { expect, test, type Page } from '@playwright/test'

// Step 1010: the @ mail lane on Now and the Internship card on Tomorrow, in demo mode. /now is fetched for real and only
// `day.started` is set, so today's plan (now.spec swaps it) is never touched and nothing is moved.
const shots = '../sprint/shots/1010'
const sizes = [{ width: 1440, height: 900 }, { width: 743, height: 730 }]
const shoot = async (page: Page, name: string) => {
  for (const s of sizes) (await page.setViewportSize(s), await page.waitForTimeout(500), await page.screenshot({ path: `${shots}/${name}-${s.width}.png` }))
  await page.setViewportSize(sizes[0])
}
const status = (page: Page) => page.locator('.keys .msg')
const atItem = (page: Page) => page.getByRole('group', { name: /^internship mails/ })
// /now is refetched on every event of the other specs: a route still in flight when the test ends is no failure.
test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }))

async function openNow(page: Page, mails: boolean) {
  await page.route('**/now', async (route) => {
    const v = await (await route.fetch()).json()
    v.day.started = true
    if (!mails) (v.mail = null), (v.needs = v.needs.filter((n: { kind: string }) => n.kind !== 'mail'))
    await route.fulfill({ json: v })
  })
  await page.setViewportSize(sizes[0])
  await page.goto('/#/now')
}

test('mails waiting: the @ item sits in Needs you and the @ card in the lanes', async ({ page }) => {
  await openNow(page, true)
  await expect(atItem(page)).toBeVisible()
  await expect(atItem(page)).toContainText('to check')
  await expect(atItem(page)).toContainText('to send')
  await expect(atItem(page)).toContainText(/repl(y|ies)/)
  await expect(page.getByRole('article', { name: 'Lane @: internship' })).toContainText('send_mail.py --send')
  await shoot(page, '1-now-with-mails')
})

test('no mails waiting: no @ item, no @ card', async ({ page }) => {
  await openNow(page, false)
  await expect(page.getByRole('complementary', { name: 'Needs you' })).toBeVisible()
  await expect(atItem(page)).toHaveCount(0)
  await expect(page.getByRole('article', { name: 'Lane @: internship' })).toHaveCount(0)
  await shoot(page, '2-now-no-mails')
})

test('Enter on the @ item opens Mails on the folder that waits', async ({ page }) => {
  await openNow(page, true)
  await expect(atItem(page)).toBeVisible()
  await page.keyboard.press('@')
  await expect(status(page)).toContainText('to check')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/projects\/internship/)
  await expect(page.getByRole('region', { name: 'To check' })).toBeVisible()
  await expect(page.getByRole('tab', { name: /^Mails/ })).toHaveAttribute('aria-selected', 'true')
})

test('c copies the send command of the @ item; without picking it, c is lane C', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await openNow(page, true)
  await expect(atItem(page)).toBeVisible()
  await page.keyboard.press('c') // @ not picked: lane C, there is none here
  await expect(status(page)).toContainText('no lane C')
  await page.keyboard.press('@')
  await page.keyboard.press('c')
  await expect(status(page)).toContainText('copied')
  const text = await page.evaluate(() => navigator.clipboard.readText())
  expect(text).toMatch(/send_mail\.py --send .*outreach\/to-send\//)
  await shoot(page, '3-now-copied')
})

test('Tomorrow: the Internship card can be switched on and lists its check-replies step', async ({ page }) => {
  await page.setViewportSize(sizes[0])
  await page.clock.setFixedTime(new Date(new Date().setHours(12, 0, 0, 0)))
  await page.goto('/#/tomorrow')
  const card = page.getByRole('button', { name: /^Internship tomorrow/ })
  await expect(card).toBeEnabled()
  await expect(page.getByText(/Check replies \d{4}-\d{2}-\d{2}/).first()).toBeVisible()
  await card.click()
  await expect(card).toHaveAttribute('aria-pressed', 'true')
  await shoot(page, '4-tomorrow-internship')
})
