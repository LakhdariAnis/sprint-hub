import { expect, test } from '@playwright/test'

// Step 1005: the Mails tab of the Internship project, in demo mode (the fixture's mails). Serial: y moves a mail for the keys after it.
test.describe.configure({ mode: 'serial' })
test.use({ permissions: ['clipboard-read', 'clipboard-write'] })
const shots = '../sprint/shots/1005'
const sizes = [{ width: 1440, height: 900 }, { width: 743, height: 730 }]
const toast = (page: import('@playwright/test').Page) => page.locator('.nt')
const folder = (page: import('@playwright/test').Page, name: string) => page.getByRole('button', { name: new RegExp(`^${name}, \\d+$`) })
const count = async (page: import('@playwright/test').Page, name: string) => Number((await folder(page, name).getAttribute('aria-label'))!.split(', ')[1])
const shoot = async (page: import('@playwright/test').Page, name: string) => {
  for (const s of sizes) (await page.setViewportSize(s), await page.waitForTimeout(150), await page.screenshot({ path: `${shots}/${name}-${s.width}.png` }))
  await page.setViewportSize(sizes[0])
}

test('only the internship project has the tab bar', async ({ page }) => {
  await page.goto('/#/projects/demo')
  await expect(page.getByRole('tab', { name: /^Steps/ })).toBeVisible()
  await expect(page.getByRole('tab', { name: /^Mails/ })).toHaveCount(0)
  await page.goto('/#/projects/internship')
  await expect(page.getByRole('tab', { name: /^Mails/ })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('tab', { name: /^Steps/ })).toHaveCount(0)
})

test('every key on every folder', async ({ page }) => {
  await page.setViewportSize(sizes[0])
  await page.goto('/#/projects/internship')
  await expect(folder(page, 'To check')).toBeVisible()
  const reading = page.getByRole('region', { name: 'Mail' })
  await expect.poll(() => count(page, 'To check')).toBeGreaterThan(1) // 0 until the list is loaded
  const check0 = await count(page, 'To check')
  const send0 = await count(page, 'To send')

  // To check: j k walk the list, the mail shows To, attachments and its body; c and s belong to To send.
  await expect(reading).toContainText('jobs@acme-robotics.example')
  await expect(reading).toContainText('Demo_CV.pdf')
  await expect(reading).toContainText('embedded robotics at Acme Robotics')
  await page.keyboard.press('j')
  await expect(reading).toContainText('k.meyer@nordlab.example')
  await page.keyboard.press('k')
  await expect(reading).toContainText('jobs@acme-robotics.example')
  await shoot(page, '1-to-check')
  await page.keyboard.press('c')
  await expect(toast(page)).toContainText('c works in To send')
  await page.keyboard.press('s')
  await expect(toast(page)).toContainText('s works in To send')

  // y moves the mail to To send; the counts follow without a reload.
  await page.keyboard.press('y')
  await expect(toast(page)).toContainText('moved to to-send/')
  await expect.poll(() => count(page, 'To check')).toBe(check0 - 1)
  await expect.poll(() => count(page, 'To send')).toBe(send0 + 1)

  // To send: c copies the command hubd built; s is refused until sent-log.csv has the mail (409).
  await page.keyboard.press('l')
  await expect(page.getByRole('region', { name: 'To send' })).toBeVisible()
  await expect(reading).toContainText('jobs@acme-robotics.example')
  const cmd = 'python3 internship/send_mail.py --send internship/outreach/to-send/acme-robotics.md'
  await expect(reading).toContainText(cmd)
  await page.keyboard.press('y')
  await expect(toast(page)).toContainText('y works in To check')
  await page.keyboard.press('c')
  await expect(toast(page)).toContainText('copied, the hub never sends')
  expect(await page.evaluate(() => navigator.clipboard.readText())).toBe(cmd)
  await shoot(page, '2-to-send-copied')
  await page.keyboard.press('s')
  await expect(toast(page)).toContainText('not in sent-log yet')
  await expect.poll(() => count(page, 'To send')).toBe(send0 + 1)
  await shoot(page, '3-to-send-409')

  // Sent and Replies: no mail key acts there, each says where it works.
  for (const name of ['Sent', 'Replies']) {
    await page.keyboard.press('l')
    await expect(page.getByRole('region', { name })).toBeVisible()
    // y confirms a suggestion in Replies (1009: replies.spec): there it is no refusal.
    for (const [key, where] of [['y', 'To check'], ['c', 'To send'], ['s', 'To send']].filter(([k]) => k !== 'y' || name === 'Sent')) {
      await page.keyboard.press(key)
      await expect(toast(page)).toContainText(`${key} works in ${where}`)
    }
    await shoot(page, `4-${name.toLowerCase()}`)
  }
  // h walks back; 0 goes to Now.
  await page.keyboard.press('h')
  await page.keyboard.press('h')
  await expect(page.getByRole('region', { name: 'To send' })).toBeVisible()
  await page.keyboard.press('0')
  await expect(page).toHaveURL(/#\/now/)
})

test('an event from outside moves the list', async ({ page, request }) => {
  await page.goto('/#/projects/internship')
  await expect(folder(page, 'To check')).toBeVisible()
  await expect.poll(() => count(page, 'To check')).toBeGreaterThan(0)
  const before = await count(page, 'To check')
  const mails = await (await request.get('/internship/mails')).json()
  const draft = mails.find((m: { folder: string }) => m.folder === 'to-check')
  expect((await request.post(`/internship/mails/${draft.file}/checked`)).status()).toBe(200)
  await expect.poll(() => count(page, 'To check')).toBe(before - 1)
})

test('the palette and the help know the mail keys; an empty folder says so', async ({ page }) => {
  await page.goto('/#/projects/internship')
  await expect(folder(page, 'To check')).toBeVisible()
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' })).toContainText('the hub never sends')
  await page.keyboard.press('Escape')
  await page.keyboard.press('Control+k')
  await page.keyboard.type('mail checked')
  await page.keyboard.press('Enter')
  await expect(toast(page)).toContainText('moved to to-send/')
  await expect(page.getByRole('region', { name: 'To check' })).toContainText('Nothing to check')
  await shoot(page, '5-empty')
})
