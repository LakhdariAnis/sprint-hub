import { expect, test } from '@playwright/test'

// Step 1707: the accounts are a list. The demo's logins are stand-ins in a home of its own.
test('an account that was added can be picked with A, and is not taken out while used', async ({ page, request }) => {
  const made = await request.post('/accounts', { data: { name: 'work' } })
  expect(made.status()).toBe(201)
  expect(await made.json()).toMatchObject({ account: 'work', folder: '~/.claude-work', login: false, problem: null, hooks: null })
  const row = async () => (await (await request.get('/accounts')).json()).accounts.find((a: { account: string }) => a.account === 'work')
  await expect.poll(async () => (await row()).login, { timeout: 15_000 }).toBe(true) // hubd saw it by itself
  expect(await row()).toMatchObject({ mail: 'work@example.org', plan: 'pro', chats: 0, projects: [] })

  await page.setViewportSize({ width: 1920, height: 900 })
  await page.goto('/#/projects/notes')
  await expect(page.locator('main[data-shown="#/projects/notes"]')).toBeVisible()
  await expect(page.locator('.ub .acc').filter({ hasText: 'work' })).toHaveCount(0) // the bar has only those in use
  await page.keyboard.press('A')
  const asks = page.getByRole('alertdialog')
  await expect(asks.getByRole('button')).toContainText(['claude', 'personal', 'backup', 'work'])
  await page.keyboard.press('Escape') // keeps the one it has
  await expect(asks).toHaveCount(0)
  await page.keyboard.press('A')
  await expect(asks).toBeVisible()
  const before = (await (await request.get('/projects')).json()).find((p: { id: string }) => p.id === 'notes').account
  await page.keyboard.press('4')
  await expect(page.locator('.chip').filter({ hasText: 'work' })).toBeVisible()
  await expect(page.locator('.ub .acc').filter({ hasText: 'work' })).toHaveCount(1)

  const no = await request.delete('/accounts/work')
  expect(no.status()).toBe(409)
  expect((await no.json()).detail).toBe('work is in use: project notes')
  expect((await request.patch('/projects/notes', { data: { account: before } })).status()).toBe(200)
  const out = await request.delete('/accounts/work')
  expect((await out.json()).text).toContain('~/.claude-work stays')
  await page.goto('/#/usage')
  await expect(page.getByRole('region', { name: 'Claude accounts' })).toContainText(/claude.*personal.*backup/s)
  await expect(page.getByRole('region', { name: 'Claude accounts' })).not.toContainText('work')
})
