import { expect, test, type Page } from '@playwright/test'

// Step 1611c: a chat in any folder of the PC, with the keyboard alone. hubd --demo has a home of its own.
let opened: Promise<string>[] = []
test.beforeEach(({ page }) => {
  opened = []
  page.on('response', (r) => {
    if (r.request().method() === 'POST' && new URL(r.url()).pathname === '/chats' && r.ok()) opened.push(r.json().then((b) => b.id))
  })
})
test.afterEach(async ({ request }) => {
  for (const id of await Promise.all(opened)) await request.post(`/chats/${id}/stop`)
})

// `/project` › its last option, `folder…`.
async function folderMenu(page: Page) {
  await page.goto('/#/chat')
  await page.keyboard.press('i')
  await page.keyboard.type('/pro')
  await page.keyboard.press('Enter')
  for (let n = 0; n < 12; n++) await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  const field = page.getByRole('textbox', { name: 'Folder' })
  await expect(field).toBeFocused()
  return field
}

test('type half a path, Tab, Enter, send: the chat runs in that folder', async ({ page }) => {
  const field = await folderMenu(page)
  const rows = page.getByRole('listbox', { name: 'Folders' }).getByRole('option')

  await page.keyboard.type('~/Wo')
  await expect(rows).toHaveText(['~/Work'])
  await page.keyboard.press('Tab')
  await expect(field).toHaveValue('~/Work/')
  await expect(rows).toHaveText(['~/Work/website', '~/Work/wordlist'])
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('ArrowDown')
  await expect(page.getByRole('option', { name: '~/Work/wordlist' })).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.type('web')
  await expect(rows).toHaveText(['~/Work/website'])
  await page.keyboard.press('Tab')
  await expect(field).toHaveValue('~/Work/website/')
  await page.keyboard.press('Enter')

  const pill = page.locator('.pill', { hasText: 'folder' })
  await expect(pill).toContainText('website')
  await expect(pill).toHaveAttribute('title', /\/Work\/website$/)
  const box = page.getByRole('textbox', { name: 'Message' })
  await expect(box).toBeFocused()
  await page.keyboard.type('list the files')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/chat\/[0-9a-f-]+$/)
  await expect(page.locator('.ai').first()).not.toBeEmpty()

  const line = page.locator('.meta')
  await expect(line).toContainText('website')
  await expect(line).toHaveAttribute('title', /\/Work\/website$/)
  const id = page.url().split('/').pop()!
  const side = page.getByRole('navigation', { name: 'Tabs' }).locator(`a[href="#/chat/${id}"] .fo`)
  await expect(side).toHaveText('website')
  await expect(side).toHaveAttribute('title', /\/Work\/website$/)

  // A reload reads the folder back from hubd; the next new chat offers it under the empty field.
  await page.reload()
  await expect(page.locator('.meta')).toContainText('website')
  await folderMenu(page)
  await expect(page.getByRole('option', { name: '~/Work/website' })).toBeVisible()
})

test('a folder that no chat runs in says why; Esc goes back to the projects', async ({ page }) => {
  const field = await folderMenu(page)
  await page.keyboard.type('~/.ssh')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('alert')).toContainText('it holds keys or settings')
  await expect(field).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(field).toBeHidden()
  await expect(page.getByRole('listbox', { name: 'Options of /project' })).toBeVisible()
  await expect(page.getByRole('textbox', { name: 'Message' })).toBeFocused()
})
