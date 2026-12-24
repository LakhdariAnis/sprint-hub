import { expect, test, type Page } from '@playwright/test'

// Step 1103: a chat opens with the box unfocused, so the page keys work; `i` types.
let opened: string[] = []
test.afterEach(async ({ request }) => {
  for (const id of opened.splice(0)) await request.post(`/chats/${id}/stop`)
})

const boxOf = (page: Page) => page.getByRole('textbox', { name: 'Message' })
// A sent chat, left in the sidebar's OPEN.
async function chat(page: Page, text: string, project?: string) {
  await page.goto('/#/chat')
  if (project) {
    await page.locator('.pill', { hasText: 'project' }).click()
    await page.getByRole('listbox', { name: 'Options of /project' }).getByRole('option', { name: new RegExp(project) }).click()
  }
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
  await expect(box).toHaveAttribute('placeholder', 'i to type')
  await page.keyboard.press('2')
  await expect(page).toHaveURL(/#\/now$/)
  await page.keyboard.press('1')
  await expect(page).toHaveURL(/#\/chat$/)
  await expect(box).toBeVisible()
  await page.keyboard.press('i')
  await expect(box).toBeFocused()
  await expect(box).toHaveAttribute('placeholder', 'Message Claude…')
  await page.keyboard.type('2')
  await expect(box).toHaveValue('2')
  await box.press('Escape')
  await expect(box).not.toBeFocused()
  await page.keyboard.press('4')
  await expect(page).toHaveURL(/#\/projects$/)

  const tag = `saved ${Date.now()}`
  const id = await chat(page, tag)
  // Only this chat in OPEN: specs running beside this one add theirs.
  await page.route('**/chats', async (r) => (r.request().method() === 'GET' ? r.fulfill({ json: ((await (await r.fetch()).json()) as { id: string }[]).filter((c) => c.id === id) }) : r.continue()))
  await page.goto('/#/now')
  await page.reload()
  await expect(page.getByRole('link', { name: `Chat: ${tag}` })).toBeVisible()
  await page.keyboard.press('7') // newest first: this chat
  await expect(page).toHaveURL(new RegExp(id))
  await expect(page.locator('.me', { hasText: tag })).toBeVisible()
  await expect(box).not.toBeFocused()
  await page.keyboard.press('4')
  await expect(page).toHaveURL(/#\/projects$/)

  // The search check fills the box.
  await page.goto('/#/projects/internship')
  const tab = page.getByRole('tab', { name: 'Search runs' })
  await expect(tab).toBeVisible()
  await page.keyboard.press('4')
  await expect(tab).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('c')
  await expect(box).toHaveValue(/^Check these search results/)
  await expect(box).toBeFocused()
  expect(await box.evaluate((e: HTMLTextAreaElement) => e.selectionStart === e.value.length)).toBe(true)
})

test('send, a card answer and Stop keep the focus only where it was', async ({ page }) => {
  await chat(page, `focus ${Date.now()}`, 'demo') // a chat with no project never runs commands
  const box = boxOf(page)
  await expect(box).toBeFocused() // sent from the box

  const ask = async () => {
    await box.fill('run rm -rf build')
    await box.press('Enter')
    await expect(page.getByRole('button', { name: 'Deny', exact: true })).toBeVisible()
  }
  const cards = page.getByRole('group', { name: 'Permission: Bash' })
  await ask()
  await page.getByRole('button', { name: 'Deny', exact: true }).click() // the box had the focus
  await expect(cards.last()).toContainText('Denied')
  await expect(box).toBeFocused()

  await ask()
  await box.blur()
  await page.keyboard.press('d') // it had not
  await expect(cards.last()).toContainText('Denied')
  await expect(box).not.toBeFocused()

  await box.focus()
  await ask()
  await box.blur()
  await page.getByRole('button', { name: 'Stop (Esc Esc)' }).click()
  await expect(page.getByRole('status').filter({ hasText: /^stopped by you$/ })).toBeVisible()
  await expect(box).not.toBeFocused()
})

// A real key press never reaches the browser here: Playwright hands it to the page.
test('Ctrl+W closes chats and steps one by one and ends on Now; unsent text asks; a run goes on', async ({ page, request }) => {
  // OPEN holds this test's two chats only.
  const mine: string[] = []
  await page.route('**/chats', async (r) => (r.request().method() === 'GET' ? r.fulfill({ json: ((await (await r.fetch()).json()) as { id: string }[]).filter((c) => mine.includes(c.id)) }) : r.continue()))
  const tag = Date.now()
  const box = boxOf(page)
  const nav = page.locator('nav.sb')
  for (const name of [`one ${tag}`, `two ${tag}`]) {
    await page.goto('/#/chat')
    await boxOf(page).fill(name)
    await boxOf(page).press('Enter')
    await expect(page).toHaveURL(/#\/chat\/[0-9a-f-]+$/)
    mine.push(page.url().split('/').pop()!)
    opened.push(mine.at(-1)!)
  }
  await page.reload()
  await expect(nav.getByRole('link', { name: `Chat: two ${tag}` })).toBeVisible()
  await page.evaluate(() => (location.hash = '#/steps/demo/201'))
  await expect(nav.getByRole('link', { name: 'demo 201' })).toBeVisible()

  // The step is the newest row: the chat below it comes next.
  await page.keyboard.press('Control+w')
  await expect(page).toHaveURL(new RegExp(mine[1]))
  await expect(nav.getByRole('link', { name: 'demo 201' })).toBeHidden()

  // From the box with text in it: the popup asks; n keeps everything.
  await expect(page.locator('.me', { hasText: `two ${tag}` })).toBeVisible()
  await box.focus()
  await box.fill('half a thought')
  await box.press('Control+w')
  const popup = page.getByRole('alertdialog', { name: 'Close this chat?' })
  await expect(popup).toBeVisible()
  await page.keyboard.press('n')
  await expect(popup).toBeHidden()
  await expect(box).toHaveValue('half a thought')
  await box.press('Control+w')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(mine[0]))
  await expect(box).toHaveValue('')
  await expect(box).not.toBeFocused()

  await expect(page.locator('.me', { hasText: `one ${tag}` })).toBeVisible()
  await page.keyboard.press('Control+w')
  await expect(page).toHaveURL(/#\/now$/)
  await expect(nav.getByRole('link', { name: new RegExp(`${tag}`) })).toHaveCount(0)
  const listed = ((await (await request.get('/chats')).json()) as { id: string; open: boolean }[]).filter((c) => mine.includes(c.id))
  expect(listed.map((c) => c.open)).toEqual([false, false]) // closed, still in the vault

  // Elsewhere the key is the browser's.
  const kept = await page.evaluate(() => !dispatchEvent(new KeyboardEvent('keydown', { key: 'w', ctrlKey: true, cancelable: true })))
  expect(kept).toBe(false)
})

test('Ctrl+W on a running step leaves its run going', async ({ page, request }) => {
  const state = async () => (await (await request.get('/projects/demo/steps/202')).json()).state as string
  await page.goto('/#/steps/demo/202')
  await expect(page.getByRole('heading').first()).toBeVisible()
  if ((await state()) === 'todo') await page.keyboard.press('s')
  await expect.poll(state).not.toBe('todo')
  const before = await state()
  await page.keyboard.press('Control+w')
  await expect(page).not.toHaveURL(/steps\/demo\/202/)
  expect([before, 'done']).toContain(await state()) // the run goes on by itself
})
