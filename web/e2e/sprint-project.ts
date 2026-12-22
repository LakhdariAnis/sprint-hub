import { execFileSync } from 'node:child_process'
import { mkdir, rm, writeFile } from 'node:fs/promises'
import { join } from 'node:path'
import { expect, type APIRequestContext } from '@playwright/test'

// Step 814a: a `review: sprint` project of one spec's own in the demo's throwaway vault, so no spec races
// another (or loop.spec) on the demo's steps. A real git repo, its `main` tracking a bare remote, sprint 1 current.
export type StepDef = {
  id: string
  title?: string
  tasks?: number // FakeRunner ticks one every 0.5 s
  needs?: string[] // the steps it waits for (1112)
  sprint?: number // default 1; a higher one gets its row in the sprint table
  spec?: string // more spec lines above `## Tasks`, e.g. `Bulk: no — <why>`
  // The step branch made before the run, with this one commit: what Claude would have committed during it.
  work?: { file: string; text: string }
}

const README = '# P\n\n## Sprints\n\n| Sprint | Track | Week | Version | Goal | Planned | Actual | Status |\n|---|---|---|---|---|---|---|---|\n| 1 | personal | 2026-W49 | 0.2.0 | Core | 10 h | | current |\n'
const run = (cwd: string, args: string[]) => execFileSync('git', args, { cwd, encoding: 'utf8' }).trim()

export async function sprintProject(request: APIRequestContext, name: string, steps: StepDef[], front = '', review = 'sprint') {
  const vault: string = (await (await request.get('/health')).json()).vault
  const repo = join(vault, `${name}-repo`)
  const bare = join(vault, 'remotes', `${name}.git`)
  const git = (...args: string[]) => run(repo, args)
  await mkdir(join(repo, 'sprint'), { recursive: true })
  await mkdir(join(vault, 'projects', name, 'steps'), { recursive: true })
  await writeFile(join(repo, '.gitignore'), 'sprint/\n')
  const later = [...new Set(steps.map((s) => s.sprint ?? 1))].filter((n) => n > 1)
  await writeFile(join(repo, 'sprint', 'README.md'), README + later.map((n) => `| ${n} | personal | TBD | 0.2.0 | Later | 10 h | | planned |\n`).join(''))
  await writeFile(join(repo, 'base.txt'), 'base\n')
  git('init', '-q', '-b', 'main')
  git('config', 'user.name', 'e2e')
  git('config', 'user.email', 'e2e@hubd.invalid')
  git('add', '.')
  git('commit', '-q', '-m', 'base')
  run(vault, ['clone', '-q', '--bare', repo, bare])
  git('remote', 'add', 'origin', bare)
  git('fetch', '-q', 'origin')
  git('branch', '-q', '-u', 'origin/main', 'main')
  for (const s of steps) {
    const tasks = Array.from({ length: s.tasks ?? 2 }, (_, i) => `- Task ${i + 1} of ${s.id}\n`).join('')
    await writeFile(join(repo, 'sprint', `${s.id}-s.md`), `# Step ${s.id} — ${s.title ?? `Step ${s.id}`}\n\n${s.spec ?? ''}## Tasks\n${tasks}`)
    await writeFile(join(vault, 'projects', name, 'steps', `${s.id}.md`), `---\nstep: ${s.id}\ntitle: ${s.title ?? `Step ${s.id}`}\nstate: todo\nby: claude\nsprint: ${s.sprint ?? 1}\n${s.needs ? `needs: [${s.needs.join(', ')}]\n` : ''}---\n\n## Runs\n\n## Review\nverdict:\ncomment:\n`)
    if (s.work) {
      git('checkout', '-q', '-b', `step/${s.id}-s`)
      await writeFile(join(repo, s.work.file), s.work.text)
      git('add', s.work.file)
      git('commit', '-q', '-m', `step ${s.id}: ${s.work.file}`)
      git('checkout', '-q', 'main')
    }
  }
  await writeFile(join(vault, 'projects', name, 'project.md'), `---\nname: ${name}\nrepo: ${name}-repo\nmodel: haiku\nmerge: manual\nreview: ${review}\n${front}---\n`)
  await expect.poll(async () => (await (await request.get(`/projects/${name}/steps`)).json()).length).toBe(steps.length)

  return {
    repo,
    git,
    remote: (...args: string[]) => run(bare, args),
    // The step as hubd has it; `request` is the test's own (the beforeAll one is gone by then).
    step: async (request: APIRequestContext, id: string) => (await (await request.get(`/projects/${name}/steps`)).json()).find((s: { step: string }) => s.step === id),
    // Start a step through the API and wait for its fake run to end, for the steps a spec only needs done.
    run: async (request: APIRequestContext, id: string) => {
      expect((await request.post(`/steps/${name}/${id}/start`)).status()).toBe(200)
      await expect.poll(async () => (await (await request.get(`/projects/${name}/steps`)).json()).find((s: { step: string }) => s.step === id).state, { timeout: 20_000 }).toBe('done')
    },
    cleanup: async () => {
      for (const dir of [join(vault, 'projects', name), repo, bare]) await rm(dir, { recursive: true, force: true })
    },
  }
}
