import { expect, test } from '@playwright/test'

// Step 1006: the Applications and Leads tabs of the Internship project, in demo mode (the fixture's tracker). Serial: the edits stay in the demo copy.
test.describe.configure({ mode: 'serial' })
type P = import('@playwright/test').Page
const shots = '../sprint/shots/1006'
const sizes = [{ width: 1440, height: 900 }, { width: 743, height: 730 }]
const toast = (page: P) => page.locator('.nt')
const shoot = async (page: P, name: string) => {
  for (const s of sizes) (await page.setViewportSize(s), await page.waitForTimeout(150), await page.screenshot({ path: `${shots}/${name}-${s.width}.png` }))
  await page.setViewportSize(sizes[0])
}
const tab = (page: P, name: string) => page.getByRole('tab', { name: new RegExp(`^${name}`) })
const rowOf = (page: P, company: string) => page.getByRole('button', { name: new RegExp(`^${company}, `) })

test('Applications: by deadline, none last; closed rows behind h; o opens the link; enter shows the notes', async ({ page }) => {
  // No real navigation (no network in the test): the page's window.open only records the address.
  await page.addInitScript(() => Object.assign(window, { opened: [] as string[], open: (u: string) => (window as unknown as { opened: string[] }).opened.push(u) && null }))
  await page.setViewportSize(sizes[0])
  await page.goto('/#/projects/internship')
  await expect(tab(page, 'Mails')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('2')
  await expect(tab(page, 'Applications')).toHaveAttribute('aria-selected', 'true')
  const list = page.getByRole('region', { name: 'Forms and portals' })
  // Rows with a deadline first, soonest first (Formwerk 2026-12-31, Portal 2027-01-31), then the ones without. TinyEdge has an email: a mail, not a form.
  await expect(list.locator('.lr').first()).toContainText('Formwerk Institute')
  const co = await list.locator('.lr .co b').allTextContents()
  expect(co.slice(0, 2)).toEqual(['Formwerk Institute', 'Portal Systems'])
  expect(co).not.toContain('Dropped Co')
  expect(co).not.toContain('Closed GmbH')
  expect(co).not.toContain('TinyEdge GmbH')
  await expect(list.locator('.lr').nth(2)).toContainText('no deadline')
  await shoot(page, '1-applications')

  // j k move; o opens the link in a new tab.
  await page.keyboard.press('j')
  await expect(list.locator('.lr.f')).toContainText('Portal Systems')
  await page.keyboard.press('o')
  expect(await page.evaluate(() => (window as unknown as { opened: string[] }).opened)).toEqual(['https://portal-systems.example/apply'])
  await expect(toast(page)).toContainText('opened portal-systems.example/apply')

  // Enter: the row with its notes; Enter again (or Esc) closes it, Esc closes before it leaves.
  await page.keyboard.press('Enter')
  const row = page.getByRole('region', { name: 'Row' })
  await expect(row).toContainText('asks for a cover letter')
  await shoot(page, '2-application-detail')
  await page.keyboard.press('Escape')
  await expect(row).toHaveCount(0)
  await expect(page).toHaveURL(/projects\/internship/)

  // h shows the dropped, rejected and closed rows too; h again hides them.
  await page.keyboard.press('h')
  await expect(rowOf(page, 'Closed GmbH')).toBeVisible()
  await expect(rowOf(page, 'Dropped Co')).toBeVisible()
  await shoot(page, '3-applications-all')
  await page.keyboard.press('h')
  await expect(rowOf(page, 'Closed GmbH')).toHaveCount(0)
})

test('Leads: the grid, ? column, cell filter; chance, status and follow-up by keyboard change the CSV', async ({ page, request }) => {
  await page.setViewportSize(sizes[0])
  await page.goto('/#/projects/internship')
  await expect(tab(page, 'Mails')).toBeVisible()
  await page.keyboard.press('3')
  await expect(tab(page, 'Leads')).toHaveAttribute('aria-selected', 'true')
  const list = page.getByRole('region', { name: 'Leads', exact: true })
  const cellOf = (fit: number, chance: string) => page.getByRole('button', { name: new RegExp(`^fit ${fit}, chance ${chance}, \\d+$`) })
  // Best first: fit 5 before 4; no closed rows; the empty chance is its own column "?".
  await expect(list.locator('.lr').first()).toContainText('Acme Robotics')
  await expect(rowOf(page, 'Rejecting AG')).toHaveCount(0)
  await expect(cellOf(3, '\\?')).toHaveAttribute('aria-label', 'fit 3, chance ?, 1') // North Robotics
  await shoot(page, '4-leads')

  // Enter filters the list to the cell of the selected lead; Enter shows all again.
  await page.keyboard.press('Enter')
  await expect(list.locator('.lr')).toHaveCount(1)
  await page.keyboard.press('Enter')
  await expect(list.locator('.lr')).not.toHaveCount(1)

  // North Robotics: no chance yet. → sets medium, then s picks a status, f the follow-up date.
  await rowOf(page, 'North Robotics').click()
  await expect(list.locator('.lr.f')).toContainText('North Robotics')
  // A slow read (1117): the toast comes with the new row, so the next key never works from the old one.
  await page.route('**/internship/tracker', async (r) => (await new Promise((ok) => setTimeout(ok, 400)), await r.continue()))
  await page.keyboard.press('ArrowRight')
  await expect(toast(page)).toContainText('North Robotics: chance → medium')
  await expect(cellOf(3, 'medium')).toHaveAttribute('aria-label', /, 2$/)
  await page.keyboard.press('ArrowRight')
  await expect(toast(page)).toContainText('chance → low-med')
  await page.keyboard.press('ArrowLeft')
  await expect(toast(page)).toContainText('chance → medium')
  await expect(list.locator('.lr.f')).toContainText('North Robotics') // the row stays selected when it moves
  await page.unroute('**/internship/tracker')

  await page.keyboard.press('s')
  const menu = page.getByRole('listbox')
  await expect(menu).toBeVisible()
  await shoot(page, '5-status-menu')
  await page.keyboard.press('Escape') // Esc closes the menu, not the page
  await expect(menu).toHaveCount(0)
  await expect(page).toHaveURL(/projects\/internship/)
  await page.keyboard.press('s')
  await menu.getByRole('option').filter({ hasText: /^new/ }).click()
  await expect(toast(page)).toContainText('North Robotics: status → new')

  await page.keyboard.press('f')
  const date = page.getByLabel('Follow-up date')
  await expect(date).toBeFocused()
  await date.fill('2027-02-03x')
  await page.keyboard.press('Enter')
  await expect(toast(page)).toContainText('YYYY-MM-DD')
  await date.fill('2027-02-03')
  await page.keyboard.press('Enter')
  await expect(toast(page)).toContainText('follow-up 2027-02-03')
  await shoot(page, '6-leads-edited')

  // The demo copy of tracker.csv has all three changes.
  const t = await (await request.get('/internship/tracker')).json()
  const north = t.rows.find((r: { cells: Record<string, string> }) => r.cells.company === 'North Robotics').cells
  expect({ chance: north.chance, status: north.status, follow: north.follow_up_date }).toEqual({ chance: 'medium', status: 'new', follow: '2027-02-03' })
})

test('h on Leads shows closed rows; the cell can be clicked; end of the scale', async ({ page }) => {
  await page.goto('/#/projects/internship')
  await expect(tab(page, 'Mails')).toBeVisible()
  await page.keyboard.press('3')
  await page.keyboard.press('h')
  await expect(rowOf(page, 'Rejecting AG')).toBeVisible()
  await shoot(page, '7-leads-all')
  await page.keyboard.press('h')
  await expect(rowOf(page, 'Rejecting AG')).toHaveCount(0)
  await page.getByRole('button', { name: /^fit 5, chance good, / }).click()
  await expect(page.getByRole('region', { name: 'Leads', exact: true }).locator('.lr')).toHaveCount(1)
  await page.keyboard.press('ArrowLeft') // Acme is good already
  await expect(toast(page)).toContainText('chance stays good')
})

test('Help, the palette and the status line know the keys of each tab', async ({ page }) => {
  await page.goto('/#/projects/internship')
  await expect(tab(page, 'Mails')).toBeVisible()
  await page.keyboard.press('2')
  await expect(page.getByText('open form')).toBeVisible()
  await page.keyboard.press('3')
  await expect(page.getByText('filter cell')).toBeVisible()
  await shoot(page, '8-status-line-leads')
  await page.keyboard.press('?')
  await expect(page.getByText('Applications (forms and portals by deadline)')).toBeVisible()
  await expect(page.getByText('picks the status from those the file uses').or(page.getByText('picks the status'))).toBeVisible()
  await page.keyboard.press('Escape')
  // The palette switches the tab.
  await page.keyboard.press('Control+k')
  await page.keyboard.type('applications tab')
  await page.keyboard.press('Enter')
  await expect(tab(page, 'Applications')).toHaveAttribute('aria-selected', 'true')
})
