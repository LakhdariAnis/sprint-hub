import { expect, test, type Page } from '@playwright/test'

// Other specs add projects of their own while this one runs; one named before `demo` takes the first row.
// Only the demo's two projects, `edit` changes them.
type Row = { id: string; name: string }
const demoProjects = (page: Page, edit = (rows: Row[]) => rows) =>
  page.route('**/projects', async (route) => {
    try {
      const rows: Row[] = await (await route.fetch()).json()
      await route.fulfill({ json: edit(rows.filter((r) => r.id === 'demo' || r.id === 'notes')) })
    } catch {} // the page went on (or closed) while hubd answered
  })

// The core loop on the demo vault: Today → start notes/301 → FakeRunner ticks it to done → approve refused.
test('start a step, wait for done, approve it', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Projects' })).toBeVisible() // the app opens on Projects
  await page.goto('/#/today')
  await expect(page.getByRole('heading', { name: /^Good (morning|afternoon|evening), Anis$/ })).toBeVisible()

  const next = page.locator('.pn', { hasText: 'Now' })
  await next.getByRole('link', { name: /301\s+Parse the notes/ }).click()

  await expect(page).toHaveURL(/#\/steps\/notes\/301$/)
  const chip = page.locator('.hd .chip:not(.ws)')
  await expect(chip).toHaveText(/todo/)
  await page.getByRole('button', { name: /Start/ }).click()
  await expect(chip).toHaveText(/running/)
  // Live over SSE: the checklist fills, then the run ends.
  await expect(page.locator('.big')).toHaveText(/3\s*\/\s*3/, { timeout: 30_000 })
  await expect(chip).toHaveText(/done/, { timeout: 30_000 })

  // One round of changes: the comment (with a ` #`) shows on the Step screen, `n` opens a new chat.
  await page.goto('/#/review/notes/301')
  await page.keyboard.press('c')
  const box = page.getByLabel('Review comment')
  await expect(box).toBeFocused()
  await box.fill('Add banana #important')
  await page.keyboard.press('Enter')
  await expect(page.locator('.head .chip')).toHaveText(/changes/)
  await page.goto('/#/steps/notes/301')
  await expect(chip).toHaveText(/changes/)
  await expect(page.getByText('Add banana #important')).toBeVisible()
  await expect(page.getByText(/^1 run · last started/)).toBeVisible()
  await expect(page.getByRole('button', { name: /^Continue chat/ })).toBeVisible()
  await page.keyboard.press('n')
  await expect(page.getByText(/^2 runs · last started/)).toBeVisible()
  await expect(chip).toHaveText(/done/, { timeout: 30_000 })

  // notes is `review: sprint` (802): the run's end merged 301 into sprint/3, it waits in the sprint's
  // review, not the queue, and a single approve is refused.
  await page.goto('/#/review/notes/301')
  await expect(page.locator('.queue').getByRole('link', { name: /301/ })).toHaveCount(0)
  await page.getByRole('button', { name: /^Approve/ }).click()
  await page.getByRole('button', { name: /^Yes, approve/ }).click()
  await expect(page.getByText(/part of sprint\/3, approve the sprint/)).toBeVisible()
})

test('plain keys switch tabs, open steps and the sidebar rail', async ({ page }) => {
  // chat.spec runs alongside: its new chats would sort above the step in OPEN and move its digit.
  await page.route('**/chats', (route) => (route.request().method() === 'GET' ? route.fulfill({ json: [] }) : route.continue()))
  await page.goto('/#/steps/notes/301')
  const open = page.getByRole('link', { name: 'notes 301' })
  await expect(open).toBeVisible()
  await page.keyboard.press('1')
  await expect(page).toHaveURL(/#\/projects$/)
  // The step's own digit is in its row.
  const digit = (await open.locator('.k').innerText()).trim()
  await page.keyboard.press(digit)
  await expect(page).toHaveURL(/#\/steps\/notes\/301$/)
  await page.keyboard.press('b')
  await expect(page.locator('nav.sb.rail')).toBeVisible()
  await expect(open).toContainText(digit)
})

test('Enter opens the selected row after a sidebar click', async ({ page }) => {
  await demoProjects(page)
  await page.goto('/#/today')
  await page.getByRole('link', { name: 'Projects' }).click()
  // The URL changes before `hashchange` blurs the clicked link: wait for the screen.
  await expect(page.locator('main')).toHaveAttribute('data-shown', '#/projects')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/projects\/demo$/)
})

test('Ctrl+2 opens Today, Ctrl+1 Projects', async ({ page }) => {
  await page.goto('/#/projects')
  await page.keyboard.press('Control+2')
  await expect(page).toHaveURL(/#\/today$/)
  await page.keyboard.press('Control+1')
  await expect(page).toHaveURL(/#\/projects$/)
})

test('Project screen: a sprint lists only its steps, a step shows its info', async ({ page }) => {
  await page.goto('/#/projects/demo')
  const steps = page.locator('.pn', { hasText: /^Steps/ })
  const info = page.locator('.pn', { hasText: /^Step info/ })
  await expect(page.getByRole('button', { name: /Sprint 1/ })).toContainText('●')
  await expect(steps.getByText('Show the list')).toBeVisible()
  const box = await steps.boundingBox()

  await page.getByRole('button', { name: /Sprint 2/ }).click()
  await expect(steps.getByText('Tag the release')).toBeVisible()
  await expect(steps.getByText('Show the list')).toHaveCount(0)
  await steps.getByText('Write the changelog').click()
  await expect(info.getByText('Write the changelog')).toBeVisible()
  // Nothing jumps: the Steps column keeps its place and width.
  expect(await steps.boundingBox()).toMatchObject({ x: box!.x, y: box!.y, width: box!.width })
})

test('Project screen: the cursor starts on the doing step, h l j k move it', async ({ page }) => {
  await page.goto('/#/projects/demo')
  const steps = page.locator('.pn', { hasText: /^Steps/ })
  const sprints = page.locator('.pn', { hasText: /^Sprints/ })
  const info = page.locator('.pn', { hasText: /^Step info/ })
  // Entering: Sprint 1, the doing step 102, Steps column framed. No key pressed.
  await expect(steps.locator('.lr.f')).toContainText('102')
  await expect(sprints.locator('.lr.f')).toContainText('Sprint 1')
  await expect(steps).toHaveClass(/\bf\b/)
  await page.keyboard.press('j')
  await expect(steps.locator('.lr.f')).toContainText('103')
  await page.keyboard.press('k')
  await page.keyboard.press('k')
  await expect(steps.locator('.lr.f')).toContainText('101')
  // h: Sprints column, j moves to Sprint 2; l: back to Steps, which now list Sprint 2.
  await page.keyboard.press('h')
  await expect(sprints).toHaveClass(/\bf\b/)
  await page.keyboard.press('j')
  await expect(sprints.locator('.lr.f')).toContainText('Sprint 2')
  await page.keyboard.press('l')
  await expect(steps).toHaveClass(/\bf\b/)
  await expect(steps.locator('.lr.f')).toContainText('201')
  await page.keyboard.press('j')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/steps\/demo\/202$/)
  // Escape returns to the same sprint and step, not the default.
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(/#\/projects\/demo$/)
  await expect(sprints.locator('.lr.f')).toContainText('Sprint 2')
  await expect(steps.locator('.lr.f')).toContainText('202')
  await expect(info.getByText('Write the changelog')).toBeVisible()
})

test('Project screen: the info column keeps its bottom bar in view', async ({ page }) => {
  await page.setViewportSize({ width: 1400, height: 520 })
  await page.goto('/#/projects/demo')
  const info = page.locator('.pn', { hasText: /^Step info/ })
  await expect(info.getByText('Open', { exact: false }).first()).toBeVisible()
  const bar = await info.locator('.bar').boundingBox()
  expect(bar!.y + bar!.height).toBeLessThanOrEqual(520)
  expect(await page.locator('main').evaluate((m) => m.scrollHeight <= m.clientHeight)).toBe(true)
  // Same place for every step.
  const y = (await info.locator('.ti').boundingBox())!.y
  await page.keyboard.press('j')
  expect((await info.locator('.ti').boundingBox())!.y).toBe(y)
})

for (const [w, h] of [[960, 1080], [960, 540]]) {
  test(`Project screen at ${w}x${h}: no horizontal scroll, bottom bar of the info column in view`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/#/projects/demo')
    const info = page.locator('.pn', { hasText: /^Step info/ })
    await expect(info.locator('.bar')).toBeVisible()
    const bar = await info.locator('.bar').boundingBox()
    expect(bar!.y + bar!.height).toBeLessThanOrEqual(h)
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    expect(await page.locator('main').evaluate((m) => m.scrollWidth <= m.clientWidth && m.scrollHeight <= m.clientHeight)).toBe(true)
    // Sprints are a strip of number badges, marker kept.
    const sprints = page.locator('.pn.list').first()
    expect((await sprints.boundingBox())!.width).toBeLessThanOrEqual(70)
    await expect(sprints.locator('.lr.f .nb')).toHaveText(/^1/)
    await expect(sprints.locator('.lr.f')).toContainText('●')
  })
}

test('Step screen: the cursor starts on the current task', async ({ page }) => {
  await page.goto('/#/steps/demo/102')
  await expect(page.locator('.task.sel')).toHaveClass(/\bdoing\b/)
})

test('x ticks the tasks of a manual step: todo, doing, done', async ({ page }) => {
  await page.goto('/#/today')
  await expect(page.locator('.pn', { hasText: 'Now' }).getByRole('link', { name: /101/ })).toContainText('demo · me')
  await page.goto('/#/steps/demo/101')
  const chip = page.locator('.hd .chip:not(.ws)').first()
  await expect(chip).toHaveText(/todo/)
  await expect(page.locator('.hd .chip', { hasText: 'manual' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Start/ })).toHaveCount(0)
  const tasks = page.locator('.task')
  await expect(tasks).toHaveCount(3)
  await page.keyboard.press('x')
  await expect(tasks.nth(0)).toHaveClass(/done/)
  await expect(chip).toHaveText(/running/)
  await page.keyboard.press('j')
  await page.keyboard.press('x')
  await expect(tasks.nth(1)).toHaveClass(/done/)
  await tasks.nth(2).click()
  await expect(page.locator('.big')).toHaveText(/3\s*\/\s*3/)
  await expect(chip).toHaveText(/done/)
  await page.keyboard.press('x') // unticks the third task again
  await expect(tasks.nth(2)).not.toHaveClass(/done/)
})

test('Today lists the overdue deadline first, in red', async ({ page }) => {
  await page.goto('/#/today')
  const rows = page.locator('.pn', { hasText: 'Deadlines' }).locator('.dl')
  await expect(rows.nth(2)).toBeVisible()
  await expect(rows.filter({ hasText: 'PFE topic form' })).toHaveCount(0) // done
  await expect(rows.first()).toContainText('Compilation TP report')
  await expect(rows.first()).toContainText('2 d late')
  await expect(rows.first()).toHaveAttribute('style', /var\(--r\)/)
  await expect(rows.nth(1)).toContainText('today')
})

test('Questions inbox lists the open demo questions', async ({ page }) => {
  await page.goto('/#/today')
  await page.keyboard.press('4')
  await expect(page).toHaveURL(/#\/questions$/)
  const rows = page.locator('.row')
  await expect(rows).toHaveCount(2) // the answered one is not listed
  await expect(rows.first()).toContainText('Should the search ignore case?')
  await expect(rows.nth(1)).toContainText('Index the note titles too?')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/steps\/notes\/302$/)
})

// Every painted frame: the screen has its body and the info column is not waiting for its text.
const watchFrames = (page: import('@playwright/test').Page) =>
  page.evaluate(() => {
    const w = window as unknown as { bad: string[] }
    w.bad = []
    const frame = () => {
      const main = document.querySelector('main')!
      if (!main.querySelector('.body')) w.bad.push(`blank at ${location.hash}`)
      if ([...main.querySelectorAll('.desc')].some((d) => d.textContent === '…')) w.bad.push(`… at ${location.hash}`)
      requestAnimationFrame(frame)
    }
    requestAnimationFrame(frame)
  })
const badFrames = (page: import('@playwright/test').Page) => page.evaluate(() => (window as unknown as { bad: string[] }).bad)

test('Project → Step → back: no blank frame, no loading text', async ({ page }) => {
  await page.goto('/#/projects/demo')
  await expect(page.locator('.pn', { hasText: /^Step info/ }).locator('.desc')).not.toHaveText('…')
  await watchFrames(page)
  // The step under the cursor: earlier tests move the demo steps on.
  const id = (await page.locator('.pn .lr.grid.f .id').first().textContent())!
  await page.keyboard.press('Enter')
  await expect(page.locator('.hd .cur')).toHaveText(id)
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(/#\/projects\/demo$/)
  await expect(page.locator('.pn .lr.grid.f')).toContainText(id)
  await page.keyboard.press('Enter')
  await expect(page.locator('.hd .cur')).toHaveText(id)
  expect(await badFrames(page)).toEqual([])
})

test('a missing step still says so', async ({ page }) => {
  await page.goto('/#/steps/demo/999')
  await expect(page.getByText('No step 999 in demo.')).toBeVisible()
})

// Step 407: every screen fits the window, nothing scrolls the page.
const noPageScroll = (page: import('@playwright/test').Page) =>
  page.locator('main').evaluate((m) => m.scrollHeight <= m.clientHeight && m.scrollWidth <= m.clientWidth)

for (const [w, h] of [[1920, 1080], [960, 1080], [960, 540], [1280, 720]]) {
  test(`Today at ${w}x${h}: Now is on top and visible, no page scroll`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/#/today')
    const now = page.locator('.pn', { hasText: 'Now' }).first()
    await expect(now.getByRole('link', { name: /102/ })).toBeVisible()
    const box = (await now.boundingBox())!
    expect(box.y + box.height).toBeLessThanOrEqual(h)
    // Both in one read: a Bulk or Push line showing up above the panels (other specs) moves them in between.
    const [top, col] = await now.evaluate((n) => [n.getBoundingClientRect().y, document.querySelector('.side')!.getBoundingClientRect().y])
    expect(top).toBeLessThan(col + 4)
    expect(await noPageScroll(page)).toBe(true)
  })

  test(`Step at ${w}x${h}: buttons and current task visible, no page scroll`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/#/steps/demo/102')
    for (const b of [/^Stop/, /^Close tab/]) {
      const bb = (await page.getByRole('button', { name: b }).boundingBox())!
      expect(bb.y + bb.height).toBeLessThanOrEqual(h)
    }
    const task = page.locator('.task.sel')
    await expect(task).toHaveClass(/\bdoing\b/)
    const rows = (await page.locator('.rows').boundingBox())!
    const tb = (await task.boundingBox())!
    expect(tb.y).toBeGreaterThanOrEqual(rows.y - 1)
    expect(tb.y + tb.height).toBeLessThanOrEqual(rows.y + rows.height + 1)
    expect(await noPageScroll(page)).toBe(true)
  })

  test(`Review and Questions at ${w}x${h}: no page scroll, approve bar in view`, async ({ page }) => {
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/#/review/demo/103')
    const approve = page.getByRole('button', { name: /^Approve/ })
    await expect(approve).toBeVisible()
    const bb = (await approve.boundingBox())!
    expect(bb.y + bb.height).toBeLessThanOrEqual(h)
    expect(await noPageScroll(page)).toBe(true)
    await page.goto('/#/questions')
    await expect(page.locator('.row').first()).toBeVisible()
    expect(await noPageScroll(page)).toBe(true)
  })
}

// Step 409a: a half tile at 1.25 scale is 743 px wide; sidebar shown (b off) or reduced to the rail (b on).
const noOverlap = (page: import('@playwright/test').Page, sel: string) =>
  page.locator(sel).evaluateAll((els) => {
    const r = els.map((e) => e.getBoundingClientRect())
    return r.every((a, i) => i === 0 || a.top >= r[i - 1].bottom - 1)
  })

for (const [w, h] of [[743, 730], [743, 540]]) {
  for (const rail of [false, true]) {
    test(`Today, Review, Questions at ${w}x${h}${rail ? ' rail' : ''}: rows apart, nothing cut across the width`, async ({ page }) => {
      await page.setViewportSize({ width: w, height: h })
      await page.goto('/#/today')
      if (rail) await page.keyboard.press('b')
      await expect(page.getByRole('link', { name: /102/ }).first()).toBeVisible()
      for (const sel of ['.cols', '.rm', '.dl']) expect(await noOverlap(page, sel)).toBe(true)
      expect(await page.locator('.body').evaluate((b) => b.scrollWidth <= b.clientWidth)).toBe(true)
      expect(await noPageScroll(page)).toBe(true)
      await page.goto('/#/review/demo/103')
      const bb = (await page.getByRole('button', { name: /^Approve/ }).boundingBox())!
      expect(bb.y + bb.height).toBeLessThanOrEqual(h)
      expect(await noPageScroll(page)).toBe(true)
      await page.goto('/#/questions')
      await expect(page.locator('.row').first()).toBeVisible()
      expect(await noOverlap(page, '.row')).toBe(true)
      expect(await noPageScroll(page)).toBe(true)
    })
  }
}

// Step 408: the main walk through the tree, at full screen and in a half-screen, short tile.
for (const [w, h] of [[1920, 1080], [960, 540]]) {
  test(`main walk at ${w}x${h}: enter on the doing step, h l j k, open on the current task, b, no scroll, no flash`, async ({ page }) => {
    await demoProjects(page)
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/#/projects')
    await expect(page.locator('.lr.row.f')).toContainText('demo')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/#\/projects\/demo$/)
    const steps = page.locator('.pn', { hasText: /^Steps/ })
    const sprints = page.locator('.pn.list').first()
    const info = page.locator('.pn', { hasText: /^Step info/ })
    // The first landing loads the step's spec once ("…" until it comes, longer while the whole suite keeps hubd busy):
    // the walk from there on must never flash.
    await expect(info.locator('.desc')).not.toHaveText('…')
    await watchFrames(page)
    // Lands on the work: Sprint 1 marked ●, the doing step under the cursor, its info shown. No key pressed.
    const cur = steps.locator('.lr.f')
    await expect(cur.locator('.chip')).toHaveText('doing')
    const id = (await cur.locator('.id').first().textContent())!
    await expect(sprints.locator('.lr.f')).toHaveAttribute('aria-label', 'Sprint 1')
    await expect(sprints.locator('.lr.f')).toContainText('●')
    await expect(steps).toHaveClass(/\bf\b/)
    await expect(info.locator('.bar')).toBeInViewport()
    expect(await noPageScroll(page)).toBe(true)
    // j k inside Steps, h l between the columns, back on the same step.
    await page.keyboard.press('j')
    await expect(cur).not.toContainText(id)
    await page.keyboard.press('k')
    await expect(cur.locator('.id').first()).toHaveText(id)
    await page.keyboard.press('h')
    await expect(sprints).toHaveClass(/\bf\b/)
    await page.keyboard.press('l')
    await expect(steps).toHaveClass(/\bf\b/)
    await expect(cur.locator('.id').first()).toHaveText(id)
    // Open: the Step screen, its current task selected and in view.
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(new RegExp(`#/steps/demo/${id}$`))
    // The current task: the one doing, else the first todo (a manual step has no doing task).
    const task = page.locator('.task.sel')
    await expect(task).toBeInViewport()
    const at = (sel: string) => page.locator('.task').evaluateAll((ts, sel) => ts.findIndex((t) => t.matches(sel)), sel)
    const doing = await at('.doing')
    expect(await at('.sel')).toBe(doing >= 0 ? doing : await at('.todo'))
    expect(await noPageScroll(page)).toBe(true)
    // b: icon rail and back; the hide button stays in view, the page never scrolls.
    const hide = page.locator('nav.sb button.hide')
    await page.keyboard.press('b')
    await expect(page.locator('nav.sb.rail')).toBeVisible()
    await expect(hide).toBeInViewport()
    expect(await noPageScroll(page)).toBe(true)
    await page.keyboard.press('b')
    await expect(page.locator('nav.sb.rail')).toHaveCount(0)
    await expect(hide).toBeInViewport()
    // Back: same sprint and step.
    await page.keyboard.press('Escape')
    await expect(page).toHaveURL(/#\/projects\/demo$/)
    await expect(cur.locator('.id').first()).toHaveText(id)
    expect(await noPageScroll(page)).toBe(true)
    expect(await badFrames(page)).toEqual([])
  })
}

test('sidebar: b and the hide button toggle the rail, which survives a reload', async ({ page }) => {
  await page.setViewportSize({ width: 1000, height: 400 })
  await page.goto('/#/today')
  const rail = page.locator('nav.sb.rail')
  await expect(rail).toHaveCount(0)
  await page.keyboard.press('b')
  await expect(rail).toBeVisible()
  await page.reload()
  await expect(rail).toBeVisible()
  await page.getByRole('button', { name: 'Expand sidebar' }).click()
  await expect(rail).toHaveCount(0)
  await page.getByRole('button', { name: 'Hide sidebar' }).click()
  await expect(rail).toBeVisible()
  // Short window: the button stays on screen.
  await expect(page.getByRole('button', { name: 'Expand sidebar' })).toBeInViewport()
})

// Step 409b: no two visible text rows overlap, and no row is cut by an edge that does not scroll.
// A row fully hidden behind an edge (a bar item wrapped to the hidden second line) is fine; half of one is not.
const ROWS = '.lr, .row, .task, .ck, .dl, .rm, .ph, .lh, .qt, .tb, .meta > div, .bar > *, .act > *, .keys > span, .ub > span, .ub .g, .hd h1, .hd .crumb'
const layoutFaults = (page: import('@playwright/test').Page) =>
  page.evaluate((sel) => {
    const bad: string[] = []
    const name = (e: Element) => `${e.tagName.toLowerCase()}.${[...e.classList].join('.')} "${(e.textContent ?? '').trim().slice(0, 30)}"`
    const vis: { e: Element; r: DOMRect }[] = []
    for (const e of document.querySelectorAll(sel)) {
      let r = e.getBoundingClientRect()
      if (r.width < 1 || r.height < 1) continue
      // Clip by every ancestor that clips; stop checking for cuts once inside a scroll area.
      let scrolled = false
      let hidden = false
      for (let a = e.parentElement; a && !hidden; a = a.parentElement) {
        const cs = getComputedStyle(a)
        if (cs.overflowX === 'visible' && cs.overflowY === 'visible') continue
        const c = a.getBoundingClientRect()
        const x = { l: Math.max(r.left, c.left), t: Math.max(r.top, c.top), r: Math.min(r.right, c.right), b: Math.min(r.bottom, c.bottom) }
        if (x.r - x.l < 1 || x.b - x.t < 1) hidden = true
        else {
          const cut = x.l > r.left + 1 || x.t > r.top + 1 || x.r < r.right - 1 || x.b < r.bottom - 1
          const scroll = /auto|scroll/.test(cs.overflowX + cs.overflowY)
          if (cut && !scroll && !scrolled) bad.push(`cut: ${name(e)} by ${name(a).slice(0, 40)}`)
          scrolled ||= scroll
          r = new DOMRect(x.l, x.t, x.r - x.l, x.b - x.t)
        }
      }
      if (!hidden) vis.push({ e, r })
    }
    for (let i = 0; i < vis.length; i++)
      for (let j = i + 1; j < vis.length; j++) {
        const [a, b] = [vis[i], vis[j]]
        if (a.e.contains(b.e) || b.e.contains(a.e)) continue
        const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left)
        const h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top)
        if (w > 1 && h > 1) bad.push(`overlap: ${name(a.e)} and ${name(b.e)}`)
      }
    // Step facts: the whole value shows, no ellipsis.
    for (const m of document.querySelectorAll('.meta > div')) if (m.scrollWidth > m.clientWidth + 1) bad.push(`clipped: ${name(m)}`)
    return bad
  }, ROWS)

// Step 501: a real name as `hubd init` writes it, in the narrowest tiles.
for (const [w, h] of [[743, 730], [960, 1080]]) {
  test(`Projects at ${w}x${h}: a long name reads in full, every column fits`, async ({ page }) => {
    await demoProjects(page, (rows) => ((rows[0].name = 'tinyml-bearing-fault'), rows))
    await page.setViewportSize({ width: w, height: h })
    await page.goto('/#/projects')
    const name = page.locator('.nm b', { hasText: 'tinyml-bearing-fault' })
    await expect(name).toBeVisible()
    expect(await name.evaluate((e) => e.getBoundingClientRect().width > 60 && e.scrollWidth <= e.clientWidth)).toBe(true)
    for (const sel of ['.lh', '.row']) {
      expect(await page.locator(sel).first().evaluate((e) => e.scrollWidth <= e.clientWidth), sel).toBe(true)
    }
  })
}

const SCREENS = ['chat', 'today', 'projects', 'projects/demo', 'steps/demo/102', 'review/demo/103', 'questions', 'settings']
for (const [w, h] of [[743, 730], [743, 540], [960, 540], [960, 1080], [1920, 1080]]) {
  for (const rail of [false, true]) {
    test(`every screen at ${w}x${h}${rail ? ' rail' : ''}: no overlap, no row cut, no page scroll`, async ({ page }) => {
      await demoProjects(page) // a dozen projects make Projects scroll the page: the demo's two fit
      await page.setViewportSize({ width: w, height: h })
      await page.goto('/#/today')
      await expect(page.locator('.body')).toBeVisible()
      if (rail) await page.keyboard.press('b')
      for (const s of SCREENS) {
        await page.goto(`/#/${s}`)
        await expect(page.locator('main')).toHaveAttribute('data-shown', `#/${s}`) // not the screen before
        await expect(page.locator(s === 'chat' ? 'main textarea' : 'main .ph').first()).toBeVisible() // the chat has no pane header
        expect(await layoutFaults(page), s).toEqual([])
        expect(await noPageScroll(page), s).toBe(true)
      }
    })
  }
}
