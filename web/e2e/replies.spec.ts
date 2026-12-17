import { expect, test } from '@playwright/test'

// Step 1009: the Replies folder of the Mails tab, in demo mode (the fixture's replies file: Nordlab sent → rejected, Formwerk sent → processing). Serial: y and n write the demo copy.
test.describe.configure({ mode: 'serial' })
type P = import('@playwright/test').Page
const shots = '../sprint/shots/1009'
const sizes = [{ width: 1440, height: 900 }, { width: 743, height: 730 }]
const toast = (page: P) => page.locator('.nt')
const shoot = async (page: P, name: string) => {
  for (const s of sizes) (await page.setViewportSize(s), await page.waitForTimeout(400), await page.screenshot({ path: `${shots}/${name}-${s.width}.png` }))
  await page.setViewportSize(sizes[0])
}
const tab = (page: P, name: string) => page.getByRole('tab', { name: new RegExp(`^${name}`) })
const list = (page: P) => page.getByRole('region', { name: 'Replies' })
const reading = (page: P) => page.getByRole('region', { name: 'Mail' })

async function openReplies(page: P) {
  await page.setViewportSize(sizes[0])
  await page.goto('/#/projects/internship')
  await expect(tab(page, 'Mails')).toHaveAttribute('aria-selected', 'true')
  for (let i = 0; i < 3; i++) await page.keyboard.press('l')
  await expect(list(page)).toBeVisible()
}

test('a card per suggestion, a broken file shows its error line', async ({ page, request }) => {
  await openReplies(page)
  await expect(list(page).locator('.lr').first()).toContainText('Nordlab')
  await expect(list(page).locator('.lr').first()).toContainText('k.meyer@nordlab.example')
  await expect(list(page).locator('.lr').first()).toContainText('2026-12-14')
  await expect(list(page).locator('.lr').first()).toContainText('No free internship for 2027')
  await expect(list(page).locator('.lr').first()).toContainText('sent → rejected')
  await expect(reading(page)).toContainText('Nothing changes until you confirm')
  await expect(page.locator('.kl, footer, body').last()).toContainText('skip')
  await shoot(page, '1-replies')
})

test('a broken replies file shows its file, line and error in the folder', async ({ page }) => {
  await page.route('**/internship/replies', async (route) => {
    const got = await (await route.fetch()).json()
    await route.fulfill({ json: { ...got, errors: [{ file: '2026-12-16.md', line: 7, error: 'suggest: `status <old> → <new>`' }] } })
  })
  await openReplies(page)
  await expect(list(page).getByRole('alert')).toContainText('replies/2026-12-16.md:7')
  await expect(list(page).getByRole('alert')).toContainText('suggest: `status <old> → <new>`')
  await expect(list(page).locator('.lr')).toHaveCount(3)
  await shoot(page, '4-error-line')
})

test('y confirms, n skips, done cards fade to Done today, Leads shows the new status', async ({ page }) => {
  await openReplies(page)
  await page.keyboard.press('j') // Formwerk
  await expect(reading(page)).toContainText('Formwerk Institute')
  await page.keyboard.press('y')
  await expect(toast(page)).toContainText('Formwerk Institute: status sent → processing, confirmed')
  await expect(list(page).getByText('Done today')).toBeVisible()
  await expect(list(page).locator('.lr.dn')).toContainText('confirmed')
  await expect(page.getByRole('button', { name: /^Replies, 2$/ })).toBeVisible()
  await page.keyboard.press('k') // Nordlab, the only open card
  await expect(reading(page)).toContainText('Nordlab')
  await page.keyboard.press('n')
  await expect(toast(page)).toContainText('Nordlab: suggestion skipped')
  await expect(list(page).locator('.lr.dn')).toHaveCount(2)
  await expect(page.getByRole('button', { name: /^Replies, 1$/ })).toBeVisible()
  await shoot(page, '2-done-today')

  // A done card cannot be answered again.
  await page.keyboard.press('j') // the saved mail is first now, then Nordlab (done)
  await expect(reading(page)).toContainText('Nordlab')
  await page.keyboard.press('y')
  await expect(toast(page)).toContainText('already')

  // enter on a done card opens its tracker row: Leads, Formwerk selected, status processing.
  await page.keyboard.press('Enter')
  await expect(tab(page, 'Leads')).toHaveAttribute('aria-selected', 'true')
  await expect(page.locator('.trk .lr.f')).toContainText('Nordlab')
  await expect(page.locator('.trk .lr.f')).toContainText('sent') // skipped: unchanged
  await page.keyboard.press('1')
  for (let i = 0; i < 3; i++) await page.keyboard.press('l')
  // Each key waits for the one before: a j pressed while the list loads is lost.
  await expect(list(page)).toBeVisible()
  await expect(reading(page)).toContainText('replies/sensorwerk.md')
  await page.keyboard.press('j')
  await expect(reading(page)).toContainText('Nordlab')
  await page.keyboard.press('j')
  await expect(reading(page)).toContainText('Formwerk')
  await page.keyboard.press('Enter')
  await expect(tab(page, 'Leads')).toHaveAttribute('aria-selected', 'true')
  await expect(page.locator('.trk .lr.f')).toContainText('Formwerk Institute')
  await expect(page.locator('.trk .lr.f')).toContainText('processing')
  await shoot(page, '3-leads')
})

test('n is New chat outside Replies', async ({ page }) => {
  await page.goto('/#/projects/internship')
  await expect(tab(page, 'Mails')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('n')
  await expect(page).toHaveURL(/#\/chat/)
})
