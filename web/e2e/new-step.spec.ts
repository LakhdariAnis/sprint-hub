import { expect, test, type Page } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1114: `n` on a project writes a new step in a chat. FakeChat writes the spec and the command, each after a card.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/1114'
const sizes = [[1440, 900], [743, 730]]
const NAME = 'aa-newstep'
const ASK = 'Use the new-sprint-step skill to write a new step of sprint 1. The step should: '
let p: Awaited<ReturnType<typeof sprintProject>>

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, NAME, [{ id: '100', title: 'Read the sensor' }])
})
test.afterAll(async () => p.cleanup())

const shoot = async (page: Page, name: string) => {
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await page.screenshot({ path: `${shots}/${name}-${width}.png` })
  }
  await page.setViewportSize({ width: 1440, height: 900 })
}

for (const [id, says, tail] of [['101', 'Beep at the wall', ''], ['102', 'Blink on start', ' (command first)']]) {
  test(`n, say it, allow the writes: step ${id} is in the list with its model${tail}`, async ({ page }) => {
    await page.goto(`/#/projects/${NAME}`)
    await expect(page.locator('.lr.grid')).not.toHaveCount(0)
    await page.keyboard.press('n')
    const box = page.getByRole('textbox', { name: 'Message' })
    await expect(box).toHaveValue(ASK) // no stray `n`, no form
    await expect(box).toBeFocused()
    expect(await box.evaluate((b: HTMLTextAreaElement) => [b.selectionStart, b.value.length])).toEqual([ASK.length, ASK.length])
    await box.pressSequentially(says + tail)
    if (id === '101') await shoot(page, 'ask')
    await box.press('Enter')
    const card = page.getByText('Claude waits.')
    for (const n of [1, 2]) {
      await expect(page.locator('.dim[role=status]', { hasText: 'Allowed' })).toHaveCount(n - 1)
      await expect(card).toBeVisible()
      if (id === '101' && n === 1) await shoot(page, 'card')
      await page.keyboard.press('a')
    }
    const link = page.locator('.made a')
    await expect(link).toHaveText(`${id} · ${says}${tail}`.replace(' (command first)', ''))
    if (id === '101') await shoot(page, 'link')
    // The line comes from the chat's own tool calls, so a reload keeps it.
    await page.reload()
    await expect(link).toHaveCount(1)
    await link.click()
    await expect(page).toHaveURL(new RegExp(`${NAME}/${id}$`))
    // Back on the project: in the list, no reload, with the command's model.
    await page.keyboard.press('Escape')
    const row = page.locator('.lr.grid', { hasText: says })
    await expect(row).toBeVisible()
    await row.click()
    await expect(page.locator('.pv .st')).toContainText('haiku')
    await expect(page.locator('.pv .tm')).toContainText('planned 1 h')
    await shoot(page, `list-${id}`)
  })
}

test('n elsewhere still opens an empty chat', async ({ page }) => {
  await page.goto(`/#/projects/${NAME}`)
  await expect(page.locator('.lr.grid')).toHaveCount(3)
  await page.keyboard.press('n')
  const box = page.getByRole('textbox', { name: 'Message' })
  await expect(box).toHaveValue(ASK)
  await page.goto('/#/now')
  await expect(page.locator('h1, header').first()).toBeVisible()
  await page.keyboard.press('Escape')
  await page.keyboard.press('n')
  await expect(page).toHaveURL(/#\/chat$/)
  await expect(box).toHaveValue('')
})
