import { test } from 'node:test'
import assert from 'node:assert/strict'
import { going, plan } from '../src/bulk.ts'
import type { Step } from '../src/steps.ts'

const st = (step: string, over: Partial<Step> = {}): Step =>
  ({ project: 'p', step, title: step, state: 'todo', by: 'claude', model: null, branch: null, sprint: 1, runs: [], tasks: [], questions: [], ...over })
const ids = (s: Step[]) => s.map((x) => x.step)

test('runs the todo steps of the lowest sprint in id order, up to the first Bulk: no', () => {
  const p = plan([st('803'), st('1002', { sprint: 2 }), st('1001'), st('90'), st('804', { bulk_no: 'discussion' }), st('805')])
  assert.deepEqual(ids(p.run), ['90', '803'])
  assert.equal(p.ender?.step.step, '804')
  assert.equal(p.ender?.reason, 'discussion')
})
test('a by: me step ends the list too; no ender when every step may run', () => {
  assert.equal(plan([st('1'), st('2', { by: 'me' })]).ender?.reason, 'by: me, Anis ticks it')
  assert.equal(plan([st('1'), st('2')]).ender, null)
})
test('steps not todo or with no sprint are left out', () => {
  assert.deepEqual(plan([st('1', { state: 'done' }), st('2', { sprint: null })]).run, [])
})
test('a queue goes while a step runs or steps wait', () => {
  assert.equal(going(undefined), false)
  assert.equal(going({ queue: [], running: null, sprint: 1, stopped: null }), false)
  assert.equal(going({ queue: ['2'], running: null, sprint: 1, stopped: null }), true)
  assert.equal(going({ queue: [], running: '1', sprint: 1, stopped: null }), true)
})
