import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1603: the Usage screen. The demo's PC is made up (FakePc): every run and chat that lives takes a share of it.
test.describe.configure({ mode: 'serial' })
let project: Awaited<ReturnType<typeof sprintProject>>
let chat = ''

test.beforeAll(async ({ request }) => {
  project = await sprintProject(request, 'takes', [{ id: '9901', title: 'Move the gripper', tasks: 600 }])
  expect((await request.post('/steps/takes/9901/start')).status()).toBe(200)
  chat = (await (await request.post('/chats', { data: { project: 'takes', model: 'haiku', effort: 'low' } })).json()).id
  expect((await request.post(`/chats/${chat}/message`, { data: { text: 'how big is the arm' } })).status()).toBe(200)
})
test.afterAll(async ({ request }) => {
  await request.post('/steps/takes/9901/stop')
  await request.post(`/chats/${chat}/stop`)
  await project.cleanup()
})

const list = (page: Page) => page.getByRole('tree', { name: 'Who takes it' })
const sel = (page: Page) => list(page).locator('[role=treeitem].f')
const row = (page: Page, text: string | RegExp) => list(page).getByRole('treeitem').filter({ hasText: text })

// Keyboard only: to the top, then down to the row.
async function moveTo(page: Page, text: string | RegExp) {
  const n = await list(page).getByRole('treeitem').count()
  for (let i = 0; i < n; i++) await page.keyboard.press('k')
  for (let i = 0; i < n + 8; i++) { // from the account cards too
    if (await sel(page).filter({ hasText: text }).count()) return
    await page.keyboard.press('j')
  }
  await expect(sel(page)).toContainText(text)
}

// Opens Usage with `U` and unfolds the project, if it is not the biggest one, open already.
async function usage(page: Page) {
  await page.goto('/#/now')
  await expect(page.locator('main[data-shown="#/now"]')).toBeVisible()
  await page.keyboard.press('U')
  await expect(page.getByRole('heading', { name: 'Usage' })).toBeVisible()
  await expect(row(page, /^.?\s*takes/)).toBeVisible()
  await moveTo(page, /takes\s*1 step, 1 chat/)
  if ((await sel(page).getAttribute('aria-expanded')) === 'false') await page.keyboard.press(' ')
  await expect(row(page, '9901 Move the gripper')).toBeVisible()
}

test('U: accounts, the PC, and who takes it, down to the programs', async ({ page }) => {
  await usage(page)
  await expect(page.getByRole('region', { name: 'Claude accounts' })).toContainText(/claude.*62 %.*38 %.*personal.*84 %.*96 %/s)
  await expect(page.getByRole('region', { name: 'This PC' })).toContainText(/cpu\s*\d+ %.*ram\s*[\d.]+ GB.*heat\s*64°.*fan\s*3800.*disk\s*19 GB.*battery\s*81 %/s)
  await expect(page.getByRole('region', { name: 'Who takes it' })).toContainText(/runs [\d.]+ of [\d.]+ GB/)
  await expect(list(page).getByRole('treeitem').last()).toContainText('everything else')
  await expect(row(page, '9901 Move the gripper')).toContainText(/of 600 tasks.*GB.*%/s)
  await expect(row(page, 'python')).toHaveCount(0)
  await moveTo(page, '9901 Move the gripper')
  await page.keyboard.press(' ')
  await expect(row(page, 'python')).toHaveCount(1)
  await expect(row(page, 'python')).toContainText(/GB.*%/s)
  await page.keyboard.press(' ')
  await expect(row(page, 'python')).toHaveCount(0)
  await page.keyboard.press('?')
  await expect(page.getByRole('dialog', { name: 'Key help' })).toContainText('everything else')
  await page.keyboard.press('?')
  await expect(page.locator('footer.keys')).toContainText('stop, asks once')
})

test('Enter opens the run, the chat and the project; the palette opens the page', async ({ page }) => {
  await usage(page)
  await moveTo(page, '9901 Move the gripper')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/steps\/takes\/9901$/)
  await usage(page)
  await moveTo(page, /how big is the arm/)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(new RegExp(`#/chat/${chat}$`))
  await usage(page)
  await moveTo(page, /takes\s*1 step, 1 chat/)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/projects\/takes$/)
  await expect(page.locator('main[data-shown="#/projects/takes"]')).toBeVisible()
  await page.keyboard.press('Control+k')
  await page.keyboard.type('usage')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/usage$/)
})

test('x asks once and stops a run or a chat; the rest cannot be stopped', async ({ page, request }) => {
  await usage(page)
  const asks = page.getByRole('alertdialog')
  await moveTo(page, 'everything else')
  await page.keyboard.press('x')
  await expect(page.locator('footer.keys')).toContainText('cannot be stopped')
  await expect(asks).toHaveCount(0)
  await moveTo(page, /takes\s*1 step/)
  await page.keyboard.press('x')
  await expect(page.locator('footer.keys')).toContainText('Only a run or a chat can be stopped')
  await expect(asks).toHaveCount(0)

  await moveTo(page, '9901 Move the gripper')
  await page.keyboard.press('x')
  await expect(asks).toContainText('Stop step 9901?')
  await page.keyboard.press('n')
  await expect(asks).toHaveCount(0)
  expect((await project.step(request, '9901')).run_gone).toBeFalsy()
  await page.keyboard.press('x')
  await page.keyboard.press('y')
  await expect.poll(async () => (await project.step(request, '9901')).run_gone).toBe(true)
  await expect(row(page, '9901 Move the gripper')).toHaveCount(0)

  await moveTo(page, /how big is the arm/)
  await page.keyboard.press('x')
  await expect(asks).toContainText('Stop this chat?')
  await page.keyboard.press('Enter')
  await expect(row(page, /how big is the arm/)).toHaveCount(0)
})

// A list of its own: what hubd says can be changed here, and time moved.
const made = (names: string[]) => ({
  at: '', pc: { cpu: 40, cores: 8, ram: 8, ram_total: 16, heat: null, fan: null, disk: 5, battery: null, plugged: null },
  projects: names.map((p, i) => ({ project: p, ram: 8 - i / 10, cpu: 3, items: [{ kind: 'step', id: '1', title: `Step of ${p}`, ram: 1, cpu: 3, programs: [] }] })),
  other: { ram: 3, cpu: 5 },
})

test('the order holds while he moves, and the row stays in view at half screen', async ({ page }) => {
  let sent = made(['alpha', 'beta', 'gamma'])
  await page.route('**/events', (r) => r.abort())
  await page.route('**/resources', (r) => r.fulfill({ json: sent }))
  await page.clock.install()
  await page.setViewportSize({ width: 960, height: 760 })
  await page.goto('/#/usage')
  const names = () => list(page).locator('.nm').evaluateAll((es) => es.map((e) => [...e.childNodes].filter((n) => n.nodeType === 3).map((n) => n.textContent).join('').trim().split(' ')[0]))
  await expect.poll(names).toEqual(['alpha', '1', 'beta', 'gamma', 'everything'])
  await page.clock.runFor(5_000)
  await page.keyboard.press('j')
  await page.keyboard.press('j')
  await expect(sel(page)).toContainText('beta')
  sent = made(['gamma', 'beta', 'alpha'])
  await page.clock.runFor(6_000) // the next look, 6 s after his key
  await expect(row(page, 'gamma')).toContainText('8.0 GB')
  expect(await names()).toEqual(['alpha', '1', 'beta', 'gamma', 'everything'])
  await page.clock.runFor(5_000) // 11 s without a key
  await expect.poll(names).toEqual(['gamma', 'beta', 'alpha', '1', 'everything'])
  await expect(sel(page)).toContainText('beta')

  sent = made(Array.from({ length: 30 }, (_, i) => `p${i}`))
  await page.clock.runFor(30_000)
  await expect(row(page, 'p29')).toHaveCount(1)
  for (let i = 0; i < 35; i++) await page.keyboard.press('j')
  await expect(sel(page)).toContainText('everything else')
  await expect(sel(page)).toBeInViewport()
  for (let i = 0; i < 20; i++) await page.keyboard.press('k')
  await expect(sel(page)).toBeInViewport()
  for (const width of [960, 640]) {
    await page.setViewportSize({ width, height: 760 })
    expect(await page.evaluate(() => [...document.querySelectorAll('main, .page, .tree')].filter((e) => e.scrollWidth > e.clientWidth).length)).toBe(0)
  }
})
