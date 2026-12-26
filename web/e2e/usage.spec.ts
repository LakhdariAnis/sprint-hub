import { expect, test, type Page } from '@playwright/test'

// Step 1601: the top bar says how much of each Claude account is used. The demo's numbers: hubd's `demo_usage`.
const group = (page: Page, account: string) => page.locator('.ub .acc').filter({ hasText: new RegExp(`^\\s*${account}`) })
const colour = (page: Page, name: string) => page.evaluate((n) => { const e = document.createElement('i'); e.style.color = `var(${n})`; document.body.append(e); const c = getComputedStyle(e).color; e.remove(); return c }, name)
const soon = (min: number) => new Date(Date.now() + min * 60_000).toISOString()

test('two accounts with their limits, yellow from 80 % and red from 95 %', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 900 })
  await page.goto('/#/now')
  await expect(group(page, 'claude')).toHaveText(/claude\s*5h\s*62%\s*new \d\d:\d\d\s*week\s*38%\s*new \w+/)
  const own = group(page, 'personal')
  await expect(own).toHaveText(/personal\s*5h\s*84%\s*new \d\d:\d\d\s*week\s*96%\s*new \w+/)
  await expect(own.locator('b').first()).toHaveCSS('color', await colour(page, '--y'))
  await expect(own.locator('b').last()).toHaveCSS('color', await colour(page, '--r'))
  await expect(own).toHaveAttribute('title', /^Claude account personal: 5 hours 84 %, starts again .* read \d+ min ago$/)
})

test('half a screen: both accounts still have their percentages', async ({ page }) => {
  await page.setViewportSize({ width: 960, height: 900 })
  await page.goto('/#/now')
  for (const [account, five, week] of [['claude', '62%', '38%'], ['personal', '84%', '96%']]) {
    await expect(group(page, account).getByText(five)).toBeVisible()
    await expect(group(page, account).getByText(week)).toBeInViewport()
  }
  const lines = await page.locator('.ub .acc').evaluateAll((es) => es.map((e) => Math.round(e.getBoundingClientRect().top)))
  expect(new Set(lines).size).toBe(1) // none wrapped to the hidden line
})

test('no number says why, an old one its age, one that started again nothing', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 900 })
  await page.route('**/usage', (r) => r.fulfill({ json: [
    { account: 'claude', five_hour: { percent: 12, level: 'ok', resets_at: soon(-1) }, week: { percent: 30, level: 'ok', resets_at: soon(3000) }, at: soon(-3), why: null },
    { account: 'personal', five_hour: { percent: 50, level: 'ok', resets_at: soon(60) }, week: { percent: 30, level: 'ok', resets_at: soon(3000) }, at: soon(-25), why: 'Claude could not get it' },
    { account: 'backup', five_hour: null, week: null, at: null, why: 'Claude could not get it' },
  ] }))
  await page.goto('/#/now')
  await expect(group(page, 'claude')).toHaveText(/5h\s*not known\s*week\s*30%.*\(started again\)/)
  await expect(group(page, 'personal')).toHaveText(/50%.*30%.*25 min old/)
  await expect(group(page, 'backup')).toHaveText(/backup\s*not known: Claude could not get it/)
  expect(await page.locator('.ub').textContent()).not.toMatch(/\b0%/)
})

test('no account is ever dropped, from a small window to a wide one', async ({ page }) => {
  const limits = { five_hour: { percent: 100, level: 'full', resets_at: soon(60) }, week: { percent: 96, level: 'full', resets_at: soon(9000) } }
  const fresh = { ...limits, at: soon(-1), why: null }
  const old = { ...limits, at: soon(-25), why: 'Claude could not get it' }
  const again = { ...fresh, five_hour: null, why: 'started again' }
  const none = { five_hour: null, week: null, at: null, why: 'an answer hubd does not know' }
  const names = ['claude', 'personal', 'backup']
  let sent: object[] = []
  await page.route('**/usage', (r) => r.fulfill({ json: sent }))
  const bad: string[] = []
  for (const states of [[fresh, fresh], [old, old], [again, again], [none, none], [fresh, none], [fresh, fresh, none], [fresh, old, none]]) {
    sent = states.map((s, i) => ({ account: names[i], ...s }))
    await page.goto('about:blank')
    await page.goto('/#/now')
    await expect(page.locator('.ub .acc')).toHaveCount(states.length)
    for (let width = 743; width <= 1920; width += 23) {
      await page.setViewportSize({ width, height: 700 })
      const lost = await page.evaluate(() => {
        const bar = document.querySelector('.ub')!.getBoundingClientRect()
        return [...document.querySelectorAll('.ub .acc')].filter((e) => { const r = e.getBoundingClientRect(); return r.top >= bar.bottom - 2 || r.left < bar.left || r.right > bar.right }).length
      })
      if (lost) bad.push(`${sent.map((a) => (a as { why: string }).why ?? 'fresh').join(' + ')} at ${width}`)
    }
  }
  expect(bad).toEqual([])
})
