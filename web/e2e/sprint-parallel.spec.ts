import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project.ts'

// Step 1204, by keyboard: mark sprint 2 parallel, start both queues, stop one, the other goes on.
// Nothing on the page is cut off at its right edge.
const fits = (page: Page) => expect.poll(() => page.evaluate(() => [...document.querySelectorAll('.bulk, .par, .box, .ph')].every((e) => e.scrollWidth <= e.clientWidth + 1 && e.getBoundingClientRect().right <= innerWidth))).toBe(true)

for (const [width, height] of [[1440, 900], [743, 730]]) {
  test(`mark, start both, stop one, the other goes on (${width}x${height})`, async ({ page, request }) => {
    await page.setViewportSize({ width, height })
    // A project per size: hubd keeps a parallel sprint's folder and queue by name.
    const name = `twin${width}`
    const twin = await sprintProject(request, name, [{ id: '1091', tasks: 24 }, { id: '1092' }, { id: '2091', sprint: 2, tasks: 24 }, { id: '2092', sprint: 2 }])
    await page.goto(`/#/projects/${name}`)
    await expect(page.getByRole('button', { name: 'Sprint 2' })).toBeVisible()
    const panel = page.getByRole('dialog', { name: 'Bulk run' })
    const lines = page.getByRole('status').filter({ hasText: 'Bulk' })

    // Start sprint 1, then B again: sprint 2 is not parallel, so the question says how to mark it.
    await page.keyboard.press('B')
    await expect(panel).toBeVisible()
    await page.keyboard.press('Enter')
    await expect(panel).toBeHidden() // the line can show before hubd's answer closes the panel
    await expect(lines).toHaveText(/Bulk: 1091 · next 1092/)
    await page.keyboard.press('B')
    await expect(page.getByRole('alertdialog')).toContainText('Sprint 2 is not parallel. To run it beside this queue, mark it first: select it on this page and press m.')
    await page.screenshot({ path: `test-results/parallel-hint-${width}.png` })
    await page.keyboard.press('n')

    // A started sprint cannot change, and the page says why.
    await page.keyboard.press('m')
    await expect(page.getByText(/sprint 1 has started \(step 1091 is doing\)/)).toBeVisible()

    // h to the sprint column, j to sprint 2, m marks it, l back to the steps.
    await page.keyboard.press('h')
    await page.keyboard.press('j')
    await page.keyboard.press('m')
    await expect(page.locator('.ph .par')).toHaveText('parallel')
    await fits(page)

    await page.keyboard.press('B')
    await expect(panel).toContainText('Sprint 2 (parallel)')
    await expect(panel).toContainText('Sprint 1 has a queue going')
    await fits(page)
    await page.screenshot({ path: `test-results/parallel-panel-${width}.png` })
    await page.keyboard.press('Enter')

    await expect(panel).toBeHidden()
    await expect(lines).toHaveText([/Bulk sprint 1: 1091 · next 1092/, /Bulk sprint 2: 2091 · next 2092/])
    await fits(page)
    await expect(page.getByText('hubd is not running')).toHaveCount(0)
    await page.screenshot({ path: `test-results/parallel-both-${width}.png` })

    // x asks which one; 1 is the normal queue. Its running step goes on, sprint 2 still has its next one.
    await page.keyboard.press('x')
    await expect(page.getByRole('alertdialog', { name: `Stop which queue of ${name}?` })).toBeVisible()
    await page.screenshot({ path: `test-results/parallel-stop-${width}.png` })
    await page.keyboard.press('1')
    await expect(lines).toHaveText([/Bulk sprint 1: 1091 · next none/, /Bulk sprint 2: 2091 · next 2092/])
    await expect(lines).toHaveText([/Bulk sprint 2: 2092 · next none/], { timeout: 30_000 })
    await expect(lines).toHaveCount(0, { timeout: 30_000 })
    expect((await twin.step(request, '2092')).state).toBe('done')
    expect((await twin.step(request, '1092')).state).toBe('todo')
    await twin.cleanup()
  })
}
