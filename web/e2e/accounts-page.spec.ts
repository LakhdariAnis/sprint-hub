import { expect, test, type Page } from '@playwright/test'

// Step 1708: accounts on the PC, keyboard only. The demo's logins are stand-ins in a home of its own.
test.describe.configure({ mode: 'serial' })

test.afterAll(async ({ request }) => void (await request.delete('/accounts/spare')))

const cards = (page: Page) => page.getByRole('region', { name: 'Claude accounts' })
const card = (page: Page, name: string) => cards(page).locator(`[data-account="${name}"]`)
const asks = (page: Page) => page.getByRole('alertdialog')

async function open(page: Page, hash: string) {
  await page.goto(`/${hash}`)
  await expect(page.locator(`main[data-shown="${hash}"]`)).toBeVisible()
}

// From the list up into the cards, then along them to `name`.
async function toCard(page: Page, name: string) {
  await expect(card(page, name)).toBeVisible()
  for (let i = 0; i < 60; i++) await page.keyboard.press('k')
  for (let i = 0; i < 8 && (await card(page, name).getAttribute('aria-current')) !== 'true'; i++) await page.keyboard.press('j')
  await expect(card(page, name)).toHaveAttribute('aria-current', 'true')
}

test('the cards: add, log in again, title and colour, take out refused and done', async ({ page }) => {
  await open(page, '#/usage')
  await expect(card(page, 'claude')).toContainText(/logged in.*5 h.*62 %.*week.*38 %.*projects:/s)
  await toCard(page, 'personal')
  await page.keyboard.press('x')
  await expect(asks(page)).toContainText('Take personal out?')
  await page.keyboard.press('y')
  await expect(page.locator('footer.keys')).toContainText('personal is in use')

  await page.keyboard.press('n')
  const form = page.getByRole('dialog', { name: 'Add a Claude account' })
  await expect(form.getByLabel('Name')).toBeFocused()
  await page.keyboard.type('spare')
  await page.keyboard.press('Enter')
  await expect(card(page, 'spare')).toContainText('logged in · pro', { timeout: 15_000 })

  await toCard(page, 'spare')
  await page.keyboard.press('l')
  await expect(page.locator('footer.keys')).toContainText('log in to spare')
  await page.keyboard.press('e')
  await expect(page.getByLabel('Title (empty')).toBeFocused()
  await page.keyboard.type('Spare one')
  await page.keyboard.press('Tab')
  await page.keyboard.press('g') // the colour: green
  await page.keyboard.press('Enter')
  await expect(card(page, 'spare')).toContainText('Spare one')

  await toCard(page, 'spare')
  await page.keyboard.press('Enter')
  await expect(page.locator('footer.keys')).toContainText('no project and no open chat')
  await page.keyboard.press('x')
  await page.keyboard.press('y')
  await expect(card(page, 'spare')).toHaveCount(0)

  await toCard(page, 'personal')
  await page.keyboard.press('Enter')
  await expect(asks(page).getByRole('option').first()).toContainText('project')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/(projects|chat)\//)
})
