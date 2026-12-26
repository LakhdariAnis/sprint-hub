import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1708: accounts on the PC, keyboard only. The demo's logins are stand-ins in a home of its own.
test.describe.configure({ mode: 'serial' })

test.afterAll(async ({ request }) => void (await request.delete('/accounts/spare')))

const cards = (page: Page) => page.getByRole('region', { name: 'Claude accounts' })
const card = (page: Page, name: string) => cards(page).locator(`[data-account="${name}"]`)
const asks = (page: Page) => page.getByRole('alertdialog')

async function open(page: Page, hash: string) {
  await page.goto(`/${hash}`)
  await expect(page.locator(`main[data-shown="${hash}"]`)).toBeVisible()
}

// From the list up into the cards, then along them to `name`.
async function toCard(page: Page, name: string) {
  await expect(card(page, name)).toBeVisible()
  for (let i = 0; i < 60; i++) await page.keyboard.press('k')
  for (let i = 0; i < 8 && (await card(page, name).getAttribute('aria-current')) !== 'true'; i++) await page.keyboard.press('j')
  await expect(card(page, name)).toHaveAttribute('aria-current', 'true')
}

test('the cards: add, log in again, title and colour, take out refused and done', async ({ page }) => {
  await open(page, '#/usage')
  await expect(card(page, 'claude')).toContainText(/logged in.*5 h.*62 %.*week.*38 %.*projects:/s)
  await toCard(page, 'personal')
  await page.keyboard.press('x')
  await expect(asks(page)).toContainText('Take personal out?')
  await page.keyboard.press('y')
  await expect(page.locator('footer.keys')).toContainText('personal is in use')

  await page.keyboard.press('n')
  const form = page.getByRole('dialog', { name: 'Add a Claude account' })
  await expect(form.getByLabel('Name')).toBeFocused()
  await page.keyboard.type('spare')
  await page.keyboard.press('Enter')
  await expect(card(page, 'spare')).toContainText('logged in · pro', { timeout: 15_000 })

  await toCard(page, 'spare')
  await page.keyboard.press('l')
  await expect(page.locator('footer.keys')).toContainText('log in to spare')
  await page.keyboard.press('e')
  await expect(page.getByLabel('Title (empty')).toBeFocused()
  await page.keyboard.type('Spare one')
  await page.keyboard.press('Tab')
  await page.keyboard.press('g') // the colour: green
  await page.keyboard.press('Enter')
  await expect(card(page, 'spare')).toContainText('Spare one')

  await toCard(page, 'spare')
  await page.keyboard.press('Enter')
  await expect(page.locator('footer.keys')).toContainText('no project and no open chat')
  await page.keyboard.press('x')
  await page.keyboard.press('y')
  await expect(card(page, 'spare')).toHaveCount(0)

  await toCard(page, 'personal')
  await page.keyboard.press('Enter')
  await expect(asks(page).getByRole('option').first()).toContainText('project')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/(projects|chat)\//)
})

test('M moves a chat, a step and a row of Usage to another account', async ({ page, request }) => {
  const project = await sprintProject(request, 'mover', [{ id: '9911', title: 'Move me', tasks: 600 }])
  expect((await request.post('/steps/mover/9911/start')).status()).toBe(200)
  expect((await request.post('/steps/mover/9911/stop')).status()).toBe(200)
  const chat = (await (await request.post('/chats', { data: { project: 'mover', model: 'haiku', effort: 'low' } })).json()).id
  await request.post(`/chats/${chat}/message`, { data: { text: 'hello' } })

  await open(page, `#/chat/${chat}`)
  await expect(page.locator('.turn .cost')).toBeVisible()
  await page.keyboard.press('M')
  await expect(asks(page).getByRole('option')).toContainText([/claude.*5 h 38 % left/, /personal/, /backup/])
  await page.keyboard.press('j') // from the one it has, claude, to personal, which is full in the demo
  await page.keyboard.press('Enter')
  await expect(page.locator('footer.keys')).toContainText('personal is full')
  await page.keyboard.press('M')
  await page.keyboard.press('j')
  await page.keyboard.press('j')
  await page.keyboard.press('Enter')
  await expect(page.locator('main')).toContainText('Moving to backup')
  await expect.poll(() => page.url(), { timeout: 15_000 }).not.toContain(chat)
  await expect(page.locator('.turn .cost')).toBeVisible()
  const now = page.url().split('/').at(-1)!
  await expect.poll(async () => (await (await request.get(`/chats/${now}`)).json()).account).toBe('backup')

  await open(page, '#/steps/mover/9911')
  await page.keyboard.press('M')
  await page.keyboard.press('3') // backup
  await expect.poll(async () => (await project.step(request, '9911') as { account?: string }).account, { timeout: 15_000 }).toBe('backup')

  await request.post(`/chats/${now}/message`, { data: { text: 'again' } })
  await open(page, '#/usage')
  const rows = page.getByRole('tree', { name: 'Who takes it' }).getByRole('treeitem')
  const sel = rows.and(page.locator('.f'))
  await expect(rows.first()).toBeVisible()
  const folded = rows.filter({ hasText: /mover/ }).first()
  await expect(folded).toBeVisible()
  for (let i = 0; i < 30 && !(await sel.filter({ hasText: /mover/ }).count()); i++) await page.keyboard.press('j')
  if ((await folded.getAttribute('aria-expanded')) === 'false') await page.keyboard.press(' ')
  await page.keyboard.press('j')
  await page.keyboard.press('M')
  await page.keyboard.press('1') // claude
  await expect(page.locator('footer.keys')).toContainText(/Moving to claude|answering/)

  await request.post(`/chats/${now}/stop`)
  await project.cleanup()
})

test('a full account: one line says so, and M goes on with another', async ({ page, request }) => {
  const chat = (await (await request.post('/chats', { data: { project: 'notes', model: 'haiku', effort: 'low' } })).json()).id
  await request.post(`/chats/${chat}/message`, { data: { text: 'limit' } })
  await open(page, `#/chat/${chat}`)
  const line = page.getByRole('status').filter({ hasText: 'is full' })
  await expect(line).toContainText(/is full.*go on with claude|is full.*go on with backup/s)
  const next = (await (await request.get(`/chats/${chat}`)).json()).full.go_on[0]
  await page.keyboard.press('M')
  await expect(asks(page)).toContainText('Move to another account')
  const names = await asks(page).getByRole('option').locator('.c').allInnerTexts()
  await page.keyboard.press(String(names.indexOf(next) + 1))
  await expect.poll(() => page.url(), { timeout: 15_000 }).not.toContain(chat)
  await expect(line).toHaveCount(0)
  await request.post(`/chats/${page.url().split('/').at(-1)}/stop`)
})

test('a step under a full account says so too', async ({ page, request }) => {
  const project = await sprintProject(request, 'brim', [{ id: '9921', title: 'Fill it', tasks: 600 }])
  expect((await request.post('/steps/brim/9921/start')).status()).toBe(200)
  expect((await request.post('/steps/brim/9921/stop')).status()).toBe(200)
  expect((await request.patch('/projects/brim', { data: { account: 'personal' } })).status()).toBe(200)
  await open(page, '#/steps/brim/9921')
  await expect(page.getByRole('status').filter({ hasText: 'personal is full' })).toContainText('go on with claude')
  await project.cleanup()
})

test('a new chat has the pill account: that of its project, or another', async ({ page, request }) => {
  await open(page, '#/chat')
  const pill = page.getByRole('button', { name: /^account/ })
  await expect(pill).toContainText('claude')
  await page.keyboard.press('i')
  await page.keyboard.type('/project')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('listbox', { name: 'Options of /project' })).toContainText('notes')
  await page.keyboard.press('Escape')
  await page.locator('#msg').fill('')
  await page.keyboard.type('/account')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('listbox', { name: 'Options of /account' })).toContainText(/the default.*% left/s)
  await page.keyboard.press('3')
  await expect(pill).toContainText('backup')
  await page.keyboard.type('hello')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/chat\/.+/)
  const id = page.url().split('/').at(-1)!
  await expect.poll(async () => (await (await request.get(`/chats/${id}`)).json()).account).toBe('backup')
  await request.post(`/chats/${id}/stop`)
})

test('A on a project: what each account has left, chats stay or move along', async ({ page, request }) => {
  const project = await sprintProject(request, 'shift', [{ id: '9931', title: 'Shift it', tasks: 2 }])
  const chat = (await (await request.post('/chats', { data: { project: 'shift', model: 'haiku', effort: 'low' } })).json()).id
  await request.post(`/chats/${chat}/message`, { data: { text: 'hello' } })
  const account = async (of: string) => (await (await request.get(of)).json()).account
  await open(page, '#/projects/shift')
  await page.keyboard.press('A')
  await expect(asks(page)).toContainText('stay where they are')
  await expect(asks(page).getByRole('option').filter({ hasText: 'backup' })).toContainText('week')
  await page.keyboard.press('3') // backup
  await expect(asks(page)).toContainText('Move the open chat too?')
  await page.keyboard.press('n')
  expect(await account(`/chats/${chat}`)).toBe('claude')
  await expect.poll(async () => (await (await request.get('/projects')).json()).find((p: { id: string }) => p.id === 'shift').account).toBe('backup')

  await page.keyboard.press('A')
  await page.keyboard.press('1') // claude again: the chat is there already, no question
  await expect(asks(page)).toHaveCount(0)
  await expect(page.locator('footer.keys')).toContainText('use claude')
  await page.keyboard.press('A')
  await page.keyboard.press('3')
  await expect(asks(page)).toContainText('Move the open chat too?')
  await page.keyboard.press('y')
  await expect.poll(async () => account(`/chats/${chat}`), { timeout: 15_000 }).toBe('backup')
  await request.post(`/chats/${chat}/stop`)
  await project.cleanup()
})

test('a chat and a step in another account than their project wear its name; half width fits', async ({ page, request }) => {
  const project = await sprintProject(request, 'tags', [{ id: '9941', title: 'Tag it', tasks: 600 }])
  expect((await request.post('/steps/tags/9941/start')).status()).toBe(200)
  expect((await request.post('/steps/tags/9941/stop')).status()).toBe(200)
  const chat = (await (await request.post('/chats', { data: { project: 'tags', model: 'haiku', effort: 'low', account: 'backup' } })).json()).id
  await request.post(`/chats/${chat}/message`, { data: { text: 'tagged chat' } })
  await page.setViewportSize({ width: 960, height: 900 })
  await open(page, `#/chat/${chat}`)
  const tag = page.locator('main .acct')
  await expect(tag).toHaveText('backup')
  await expect(page.locator('nav .acct').first()).toBeVisible()

  await open(page, '#/projects/tags')
  await expect(tag).toHaveCount(0)
  await page.keyboard.press('A')
  await page.keyboard.press('3') // the project goes to backup: the step stays where its chat ran
  await page.keyboard.press('n')
  await open(page, '#/steps/tags/9941')
  await page.keyboard.press('M')
  await page.keyboard.press('1')
  await expect.poll(async () => ((await project.step(request, '9941')) as { account?: string }).account, { timeout: 15_000 }).toBe('claude')
  await expect(tag.filter({ hasText: 'claude' })).toBeVisible()

  for (const hash of ['#/usage', '#/steps/tags/9941', `#/chat/${chat}`, '#/chat']) {
    await open(page, hash)
    expect(await page.evaluate(() => [...document.querySelectorAll('main, .page, .accs')].filter((e) => e.scrollWidth > e.clientWidth + 1).length), hash).toBe(0)
  }
  await request.post(`/chats/${chat}/stop`)
  await project.cleanup()
})
