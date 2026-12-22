import { expect, test, type Page } from '@playwright/test'

// Step 1103: a chat opens with the box unfocused, so the page keys work; `i` types.
let opened: string[] = []
test.afterEach(async ({ request }) => {
  for (const id of opened.splice(0)) await request.post(`/chats/${id}/stop`)
})

const boxOf = (page: Page) => page.getByRole('textbox', { name: 'Message' })
// A sent chat, left in the sidebar's OPEN.
async function chat(page: Page, text: string) {
  await page.goto('/#/chat')
  await boxOf(page).fill(text)
  await boxOf(page).press('Enter')
  await expect(page).toHaveURL(/#\/chat\/[0-9a-f-]+$/)
  const id = page.url().split('/').pop()!
  opened.push(id)
  await expect(page.getByRole('link', { name: `Chat: ${text}` })).toBeVisible()
  return id
}

test('new and saved chats open unfocused; i types, Esc leaves; a filled-in text focuses at its end', async ({ page }) => {
  await page.goto('/#/chat')
  const box = boxOf(page)
  await expect(box).toBeVisible()
  await expect(box).not.toBeFocused()
  await page.keyboard.press('2')
  await expect(page).toHaveURL(/#\/now$/)
  await page.keyboard.press('1')
  await expect(page).toHaveURL(/#\/chat$/)
  await expect(box).toBeVisible()
  await page.keyboard.press('i')
  await expect(box).toBeFocused()
  await page.keyboard.type('2')
  await expect(box).toHaveValue('2')
  await box.press('Escape')
  await expect(box).not.toBeFocused()
  await page.keyboard.press('4')
  await expect(page).toHaveURL(/#\/projects$/)

  const tag = `saved ${Date.now()}`
  const id = await chat(page, tag)
  await page.goto('/#/now')
  await expect(page.getByRole('link', { name: `Chat: ${tag}` })).toBeVisible()
  await page.keyboard.press('7') // newest first: this chat
  await expect(page).toHaveURL(new RegExp(id))
  await expect(page.locator('.me', { hasText: tag })).toBeVisible()
  await expect(box).not.toBeFocused()
  await page.keyboard.press('4')
  await expect(page).toHaveURL(/#\/projects$/)

  // A search run fills the box.
  await page.goto('/#/projects/internship')
  const tab = page.getByRole('tab', { name: 'Search runs' })
  await expect(tab).toBeVisible()
  await page.keyboard.press('4')
  await expect(tab).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('r')
  await expect(box).toHaveValue(/^run internship search/)
  await expect(box).toBeFocused()
  expect(await box.evaluate((e: HTMLTextAreaElement) => e.selectionStart === e.value.length)).toBe(true)
})
