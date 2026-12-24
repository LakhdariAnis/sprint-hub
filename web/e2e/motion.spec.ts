import { mkdir, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 910: motion and polish. Four projects of its own (long names, 6 questions waiting) in the demo's vault; today's plan is
// swapped while the spec runs and put back at the end. Screenshots go to sprint/shots/910 as `<SHOT_TAG>-<name>.png`.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/910'
const tag = process.env.SHOT_TAG ?? 'after'
const today = () => new Date().toLocaleDateString('sv')
const DAY = '2031-04-05'
const LONG = 'motion-a-project-with-a-very-long-name-that-keeps-going-on-and-on'
const TITLE = 'A step whose title is long enough to need an ellipsis on a narrow lane card'
let cleanups: (() => Promise<void>)[] = []
let before: Record<string, unknown> = {}

test.beforeAll(async ({ request }) => {
  before = await (await request.get(`/days/${today()}`)).json()
  const a = await sprintProject(request, LONG, [{ id: '9901', title: TITLE, tasks: 6 }, { id: '9902', title: TITLE, tasks: 6 }])
  const b = await sprintProject(request, 'motion-b', [{ id: '9911', tasks: 16 }, { id: '9912', tasks: 16 }])
  const c = await sprintProject(request, 'motion-c', [{ id: '9921', tasks: 4 }, { id: '9922', tasks: 4 }])
  const d = await sprintProject(request, 'motion-d', [{ id: '9931', tasks: 600 }, { id: '9932', tasks: 16 }, ...[1, 2, 3, 4, 5, 6].map((i) => ({ id: `994${i}`, title: TITLE, tasks: i === 1 ? 24 : 2 }))])
  cleanups.push(a.cleanup, b.cleanup, c.cleanup, d.cleanup)
  // Six open questions on one running step: six Needs you items.
  await mkdir(join(d.repo, 'sprint', 'questions'), { recursive: true })
  await writeFile(join(d.repo, 'sprint', 'questions', '9941.md'), '# Step 9941\n- [ ] A new question arrives while you watch?\n') // shown once 9941 runs
  const asks = [1, 2, 3, 4, 5, 6].map((i) => `- [ ] Question ${i}: which one of the two, and why do we need to know this early?\n`).join('')
  await writeFile(join(d.repo, 'sprint', 'questions', '9931.md'), `# Step 9931\n${asks}`)
  const plan = {
    shifts: { day: '0-24' },
    projects: [{ project: LONG, mode: 'with-me', goal: '9902' }, { project: 'motion-b', mode: 'alone', goal: '9912' }, { project: 'motion-c', mode: 'with-me', goal: '9922' }, { project: 'motion-d', mode: 'alone', goal: '9932' }],
  }
  expect((await request.put(`/days/${today()}`, { data: plan })).status()).toBe(200)
  expect((await request.put(`/days/${DAY}`, { data: { ...plan, shifts: { day: '9-17', night: '21-1' } } })).status()).toBe(200)
})
test.afterAll(async ({ request }) => {
  await request.post(`/days/${today()}/stop`)
  const projects = (before.projects as { project: string; mode: string; goal: string }[]).map(({ project, mode, goal }) => ({ project, mode, goal }))
  expect((await request.put(`/days/${today()}`, { data: { shifts: before.shifts, own_time: before.own_time, projects } })).status()).toBe(200)
  await request.delete(`/days/${DAY}`).catch(() => {})
  for (const c of cleanups) await c()
})

const SIZES = [{ w: 1440, h: 900 }, { w: 743, h: 730 }]
// Now with the day started, whatever an earlier spec left.
async function nowStarted(page: Page) {
  await page.goto('/#/now')
  const start = page.getByRole('button', { name: /Start the day/ })
  await expect(start.or(page.getByRole('article', { name: /^Lane A:/ }))).toBeVisible()
  if (await start.count()) await page.keyboard.press('Enter')
  const d = page.getByRole('article', { name: /^Lane D:/ })
  await expect(d).toBeVisible()
  // An earlier spec may have stopped the day's lanes: start them again.
  if (/Idle|Stopped/.test((await d.textContent()) ?? '')) {
    expect((await page.request.post(`/days/${today()}/start`)).status()).toBe(200)
    await expect(d).toContainText(/running|Asks you/i)
  }
}
const snap = (page: Page, name: string) => page.screenshot({ path: `${shots}/${tag}-${name}.png` })

for (const reduce of [false, true]) {
  for (const { w, h } of SIZES) {
    test(`screens at ${w}x${h}, reduced motion ${reduce ? 'on' : 'off'}`, async ({ browser, baseURL }) => {
      const ctx = await browser.newContext({ baseURL, viewport: { width: w, height: h }, reducedMotion: reduce ? 'reduce' : 'no-preference' })
      const page = await ctx.newPage()
      const name = `${w}-${reduce ? 'reduced' : 'motion'}`
      await page.goto(`/#/tomorrow/${DAY}`)
      await expect(page.getByRole('article', { name: LONG, exact: true })).toBeVisible()
      await page.keyboard.press('ArrowDown')
      await snap(page, `tomorrow-${name}`)
      await page.goto('/#/now')
      const start = page.getByRole('button', { name: /Start the day/ })
      await expect(start.or(page.getByRole('article', { name: /^Lane A:/ }))).toBeVisible()
      if (await start.count()) {
        await snap(page, `now-before-start-${name}`)
        await page.keyboard.press('Enter')
      }
      await expect(page.getByRole('article', { name: /^Lane D:/ })).toBeVisible()
      await expect(page.getByRole('complementary', { name: 'Needs you' })).toBeVisible()
      await page.waitForTimeout(400)
      await snap(page, `now-${name}`)
      await ctx.close()
    })
  }
}

test('reduced motion: no transition, no animation, no smooth scroll', async ({ browser, baseURL }) => {
  const ctx = await browser.newContext({ baseURL, reducedMotion: 'reduce' })
  const page = await ctx.newPage()
  await nowStarted(page)
  const style = (sel: string, prop: string) => page.locator(sel).first().evaluate((el, p) => getComputedStyle(el).getPropertyValue(p), prop)
  for (const sel of ['.lane', '.ni', '.arc', '.pulse', '.tag']) expect(await style(sel, 'transition-duration'), sel).toMatch(/^0s(, 0s)*$/)
  expect(await style('.pulse', 'animation-name')).toBe('none')
  await page.goto(`/#/tomorrow/${DAY}`)
  await expect(page.getByRole('article', { name: LONG, exact: true })).toBeVisible()
  for (const sel of ['.card', '.st', '.knob', '.tag']) expect(await style(sel, 'transition-duration'), sel).toMatch(/^0s(, 0s)*$/)
  await ctx.close()
})

test('long names end in an ellipsis and carry the full name on hover', async ({ page }) => {
  await nowStarted(page)
  const nm = page.locator('.lane .nm', { hasText: LONG.slice(0, 20) })
  await expect(nm).toHaveAttribute('title', LONG)
  expect(await nm.evaluate((el) => el.scrollWidth > el.clientWidth && getComputedStyle(el).textOverflow === 'ellipsis')).toBe(true)
  // A short window: the panel scrolls inside itself and stays inside the window.
  await page.setViewportSize({ width: 1280, height: 480 })
  await expect(page.locator('.side .ni').nth(2)).toBeVisible()
  const list = page.locator('.side .list')
  expect(await list.evaluate((el) => el.scrollHeight > el.clientHeight)).toBe(true)
  expect(await page.locator('.side').evaluate((el) => el.getBoundingClientRect().bottom <= innerHeight)).toBe(true)
})

test('video: a goal moves on Tomorrow, a Needs you item arrives on Now', async ({ browser, baseURL }) => {
  const ctx = await browser.newContext({ baseURL, viewport: { width: 1440, height: 900 }, recordVideo: { dir: `${shots}/video`, size: { width: 1440, height: 900 } } })
  const page = await ctx.newPage()
  await page.goto(`/#/tomorrow/${DAY}`)
  await expect(page.getByRole('article', { name: LONG, exact: true })).toBeVisible()
  for (const k of ['ArrowDown', 'ArrowUp', 'ArrowRight', 'ArrowDown', 'ArrowLeft', 'e', 'ArrowUp']) {
    await page.keyboard.press(k)
    await page.waitForTimeout(450)
  }
  await page.keyboard.press('Enter') // save, so leaving does not ask
  await expect(page.locator('.where')).toContainText('Saves')
  await page.evaluate(() => (location.hash = '#/now'))
  await expect(page.getByRole('article', { name: /^Lane B:/ })).toBeVisible()
  const items = page.locator('.side .ni')
  const n = await items.count()
  expect((await page.request.post('/steps/motion-d/9941/start')).status()).toBe(200)
  await expect(items).toHaveCount(n + 1, { timeout: 30_000 })
  await page.waitForTimeout(900)
  await ctx.close()
})

// 1606: the specs run with motion off (playwright.config.ts), these turn it on. Times are stretched so a move can be caught under way.
test('a page slides in, a dialog comes from below, and the next key ends both', async ({ browser, baseURL }) => {
  const ctx = await browser.newContext({ baseURL, reducedMotion: 'no-preference' })
  const page = await ctx.newPage()
  await nowStarted(page)
  await page.addStyleTag({ content: ':root { --t-fast: 20s; --t-move: 20s; --t-slow: 20s; }' })
  // The moves under way, without the loops: the element's tag or first class.
  const moving = () => page.evaluate(() => document.getAnimations().filter((a) => a.playState === 'running' && a.effect!.getComputedTiming().endTime !== Infinity)
    .map((a) => { const t = (a.effect as KeyframeEffect).target!; return t.tagName === 'MAIN' ? 'MAIN' : t.classList[0] }))
  await page.keyboard.press('4')
  await expect(page.locator('main')).toHaveAttribute('data-shown', '#/projects')
  await expect.poll(moving).toContain('MAIN')
  await page.keyboard.press('Shift')
  expect(await moving()).toEqual([])
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' })).toBeVisible()
  await expect.poll(moving).toContain('box')
  await page.keyboard.press('Shift')
  expect(await moving()).toEqual([])
  await page.keyboard.press('Escape')
  // A step that starts flashes its row, a sent message slides in.
  cleanups.push((await sprintProject(page.request, 'motion-e', [{ id: '9951', tasks: 8 }])).cleanup)
  await page.evaluate(() => (location.hash = '#/projects/motion-e'))
  await expect(page.locator('.lr.grid.row').first()).toBeVisible()
  await page.keyboard.press('Shift')
  expect((await page.request.post('/steps/motion-e/9951/start')).status()).toBe(200)
  await expect.poll(moving, { timeout: 20_000 }).toContain('lr')
  await page.evaluate(() => (location.hash = '#/chat'))
  await expect(page.getByRole('textbox', { name: 'Message' })).toBeVisible()
  await page.keyboard.press('i')
  await page.keyboard.type('hello')
  await page.keyboard.press('Enter')
  await expect.poll(moving).toContain('me')
  // hubd keeps 3 Claude processes at most: this one must not take a place from the specs that follow.
  await expect(page).toHaveURL(/#\/chat\/./)
  await page.request.post(`/chats/${page.url().split('/').at(-1)}/stop`)
  await ctx.close()
})

test('reduced motion: a page and a dialog open with no move', async ({ page }) => {
  await nowStarted(page)
  await page.keyboard.press('4')
  await expect(page.locator('main')).toHaveAttribute('data-shown', '#/projects')
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' })).toBeVisible()
  expect(await page.evaluate(() => document.getAnimations().filter((a) => a.effect!.getComputedTiming().endTime !== 0).length)).toBe(0)
})
