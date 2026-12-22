import { test } from 'node:test'
import assert from 'node:assert/strict'
import { splitNeeds, toReview } from '../src/review.ts'
import type { Step } from '../src/steps.ts'

const st = (project: string, step: string, over: Partial<Step> = {}): Step =>
  ({ project, step, title: step, state: 'done', by: 'claude', model: null, branch: null, sprint: 1, runs: [], tasks: [], questions: [], ...over })
const flat = (s: Step[], archived?: string[]) => toReview(s, archived).map((g) => `${g.project}/${g.sprint}: ${g.steps.map((x) => x.step).join(' ')}`)

test('done and not checked, by project, sprint and step order', () => {
  assert.deepEqual(flat([st('b', '1102', { sprint: 11 }), st('a', '911b', { sprint: 9 }), st('b', '309', { sprint: 3 }), st('a', '90', { sprint: 9 }), st('b', '1101', { sprint: 11 })]), ['a/9: 90 911b', 'b/3: 309', 'b/11: 1101 1102'])
})
test('checked, not done and archived steps are left out', () => {
  assert.deepEqual(flat([st('a', '1', { checked: '2026-12-22T10:00:00' }), st('a', '2', { state: 'approved' }), st('a', '3', { state: 'changes' }), st('old', '4')], ['old']), [])
})
test('the Needs from you part is cut out; "Nothing." asks nothing', () => {
  const r = splitNeeds('# t\n\n## Needs from you\n- Keep it? Yes.\n\n## Details\nx')
  assert.equal(r.needs, '## Needs from you\n- Keep it? Yes.\n')
  assert.equal(r.before + '\n' + r.needs + '\n' + r.after, '# t\n\n## Needs from you\n- Keep it? Yes.\n\n## Details\nx')
  assert.equal(r.has, true)
  for (const none of ['Nothing.', '', '- None.']) assert.equal(splitNeeds(`## Needs from you\n${none}\n## Details`).has, false)
  assert.equal(splitNeeds('## Details\n```\n## Needs from you\nx\n```').has, false)
})
