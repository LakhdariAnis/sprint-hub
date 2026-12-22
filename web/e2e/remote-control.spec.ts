import { mkdir, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, test } from '@playwright/test'

// Step 703. Its own project in the demo's throwaway vault.
let vault = ''

test.beforeAll(async ({ request }) => {
  vault = (await (await request.get('/health')).json()).vault
  const steps = join(vault, 'projects', 'rcctl', 'steps')
  await mkdir(steps, { recursive: true })
  await writeFile(join(vault, 'projects', 'rcctl', 'project.md'), '---\nname: rcctl\nmodel: haiku\nmerge: manual\n---\n')
  const step = (id: string, extra: string) => `---\nstep: ${id}\ntitle: RC ${id}\nstate: todo\nby: claude\n${extra}---\n\n## Runs\n`
  await writeFile(join(steps, '901.md'), step('901', ''))
  await writeFile(join(steps, '902.md'), step('902', 'remote_control: true\n'))
  await expect.poll(async () => (await request.get('/steps/rcctl/902')).status()).toBe(200)
})

test.afterAll(async () => {
  await rm(join(vault, 'projects', 'rcctl'), { recursive: true })
})

test('the Step screen mentions Remote Control only when it is on', async ({ page }) => {
  await page.goto('/#/steps/rcctl/901')
  await expect(page.getByRole('heading', { name: 'RC 901' })).toBeVisible()
  await expect(page.getByText('Remote Control')).toHaveCount(0)
  await page.goto('/#/steps/rcctl/902')
  await expect(page.getByText('Remote Control: on', { exact: true })).toBeVisible()
})
