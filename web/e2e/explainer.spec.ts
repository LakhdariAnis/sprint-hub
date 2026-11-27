import { expect, test, type APIRequestContext, type Page } from '@playwright/test'

// Step 661: the Explainer tab of the Project page on the demo. `demo` (graph on, type ml, 7 stages) starts with
// FakeChat's page written (663a); `notes` has the graph off, so it has none and cannot write one.
// A key pressed before the screen has loaded would reach the previous screen's keys: open it first.
async function open(page: Page) {
  await page.goto('/#/projects/demo')
  await expect(page.getByRole('tab', { name: /Steps/ })).toBeVisible()
  await page.keyboard.press('e')
}
const contents = (page: Page) => page.getByRole('navigation', { name: 'Contents' })

async function written(request: APIRequestContext) {
  await expect.poll(async () => (await (await request.get('/projects/demo/explainer')).json()).exists, { timeout: 20_000 }).toBe(true)
}

test('the demo starts with its explainer: 9 sections, the type, the commit', async ({ page, request }) => {
  await written(request)
  await open(page)
  await expect(page.getByRole('tab', { name: /Explainer/ })).toHaveAttribute('aria-selected', 'true')
  await expect(contents(page).getByRole('button', { name: /^\d/ })).toHaveCount(9) // the 9 sections, not Refresh
  await expect(contents(page).getByText('ML / EMBEDDED')).toBeVisible()
  await expect(contents(page).getByText(/commit [0-9a-f]{7}/)).toBeVisible()
})

test('contents jump to a section and follow the scroll', async ({ page, request }) => {
  await written(request)
  await open(page)
  const nav = contents(page)
  await expect(nav.getByRole('button', { name: /In one sentence/ })).toHaveAttribute('aria-current', 'location')
  await nav.getByRole('button', { name: /Weak spots/ }).click()
  await expect(nav.getByRole('button', { name: /Weak spots/ })).toHaveAttribute('aria-current', 'location')
  await expect(page.locator('#s7')).toBeInViewport()
  // the jump scrolls smoothly: wheel once it has stopped, or the two scrolls fight
  const scroller = page.getByRole('region', { name: 'Explainer' })
  const top = () => scroller.evaluate((el) => el.scrollTop)
  await expect.poll(async () => {
    const before = await top()
    await page.waitForTimeout(150)
    return (await top()) - before
  }).toBe(0)
  await page.mouse.move(600, 400)
  await page.mouse.wheel(0, -5000)
  await expect(nav.getByRole('button', { name: /In one sentence/ })).toHaveAttribute('aria-current', 'location')
})

test('the blocks: a box per stage, number tiles, bars with their values', async ({ page, request }) => {
  await written(request)
  await open(page)
  await expect(page.locator('svg [data-stage]')).toHaveCount(7)
  await expect(page.getByRole('img', { name: /^Stages: data/ })).toBeVisible()
  await expect(page.locator('.kpi')).toHaveCount(3)
  await expect(page.locator('.kpi').first()).toHaveText('40code graph nodes')
  await expect(page.getByRole('img', { name: 'Bars: tree accuracy 81, CNN accuracy 86' })).toBeVisible()
  await expect(page.locator('.bars .v')).toHaveText(['81', '86'])
})

test('a chip opens the Graph tab with its node lit, s and e come back', async ({ page, request }) => {
  await written(request)
  await open(page)
  await page.locator('article').getByRole('button', { name: 'list_items()' }).first().click()
  await expect(page.getByRole('tab', { name: /Graph/ })).toHaveAttribute('aria-selected', 'true')
  await expect(page.getByRole('region', { name: 'Code graph' }).getByRole('status')).toHaveText(/list_items\(\) and its links/)
  await page.keyboard.press('s')
  await expect(page.getByRole('link', { name: /102/ }).first()).toBeVisible()
  await page.keyboard.press('e')
  await expect(contents(page)).toBeVisible()
  await page.keyboard.press('g')
  await expect(page.getByRole('region', { name: 'Code graph' })).toBeVisible()
})

test('a project with the graph off has no chips, no Graph tab and cannot write yet', async ({ page }) => {
  await page.goto('/#/projects/notes')
  await expect(page.getByRole('tab', { name: /Steps/ })).toBeVisible()
  await expect(page.getByRole('tab', { name: /Graph/ })).toHaveCount(0)
  await page.keyboard.press('e')
  await expect(page.getByRole('heading', { name: 'No explainer yet' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Write it/ })).toBeDisabled()
  await expect(page.getByText('to turn it on first')).toBeVisible()
})

test('half screen: the contents column hides, the text stays', async ({ page, request }) => {
  await written(request)
  await page.setViewportSize({ width: 860, height: 700 })
  await open(page)
  await expect(page.locator('#s1 .eyebrow')).toBeVisible()
  await expect(contents(page)).toBeHidden()
  await expect(page.locator('#s1 p').first()).toBeVisible()
})

// Step 662: refresh, project type, the graph's weak spots.
const state = async (request: APIRequestContext) => (await request.get('/projects/demo/explainer')).json()

test('the weak spots of the graph sit in their own block inside section 7', async ({ page, request }) => {
  await written(request)
  await open(page)
  const block = page.locator('#s7').getByRole('complementary', { name: 'Weak spots from the code graph' })
  await expect(block).toContainText('No node with more than 15 links')
  await expect(block).toContainText('no Claude call')
  await expect((await state(request)).text).toContain('```weakspots-graph')
})

test('Refresh asks with the cost first; cancel spends nothing, R then Refresh writes it again', async ({ page, request }) => {
  await written(request)
  const before = (await state(request)).written
  await open(page)
  await contents(page).getByRole('button', { name: /Refresh/ }).click()
  const popup = page.getByRole('alertdialog', { name: /Refresh the explainer of demo/ })
  await expect(popup).toContainText('$0.10–0.30')
  await popup.getByRole('button', { name: /Cancel/ }).click()
  await expect(popup).toBeHidden()
  expect((await state(request)).written).toBe(before)

  await page.keyboard.press('R')
  await expect(popup).toBeVisible()
  await page.keyboard.press('y')
  await expect.poll(async () => (await state(request)).written, { timeout: 20_000 }).not.toBe(before)
  await expect(contents(page)).toBeVisible()
  await expect(page.locator('#s7 .gw')).toHaveCount(1)
})

test('the type select saves to the project and offers a refresh; cancel keeps the page', async ({ page, request }) => {
  await written(request)
  const before = (await state(request)).written
  await open(page)
  const select = page.getByRole('combobox', { name: 'Project type' })
  await select.selectOption('robotics')
  const popup = page.getByRole('alertdialog', { name: /Refresh the explainer for robotics/ })
  await expect(popup).toBeVisible()
  await page.keyboard.press('n')
  await expect(popup).toBeHidden()
  const type = async () => (await (await request.get('/projects')).json()).find((p: { id: string }) => p.id === 'demo').type
  expect(await type()).toBe('robotics')
  expect((await state(request)).written).toBe(before)
  await select.selectOption('ml')
  await page.keyboard.press('n')
  await expect.poll(type).toBe('ml')
  await page.reload()
  await open(page)
  await expect(page.getByRole('combobox', { name: 'Project type' })).toHaveValue('ml')
})

test('half screen: the type select and Refresh fit', async ({ page, request }) => {
  await written(request)
  await page.setViewportSize({ width: 860, height: 700 })
  await open(page)
  for (const el of [page.getByRole('combobox', { name: 'Project type' }), page.getByRole('button', { name: /Refresh/ })]) {
    await expect(el).toBeVisible()
    await expect(el).toBeInViewport({ ratio: 1 })
  }
})

// Step 663a: half of a 1920 screen.
test('half screen 960x1080: the text, the stage diagram and the header controls fit, no page scroll', async ({ page, request }) => {
  await written(request)
  await page.setViewportSize({ width: 960, height: 1080 })
  await open(page)
  await expect(page.locator('#s1 p').first()).toBeVisible()
  for (const el of [page.getByRole('combobox', { name: 'Project type' }), page.getByRole('button', { name: /Refresh/ })]) {
    await expect(el).toBeInViewport({ ratio: 1 })
  }
  // 7 boxes are wider than the column: the figure scrolls sideways inside it, the page does not.
  const fig = page.locator('.fig').filter({ has: page.getByRole('img', { name: /^Stages: data/ }) })
  await fig.scrollIntoViewIfNeeded()
  const f = (await fig.boundingBox())!
  expect(f.x + f.width).toBeLessThanOrEqual(960)
  expect(await fig.evaluate((el) => getComputedStyle(el).overflowX)).toBe('auto')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(960)
})
