import { readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1108: a bulk run is worked through on the Review page, down to the sprint's approve.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/1108'
let a: Awaited<ReturnType<typeof sprintProject>>
let b: Awaited<ReturnType<typeof sprintProject>>
let vault = ''

test.beforeAll(async ({ request }) => {
  const work = (n: string) => ({ file: `car-${n}.txt`, text: `the car turns left in step ${n}\nand stops at the wall\n` })
  a = await sprintProject(request, 'aa-act-a', ['9721', '9722', '9723'].map((id) => ({ id, title: `Car step ${id}`, work: work(id) })))
  b = await sprintProject(request, 'aa-act-b', [{ id: '9731', title: 'Reviewed on its own', work: work('9731') }], '', 'step')
  vault = (await (await request.get('/health')).json()).vault
  for (const id of ['9721', '9722', '9723']) await a.run(request, id)
  await b.run(request, '9731')
})
test.afterAll(async () => {
  await a.cleanup()
  await b.cleanup()
})

// The frontmatter on disk, as `9721: done checked`.
const disk = (ids = ['9721', '9722', '9723']) => async () => {
  const out = []
  for (const id of ids) {
    const front = (await readFile(join(vault, 'projects', 'aa-act-a', 'steps', `${id}.md`), 'utf8')).split('\n---')[0]
    out.push(`${id}: ${/^state: (\w+)/m.exec(front)![1]}${/^checked: \S/m.test(front) ? ' checked' : ''}`)
  }
  return out
}
const head = (page: Page) => page.locator('.pn h2 .id')
const row = (page: Page, id: string) => page.locator('.list .row', { has: page.locator('.id', { hasText: id }) })

test('y, c, y, u, y: the disk is right after each key; then approve the sprint from there', async ({ page, request }) => {
  await page.goto('/#/review')
  await row(page, '9721').click()
  await expect(head(page)).toHaveText('9721')
  await page.screenshot({ path: `${shots}/review-1440.png` })

  // d: the code is read only now, and d goes back.
  const asked: string[] = []
  page.on('request', (r) => r.url().endsWith('/diff') && asked.push(r.url()))
  await page.keyboard.press('j')
  await page.keyboard.press('k')
  expect(asked).toEqual([])
  await page.keyboard.press('d')
  await expect(page.locator('.rep .diff')).toContainText('the car turns left in step 9721')
  expect(asked).toHaveLength(1)
  await page.keyboard.press('z')
  await expect(page.locator('.rep .diff')).not.toContainText('the car turns left')
  await page.keyboard.press('z')
  await page.screenshot({ path: `${shots}/review-code-1440.png` })
  await page.keyboard.press('d')
  await expect(page.locator('.rep .diff')).toHaveCount(0)

  await page.keyboard.press('y')
  await expect.poll(disk()).toEqual(['9721: done checked', '9722: done', '9723: done'])
  await expect(head(page)).toHaveText('9722')

  await page.keyboard.press('c')
  const box = page.getByRole('textbox', { name: 'Review comment' })
  await expect(box).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(box).toHaveCount(0)
  await page.keyboard.press('c')
  await box.pressSequentially('Stop earlier, a hand before the wall.')
  await page.screenshot({ path: `${shots}/review-comment-1440.png` })
  await page.keyboard.press('Enter')
  await expect.poll(disk()).toEqual(['9721: done checked', '9722: changes', '9723: done'])
  expect(await readFile(join(vault, 'projects', 'aa-act-a', 'steps', '9722.md'), 'utf8')).toContain('a hand before the wall')
  await expect(head(page)).toHaveText('9723')

  await page.keyboard.press('y')
  await expect.poll(disk()).toEqual(['9721: done checked', '9722: changes', '9723: done checked'])
  await expect(page.getByRole('button', { name: 'Undo 9723' })).toBeVisible()
  await page.screenshot({ path: `${shots}/review-undo-1440.png` })
  await page.keyboard.press('u')
  await expect.poll(disk()).toEqual(['9721: done checked', '9722: changes', '9723: done'])
  await expect(head(page)).toHaveText('9723')
  await page.keyboard.press('y')
  await expect.poll(disk()).toEqual(['9721: done checked', '9722: changes', '9723: done checked'])
  await expect(page.locator('.list .row.go')).toHaveCount(0) // 9722 is not checked

  // Only 9722 runs again; checked, its sprint is ready.
  await a.run(request, '9722')
  await expect(row(page, '9722')).toBeVisible()
  await row(page, '9722').click()
  await page.keyboard.press('y')
  await expect.poll(disk()).toEqual(['9721: done checked', '9722: done checked', '9723: done checked'])
  await expect(page.locator('.list .row.go.f')).toHaveText(/Approve sprint/)
  await expect(page.locator('h1')).toContainText('1 to approve')
  await page.screenshot({ path: `${shots}/review-approve-1440.png` })
  await page.setViewportSize({ width: 743, height: 730 })
  await expect(page.getByRole('button', { name: 'Approve sprint ↵' })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(743)
  await page.screenshot({ path: `${shots}/review-approve-half.png` })
  await page.setViewportSize({ width: 1440, height: 900 })

  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/#\/projects\/aa-act-a\/sprints\/1\/review$/)
  await expect(page.getByText('3/3 steps merged')).toBeVisible() // loaded: before that `a` does nothing
  await page.keyboard.press('a')
  await expect(page.getByRole('dialog', { name: 'Approve sprint 1' })).toContainText('into main')
  await page.keyboard.press('Enter')
  await expect.poll(disk(), { timeout: 20_000 }).toEqual(['9721: approved checked', '9722: approved checked', '9723: approved checked'])
  await page.goto('/#/review')
  await expect(page.locator('h1')).toContainText('Review')
  await expect(page.locator('.list .row.go')).toHaveCount(0)
})

test('a review: step step: a approves it, at half screen', async ({ page }) => {
  await page.setViewportSize({ width: 743, height: 730 })
  await page.goto('/#/review')
  for (let i = 0; i < 20 && (await head(page).textContent()) !== '9731'; i++) await page.keyboard.press('j')
  await expect(head(page)).toHaveText('9731')
  await page.screenshot({ path: `${shots}/review-step-half.png` })
  await page.keyboard.press('c')
  await page.screenshot({ path: `${shots}/review-comment-half.png` })
  await page.keyboard.press('Escape')
  await page.keyboard.press('d')
  await expect(page.locator('.rep .diff')).toContainText('the car turns left in step 9731')
  await page.screenshot({ path: `${shots}/review-code-half.png` })
  await page.keyboard.press('a')
  await expect(page.getByText('Yes, approve')).toBeVisible()
  await page.screenshot({ path: `${shots}/review-confirm-half.png` })
  await page.keyboard.press('Escape')
  await expect(page.getByText('Yes, approve')).toHaveCount(0)
  await page.keyboard.press('a')
  await expect(page.getByText('Yes, approve')).toBeVisible()
  await page.keyboard.press('Enter')
  await expect.poll(() => b.git('log', '-1', '--format=%s', 'main')).toContain("Merge branch 'step/9731-s'")
  await expect(head(page)).not.toHaveText('9731')
})
