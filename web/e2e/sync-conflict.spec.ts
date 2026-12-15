import { rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

// Step 706: a Syncthing conflict copy in the vault shows on Now until it is deleted. No other spec writes one.
test('a conflict copy shows the Now warning with its name; deleting it clears the warning', async ({ page, request }) => {
  const vault = (await (await request.get('/health')).json()).vault
  const name = 'projects/demo/steps/103.sync-conflict-20261130-120000-E2ETEST.md'
  await page.goto('/#/now')
  await expect(page.getByRole('heading', { name: 'Now' })).toBeVisible()
  await expect(page.getByRole('button', { name: /sync conflict/ })).toHaveCount(0)
  await writeFile(join(vault, name), '---\nstep: 103\n---\n')
  try {
    const warning = page.getByRole('button', { name: '⚠ 1 sync conflict in the vault' })
    await expect(warning).toBeVisible()
    await warning.click()
    await expect(page.getByText(name)).toBeVisible()
  } finally {
    await rm(join(vault, name))
  }
  await expect(page.getByRole('button', { name: /sync conflict/ })).toHaveCount(0)
})
