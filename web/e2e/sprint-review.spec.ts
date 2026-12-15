import { expect, test } from '@playwright/test'

// Step 807, smoke only (the full e2e is 814a). The demo's `notes` sprint 2: 201-203 merged, 204 in conflict.
test('Review sprint opens from the Project page, the tabs show the diff, reports, conflict and decisions', async ({ page }) => {
  // The review queue page is gone (909): the sprint's review opens from its Project page, through the palette.
  await page.goto('/#/projects/notes')
  await page.getByRole('button', { name: /Sprint 2/ }).click()
  await page.keyboard.press('Control+k')
  await page.keyboard.type('Review sprint')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/projects\/notes\/sprints\/2\/review$/)

  // All: the conflict on top, the whole diff.
  await expect(page.getByText('Not in the sprint yet')).toBeVisible()
  await expect(page.getByText('merge conflict in index.md').first()).toBeVisible()
  await expect(page.locator('.diff .p', { hasText: 'read.py' }).first()).toBeVisible()
  await expect(page.getByRole('button', { name: 'Approve sprint' })).toBeDisabled()

  // Step 808: Request changes on All asks which step, then focuses that step's comment box.
  await page.keyboard.press('c')
  const ask = page.getByRole('dialog', { name: 'Request changes on which step?' })
  await expect(ask).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(ask).toHaveCount(0)
  await expect(page).toHaveURL(/sprints\/2\/review$/)
  await page.getByRole('button', { name: /^Request changes/ }).click()
  await ask.getByRole('button', { name: /202/ }).click()
  await expect(page.getByRole('tab', { name: /202/ })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('textbox', { name: 'Review comment' })).toBeFocused()
  await expect(page.getByRole('checkbox', { name: 'Start from the whole sprint' })).not.toBeChecked()
  await page.keyboard.press('Escape')
  await page.getByRole('tab', { name: 'All' }).click()

  // l: step 201, with its report, checklist and own diff.
  await page.keyboard.press('l')
  await expect(page.getByRole('tab', { name: /201/ })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByText('Built: `read.py`').or(page.getByText('Built:')).first()).toBeVisible()
  await expect(page.getByText('Write read.py')).toBeVisible()
  await expect(page.locator('.diff .p', { hasText: 'read.py' }).first()).toBeVisible()

  // 202 has a decisions file.
  await page.keyboard.press('l')
  await expect(page.getByText('Split on')).toBeVisible()

  // 204: the conflict and the STOPPED line.
  await page.getByRole('tab', { name: /204/ }).click()
  await expect(page.getByRole('status').filter({ hasText: 'merge conflict in index.md' })).toBeVisible()
  await expect(page.getByText('STOPPED: merge conflict in index.md').first()).toBeVisible()
})

test('Review sprint is in the palette of a Project page', async ({ page }) => {
  await page.goto('/#/projects/notes')
  await page.getByRole('button', { name: 'Sprint 2' }).click()
  await expect(page.getByRole('button', { name: 'Sprint 2' })).toHaveAttribute('aria-pressed', 'true') // the palette acts on the cursor
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill('review sprint')
  await expect(page.getByRole('option', { selected: true })).toContainText('Review sprint') // the entries load after the box opens
  // Read and Enter in one go, as in palette.spec: step events (other specs) reorder the list at any time.
  const picked = await page.evaluate(() => {
    const label = document.querySelector('[role=option][aria-selected=true]')!.textContent!
    document.activeElement!.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }))
    return label
  })
  expect(picked).toContain('Review sprint')
  await expect(page).toHaveURL(/sprints\/2\/review$/)
})
