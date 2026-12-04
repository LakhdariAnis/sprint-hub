import { expect, test } from '@playwright/test'

// Step 813, smoke only (the full e2e is 814a): the demo's two projects are ahead of a bare remote, `notes` is `push: false`.
test('P opens Push: push one project after a confirm, the local-only one has no button', async ({ page }) => {
  await page.goto('/#/today')
  await expect(page.getByRole('button', { name: /2 projects not pushed · P/ })).toBeVisible()
  await page.keyboard.press('Shift+P')
  const panel = page.getByRole('dialog', { name: 'Push' })
  const demo = panel.locator('[data-project="demo"]')
  const notes = panel.locator('[data-project="notes"]')
  await expect(demo).toContainText('main → origin/main')
  await expect(demo).toContainText(/\d+ commits?/)
  await expect(notes).toContainText('local only')
  await expect(notes.getByRole('button', { name: /^Push/ })).toHaveCount(0)

  await demo.getByRole('button', { name: /main → origin\/main/ }).click()
  await expect(demo).toContainText('Add the changelog')

  await demo.getByRole('button', { name: /^Push/ }).click()
  await expect(panel.getByRole('alertdialog')).toContainText(/Push \d+ commits? of demo to origin\/main\?/)
  await page.keyboard.press('Escape') // cancels the question, the panel stays
  await expect(panel.getByRole('alertdialog')).toHaveCount(0)
  await expect(panel).toBeVisible()
  await expect(demo).not.toContainText('pushed ✔')

  await demo.getByRole('button', { name: /^Push/ }).click()
  await page.keyboard.press('y')
  await expect(demo).toContainText('pushed ✔')
  await expect(demo.getByRole('button', { name: /^Push/ })).toHaveCount(0)
  await expect(panel.getByRole('button', { name: /Push all/ })).toHaveCount(0)

  await page.keyboard.press('Escape')
  await expect(panel).toHaveCount(0)
  await expect(page.getByRole('button', { name: /1 project not pushed · P/ })).toBeVisible()
})

test('P works from another screen, ? lists it', async ({ page }) => {
  await page.goto('/#/projects')
  await page.keyboard.press('Shift+P')
  await expect(page.getByRole('dialog', { name: 'Push' })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' })).toContainText('Push panel')
})
