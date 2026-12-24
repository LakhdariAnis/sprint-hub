import { expect, test, type Page } from '@playwright/test'

// Step 1011a: the whole internship flow in demo mode, by keyboard: a draft goes checked → copied → sent, a reply is
// confirmed into Leads, a chance moves, a search run starts, and the @ item on Now shows and clears. It resets the
// demo's internship folder first, so it runs in the day-plan project (one at a time, after the other mail specs).
test.use({ permissions: ['clipboard-read', 'clipboard-write'] })
const shots = '../sprint/shots/1011a'
const sizes = [{ width: 1440, height: 900 }, { width: 743, height: 730 }]
const toast = (page: Page) => page.locator('.nt')
const shoot = async (page: Page, name: string) => {
  for (const s of sizes) (await page.setViewportSize(s), await page.waitForTimeout(400), await page.screenshot({ path: `${shots}/${name}-${s.width}.png` }))
  await page.setViewportSize(sizes[0])
}
const tab = (page: Page, name: string) => page.getByRole('tab', { name: new RegExp(`^${name}`) })
const folder = (page: Page, name: string, n: number) => page.getByRole('button', { name: `${name}, ${n}`, exact: true })
const reading = (page: Page) => page.getByRole('region', { name: 'Mail' })
// A changed item leaves (inert, fading) while its new text comes in: only the live one counts.
const atItem = (page: Page) => page.getByRole('group', { name: /^internship mails/ }).and(page.locator(':not([inert])'))

// hubd keeps 3 chat processes at most: the test stops the chat `c` opens.
let opened: Promise<string>[] = []
test.beforeEach(async ({ page, request }) => {
  expect((await request.post('/demo/internship/reset')).ok()).toBe(true)
  opened = []
  page.on('response', (r) => {
    if (r.request().method() === 'POST' && new URL(r.url()).pathname === '/chats' && r.ok()) opened.push(r.json().then((b) => b.id))
  })
})
test.afterEach(async ({ page, request }) => {
  await page.unrouteAll({ behavior: 'ignoreErrors' }) // a /now refetch still in flight is no failure
  for (const id of await Promise.all(opened)) await request.post(`/chats/${id}/stop`)
})

test('a draft to sent, a reply into Leads, a chance, a search run, the @ item on Now', async ({ page, request }) => {
  test.setTimeout(120_000)
  await page.setViewportSize(sizes[0])
  await page.goto('/#/projects/internship')
  await expect(tab(page, 'Mails')).toHaveAttribute('aria-selected', 'true')
  // The fixture: 3 to check, 2 to send.
  await expect(folder(page, 'To check', 3)).toBeVisible()
  await expect(folder(page, 'To send', 2)).toBeVisible()
  await expect(reading(page)).toContainText('jobs@acme-robotics.example')

  // y: the draft moves to To send, and the tracker row follows (drafted → planned).
  await page.keyboard.press('y')
  await expect(toast(page)).toContainText('Acme Robotics: moved to to-send/, tracker drafted → planned')
  await expect(folder(page, 'To check', 2)).toBeVisible()
  await expect(folder(page, 'To send', 3)).toBeVisible()
  const mails = await (await request.get('/internship/mails')).json()
  expect(mails.find((m: { file: string }) => m.file === 'acme-robotics.md').folder).toBe('to-send')

  // c copies the exact command; the hub never sends.
  await page.keyboard.press('l')
  await expect(page.getByRole('region', { name: 'To send' })).toBeVisible()
  await expect(reading(page)).toContainText('jobs@acme-robotics.example')
  await page.keyboard.press('c')
  await expect(toast(page)).toContainText('copied, the hub never sends')
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(
    'python3 internship/send_mail.py --send internship/outreach/to-send/acme-robotics.md',
  )
  await shoot(page, '1-to-send-copied')

  // s is refused until sent-log.csv has the mail; the demo plays Anis running the command, then s moves it.
  await page.keyboard.press('s')
  await expect(toast(page)).toContainText('not in sent-log yet')
  await expect(folder(page, 'To send', 3)).toBeVisible()
  expect((await request.post('/demo/internship/sent-log/acme-robotics.md')).ok()).toBe(true)
  await page.keyboard.press('s')
  await expect(toast(page)).toContainText('Acme Robotics: moved to sent/')
  await expect(folder(page, 'To send', 2)).toBeVisible()
  await shoot(page, '2-sent')

  // Replies: y confirms Formwerk's suggestion; Enter on the done card opens its row in Leads with the new status.
  await page.keyboard.press('l')
  await page.keyboard.press('l')
  const replies = page.getByRole('region', { name: 'Replies' })
  await expect(replies).toBeVisible()
  await page.keyboard.press('j')
  await expect(reading(page)).toContainText('Formwerk Institute')
  await page.keyboard.press('y')
  await expect(toast(page)).toContainText('Formwerk Institute: status sent → processing, confirmed')
  await expect(replies.locator('.lr.dn')).toContainText('Formwerk Institute')
  await shoot(page, '3-reply-confirmed')
  await replies.locator('.lr.dn').click()
  await page.keyboard.press('Enter')
  await expect(tab(page, 'Leads')).toHaveAttribute('aria-selected', 'true')
  const lead = page.locator('.trk .lr.f')
  await expect(lead).toContainText('Formwerk Institute')
  await expect(lead).toContainText('processing')

  // → moves its chance one step down the scale (medium → low-med), into tracker.csv.
  await page.keyboard.press('ArrowRight')
  await expect(toast(page)).toContainText('Formwerk Institute: chance → low-med')
  await expect(lead).toContainText('Formwerk Institute')
  await shoot(page, '4-leads-chance')
  const rows = (await (await request.get('/internship/tracker')).json()).rows
  const formwerk = rows.find((r: { cells: Record<string, string> }) => r.cells.company === 'Formwerk Institute').cells
  expect({ status: formwerk.status, chance: formwerk.chance, follow: formwerk.follow_up_date }).toEqual({ status: 'processing', chance: 'low-med', follow: '2027-01-15' })

  // r on Mails: today's check-replies step, made and started; pressed again it opens the same one.
  const replySteps = async () => ((await (await request.get('/projects/internship/steps')).json()) as { title: string; step: string }[]).filter((s) => s.title === `Check replies ${new Date().toLocaleDateString('sv')}`) // other specs' saved plans add other days
  await page.keyboard.press('1')
  await expect(tab(page, 'Mails')).toHaveAttribute('aria-selected', 'true')
  await shoot(page, '5-mails-check-key')
  await page.keyboard.press('r')
  await expect(page).toHaveURL(/#\/steps\/internship\//)
  const url = page.url()
  await shoot(page, '5-check-replies-step')
  await page.goto('/#/projects/internship')
  await expect(tab(page, 'Mails')).toHaveAttribute('aria-selected', 'true')
  await page.keyboard.press('r')
  await expect(page).toHaveURL(url)
  expect(await replySteps()).toHaveLength(1)
  await page.goto('/#/projects/internship')

  // Search runs: r copies the search prompt and opens claude.ai (stubbed: never loaded).
  await page.context().route('https://claude.ai/**', (r) => r.fulfill({ contentType: 'text/html', body: 'stub' }))
  await page.keyboard.press('4')
  await expect(tab(page, 'Search runs')).toHaveAttribute('aria-selected', 'true')
  const popup = page.context().waitForEvent('page')
  await page.keyboard.press('r')
  const claude = await popup
  await expect.poll(() => claude.url()).toBe('https://claude.ai/new')
  await claude.close()
  await expect(toast(page)).toContainText('Prompt copied')
  const prompt = await page.evaluate(() => navigator.clipboard.readText())
  expect(prompt).toContain('- Acme Robotics: Embedded robotics internship')
  for (const gone of ['@', 'Best fit', 'drafted']) expect(prompt).not.toContain(gone)
  await shoot(page, '5-search-run')

  // A clipboard that refuses: the prompt is on screen to copy by hand, Esc closes it.
  await page.evaluate(() => (navigator.clipboard.writeText = () => Promise.reject(new Error('no'))))
  const again = page.context().waitForEvent('page')
  await page.keyboard.press('r')
  await (await again).close()
  const byHand = page.getByRole('region', { name: 'Search prompt' })
  await expect(byHand).toContainText('- Acme Robotics: Embedded robotics internship')
  await expect(toast(page)).toContainText('Cannot copy')
  await shoot(page, '5-search-by-hand')
  await page.keyboard.press('Escape')
  await expect(byHand).toHaveCount(0)

  // c opens a New chat on the project that checks the pasted results, not sent.
  await page.keyboard.press('c')
  await expect(page).toHaveURL(/#\/chat$/)
  await expect(page.getByRole('textbox', { name: 'Message' })).toHaveValue(/^Check these search results against tracker\.csv[\s\S]*Results:\n\n$/)

  // Now: the @ item counts what still waits; it clears once nothing does, without a reload.
  await page.route('**/now', async (route) => {
    const v = await (await route.fetch()).json()
    v.day.started = true // the item shows in Needs you, today's plan is not touched
    await route.fulfill({ json: v })
  })
  await page.goto('/#/now')
  await expect(atItem(page)).toContainText('2 to check, 2 to send, 1 reply')
  await shoot(page, '6-now-at-item')
  for (const m of (await (await request.get('/internship/mails')).json()).filter((m: { folder: string }) => m.folder === 'to-check'))
    expect((await request.post(`/internship/mails/${m.file}/checked`)).ok()).toBe(true)
  await expect(atItem(page)).toContainText('4 to send, 1 reply')
  for (const m of (await (await request.get('/internship/mails')).json()).filter((m: { folder: string }) => m.folder === 'to-send')) {
    expect((await request.post(`/demo/internship/sent-log/${m.file}`)).ok()).toBe(true)
    expect((await request.post(`/internship/mails/${m.file}/sent`)).ok()).toBe(true)
  }
  const open = (await (await request.get('/internship/replies')).json()).replies.filter((r: { state: string }) => r.state === 'open')
  expect(open.map((r: { company: string }) => r.company)).toEqual(['Nordlab'])
  await expect(atItem(page)).toContainText('1 reply')
  expect((await request.post(`/internship/replies/${open[0].id}/skip`)).ok()).toBe(true)
  await expect(atItem(page)).toHaveCount(0)
  await expect(page.getByRole('article', { name: 'Lane @: internship' })).toHaveCount(0)
  await shoot(page, '7-now-cleared')
})
