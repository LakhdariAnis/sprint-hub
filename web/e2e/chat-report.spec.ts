import { expect, test, type Page } from '@playwright/test'

// Step 1705: a chat with a report. The fake Claude writes one for "report <title>", with two pictures.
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
const box = (page: Page) => page.getByRole('textbox', { name: 'Message' })
const pane = (page: Page) => page.getByRole('region', { name: 'Report' })
const line = (page: Page) => page.getByRole('button', { name: /report, \d\d:\d\d/ })
async function send(page: Page, text: string) {
  await box(page).fill(text)
  await box(page).press('Enter')
  await expect(box(page)).toHaveValue('')
  await box(page).press('Escape')
}

test('a chat gets a report: r shows it beside the chat, a new version replaces it, V opens it', async ({ page, request }) => {
  await page.goto('/#/chat')
  await send(page, 'hello')
  await expect(page.getByText('The folder has one file.')).toBeVisible()
  await expect(line(page)).toHaveCount(0)
  await page.keyboard.press('r') // no report: nothing
  await expect(pane(page)).toHaveCount(0)

  await send(page, 'report The list, row by row')
  await expect(line(page)).toBeVisible()
  await expect(page.getByText('Files to send')).toHaveCount(0) // its pictures are in it
  await page.keyboard.press('r')
  await expect(pane(page).getByText('The list, row by row')).toBeVisible()
  await expect(pane(page).getByRole('img')).toHaveCount(2)
  await expect.poll(() => pane(page).getByRole('img').last().evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(960)
  await expect(box(page)).toBeVisible() // beside the chat, which goes on
  const body = pane(page).locator('.sb')
  await page.keyboard.press('j')
  await expect.poll(() => body.evaluate((b) => b.scrollTop)).toBeGreaterThan(0)

  await send(page, 'report The list, second look')
  await expect(pane(page).getByText('The list, second look')).toBeVisible()
  await expect(pane(page).getByText('The list, row by row')).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(pane(page)).toHaveCount(0)
  await expect(page).toHaveURL(/#\/chat\/[0-9a-f-]+$/)

  await page.keyboard.press('V')
  await expect(page.getByText('hello: report opened in the browser')).toBeVisible()
  expect(await (await request.get('/demo/opened')).json()).toContain('hello · report')

  await page.reload()
  await expect(line(page)).toBeVisible()
  await page.keyboard.press('x') // closing the chat works as before
  await expect(page).toHaveURL(/#\/chat$/)
})

test('half screen: the report stands over the chat; the graph and the report share one place', async ({ page }) => {
  await page.setViewportSize({ width: 800, height: 900 })
  await page.goto('/#/chat')
  await page.locator('.pill', { hasText: 'project' }).click()
  await page.getByRole('listbox', { name: 'Options of /project' }).getByRole('option', { name: /demo/ }).click()
  await send(page, 'report Half a screen')
  await expect(line(page)).toBeVisible()
  await page.keyboard.press('r')
  await expect(pane(page)).toBeVisible()
  await expect(box(page)).toBeHidden()
  await page.keyboard.press('r')
  await expect(box(page)).toBeVisible()

  await page.setViewportSize({ width: 1400, height: 900 })
  await page.keyboard.press('g')
  await expect(page.getByRole('region', { name: 'Code graph' })).toBeVisible()
  await page.keyboard.press('r')
  await expect(pane(page)).toBeVisible()
  await expect(page.getByRole('region', { name: 'Code graph' })).toHaveCount(0)
  await page.keyboard.press('g')
  await expect(page.getByRole('region', { name: 'Code graph' })).toBeVisible()
  await expect(pane(page)).toHaveCount(0)
  await page.keyboard.press('g')
})
