import { writeFile, readFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test, type APIRequestContext } from '@playwright/test'
import { sprintProject } from './sprint-project'

// Step 1113: a step that cannot start says which step it waits for. 9852 needs 9851.
test.describe.configure({ mode: 'serial' })
const shots = '../sprint/shots/1113'
const sizes = [[1440, 900], [743, 730]]
const NAME = 'aa-needs'
let p: Awaited<ReturnType<typeof sprintProject>>

async function needs(request: APIRequestContext, id: string, list: string) {
  const vault: string = (await (await request.get('/health')).json()).vault
  const file = join(vault, 'projects', NAME, 'steps', `${id}.md`)
  await writeFile(file, (await readFile(file, 'utf8')).replace('by: claude\n', `by: claude\nneeds: [${list}]\n`))
  await expect.poll(async () => (await p.step(request, id)).blocked_by).toEqual([list])
}

test.beforeAll(async ({ request }) => {
  p = await sprintProject(request, NAME, [{ id: '9851', title: 'Read the sensor' }, { id: '9852', title: 'Stop at the wall' }])
  await needs(request, '9852', '9851')
})
test.afterAll(async () => p.cleanup())

test('Project list: the blocked step is dimmed and says what it needs', async ({ page }) => {
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await page.goto(`/#/projects/${NAME}`)
    const rows = page.locator('.lr.grid')
    await expect(rows.nth(1)).toHaveClass(/blocked/)
    await expect(rows.nth(1).locator('.wait')).toHaveText('needs 9851')
    await expect(rows.nth(0).locator('.wait')).toHaveCount(0)
    await page.screenshot({ path: `${shots}/project-${width}.png` })
  }
})

test('Step page: Start is off and says why, the id is a link', async ({ page }) => {
  for (const [width, height] of sizes) {
    await page.setViewportSize({ width, height })
    await page.goto(`/#/steps/${NAME}/9852`)
    await expect(page.getByRole('button', { name: /Start/ })).toBeDisabled()
    await expect(page.getByRole('note')).toHaveText('9852 cannot start: needs 9851 (todo)')
    await page.keyboard.press('s')
    await expect(page.getByText('9852 cannot start: needs 9851 (todo)')).toHaveCount(2)
    await page.screenshot({ path: `${shots}/step-${width}.png` })
    await page.getByRole('note').getByRole('link', { name: '9851' }).click()
    await expect(page).toHaveURL(new RegExp(`${NAME}/9851$`))
    await expect(page.getByRole('button', { name: /Start/ })).toBeEnabled()
    await expect(page.getByRole('note')).toHaveCount(0)
  }
  expect((await p.step(page.request, '9852')).state).toBe('todo')
})
