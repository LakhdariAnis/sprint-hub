import { expect, test } from '@playwright/test'

// Step 1706: a chat goes on in another Claude account. It gets a new id; the open page follows, and an old address still opens it.
test('an open chat stays open when it moves, and its old address opens it', async ({ page, request }) => {
  await page.goto('/#/chat')
  const box = page.getByRole('textbox', { name: 'Message' })
  await box.fill('the word is kiwi')
  await box.press('Enter')
  await expect(page.getByText('The folder has one file.')).toBeVisible()
  await expect(page).toHaveURL(/#\/chat\/[0-9a-f-]+$/)
  const old = page.url()
  const id = old.split('/').pop()!
  // Full in the demo: refused, with the reason.
  const no = await request.post(`/chats/${id}/move`, { data: { account: 'personal' } })
  expect(no.status()).toBe(409)
  expect((await no.json()).detail).toContain('personal')
  const answer = await request.post(`/chats/${id}/move`, { data: { account: 'backup' } })
  expect(answer.status()).toBe(202)
  await expect(page).not.toHaveURL(old)
  await expect(page.getByText('the word is kiwi').last()).toBeVisible()
  const now = page.url().split('/').pop()!
  expect((await (await request.get(`/chats/${now}`)).json()).account).toBe('backup')

  // A message after it: in the same chat, with the first one above it.
  await box.fill('which word?')
  await box.press('Enter')
  await expect(page.getByText('The folder has one file.')).toHaveCount(2)
  await expect(page.getByText('This chat moved')).toHaveCount(0)

  await page.goto('/#/projects')
  await page.goto(old)
  await expect(page).toHaveURL(new RegExp(`${now}$`))
  await expect(page.getByText('which word?')).toBeVisible()
  await request.post(`/chats/${now}/stop`)
})
