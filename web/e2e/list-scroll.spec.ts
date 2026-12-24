import { expect, test, type Page } from '@playwright/test'

// Step 1101: down a long list and back up with the arrows, the selected row is always fully visible, below the list's
// header; at the first row the list is at its very top, at the last at its very end. The lists are made long by
// padding hubd's answers, so no other spec sees the rows.
const N = 40
const sizes = [{ width: 1440, height: 900 }, { width: 743, height: 730 }]
const shots = '../sprint/shots/1101'

type Box = { ok: boolean; why: string; first: boolean; last: boolean }
// The selected row against its pane and the pane's header, and where its scroller stands.
const at = (page: Page, pane: string) =>
  page.locator(pane).evaluate((p): Box => {
    const row = p.querySelector('.f:is(.lr, .row)')!
    const r = row.getBoundingClientRect()
    const head = Math.max(...[...p.querySelectorAll('.ph, .th, .budget')].map((h) => h.getBoundingClientRect().bottom))
    const box = p.getBoundingClientRect()
    let s = row.parentElement!
    while (!/auto|scroll/.test(getComputedStyle(s).overflowY)) s = s.parentElement!
    return {
      ok: r.top >= head - 1 && r.bottom <= Math.min(box.bottom, innerHeight) + 1,
      why: `row ${r.top}..${r.bottom}, header ends ${head}, pane ends ${box.bottom}`,
      first: s.scrollTop <= 1,
      last: s.scrollTop + s.clientHeight >= s.scrollHeight - 1,
    }
  })

// `n` rows, the first selected: j to the end, k back to the start.
async function walk(page: Page, pane: string, n: number, shot?: string) {
  const rows = page.locator(`${pane} :is(.lr, .row[tabindex]):not(.th)`)
  await expect(rows).toHaveCount(n)
  for (const [key, from, to] of [['j', 1, n - 1], ['k', n - 2, 0]] as const) {
    for (let i: number = from; key === 'j' ? i <= to : i >= to; i += key === 'j' ? 1 : -1) {
      await page.keyboard.press(key)
      await expect(rows.nth(i)).toHaveClass(/(^| )f( |$)/)
      await expect.poll(async () => ((b) => (b.ok ? 'ok' : `row ${i}: ${b.why}`))(await at(page, pane))).toBe('ok')
    }
    const end = await at(page, pane)
    expect(key === 'j' ? end.last : end.first, `${key} ends at the list's ${key === 'j' ? 'end' : 'top'}`).toBe(true)
    if (shot) await page.screenshot({ path: `${shots}/${shot}-${key}-${page.viewportSize()!.width}.png` })
  }
}

// A project whose sprint 1 has N steps and that has N sprints.
async function longProject(page: Page) {
  await page.route('**/projects/demo/steps', async (route) => {
    const real = await (await route.fetch()).json()
    const one = real[0]
    const step = (id: string, sprint: number) => ({ ...one, step: id, sprint, state: 'todo', bulk_no: null, title: `Step ${id}` })
    await route.fulfill({
      json: [
        ...Array.from({ length: N }, (_, i) => step(`${101 + i}`, 1)),
        // Ids the demo does not have: a real step's detail, loaded for the preview, would close its sprint and move the row.
        ...Array.from({ length: N - 1 }, (_, i) => step(`${(i + 2) * 100 + 51}`, i + 2)),
      ],
    })
  })
}

for (const size of sizes) {
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: size })

    test('Project: the Steps and Sprints lists', async ({ page }) => {
      await longProject(page)
      await page.goto('/#/projects/demo')
      const steps = 'div.body > section.pn:nth-child(2)'
      const sprints = 'div.body > section.pn:first-child'
      await expect(page.locator(`${steps} .lr`)).toHaveCount(N)
      await walk(page, steps, N, 'steps')
      await page.keyboard.press('h')
      await walk(page, sprints, N, 'sprints')
    })

    test('Questions', async ({ page }) => {
      await page.route('**/questions', (route) => route.fulfill({ json: Array.from({ length: N }, (_, i) => ({ project: 'demo', step: `${101 + i}`, title: 'A step', text: `Question ${i}?` })) }))
      await page.goto('/#/questions')
      await walk(page, 'section.pn', N, 'questions')
    })

    test('Leads', async ({ page }) => {
      await page.route('**/internship/tracker', async (route) => {
        const real = await (await route.fetch()).json()
        const lead = real.rows.find((r: { lead: boolean }) => r.lead)
        await route.fulfill({ json: { ...real, rows: Array.from({ length: N }, (_, i) => ({ ...lead, cells: { ...lead.cells, company: `Company ${i}` } })) } })
      })
      await page.goto('/#/projects/internship')
      await expect(page.getByRole('tab', { name: /^Leads/ })).toBeVisible()
      await page.keyboard.press('3')
      await expect(page.locator('section.lst')).toBeVisible()
      await walk(page, 'section.lst', N, 'leads')
    })
  })
}
