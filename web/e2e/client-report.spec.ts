import { expect, test } from '@playwright/test'

// Step 811b, smoke only (the full e2e is 814a). The demo's `notes` has `client:`, `demo` has none.
test('write the report with FakeChat, edit it, save: the vault file changes', async ({ page, request }) => {
  await page.goto('/#/projects/notes/sprints/2/review')
  await page.getByRole('tab', { name: 'Report' }).click()
  await page.getByRole('button', { name: 'Write report' }).click()
  await page.getByRole('alertdialog').getByRole('button', { name: 'Write report' }).click()
  await expect(page.getByText('Notes in order.', { exact: true })).toBeVisible({ timeout: 20_000 })

  await page.keyboard.press('E')
  const box = page.getByRole('textbox', { name: 'Report text' })
  await expect(box).toBeFocused()
  await box.fill('# Demo client: sprint 2\n\nEdited by Anis.')
  await page.keyboard.press('Control+s')
  await expect(page.getByText('Edited by Anis.')).toBeVisible()
  const got = await (await request.get('/projects/notes/sprints/2/report')).json()
  expect(got.text).toContain('Edited by Anis.')
  expect(got.edited).toBe(true)

  // Esc cancels an edit
  await page.keyboard.press('E')
  await page.getByRole('textbox', { name: 'Report text' }).fill('nope')
  await page.keyboard.press('Escape')
  await expect(page.getByText('Edited by Anis.')).toBeVisible()
  await expect(page).toHaveURL(/sprints\/2\/review$/)

  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' }).getByText('edit the client report')).toBeVisible()
})

test('a project without client: has no Report tab', async ({ page }) => {
  await page.goto('/#/projects/demo')
  await expect(page.getByRole('tab', { name: /Steps/ })).toBeVisible()
  const r = await page.request.get('/projects/demo/sprints/2/report')
  expect(r.status()).toBe(409)
})
