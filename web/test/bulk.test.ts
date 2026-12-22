import { test } from 'node:test'
import assert from 'node:assert/strict'
import { besideHint, lines, going, plan, startable } from '../src/bulk.ts'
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

test('a later sprint can be picked; the sprints with a todo step are listed lowest first', async () => {
  const { sprintsWithTodo } = await import('../src/bulk.ts')
  const steps = [st('1', { sprint: 2 }), st('2', { sprint: 3 }), st('3', { sprint: 2 }), st('4', { sprint: 1, state: 'done' })]
  assert.deepEqual(sprintsWithTodo(steps), [2, 3])
  assert.deepEqual(ids(plan(steps, 3).run), ['2'])
  assert.deepEqual(ids(plan(steps).run), ['1', '3'])
})

test('lines: every queue that goes or stopped, the normal one first', () => {
  const q = (over: object) => ({ queue: [], running: null, sprint: null, stopped: null, ...over })
  assert.deepEqual(lines(undefined), [])
  assert.deepEqual(lines(q({})), []) // an older hubd: no `parallel`
  const b = q({ parallel: { '3': q({ sprint: 3, running: '301' }), '4': q({ sprint: 4 }) } })
  assert.deepEqual(lines(b).map((l) => l.parallel), [3])
  assert.deepEqual(lines({ ...b, stopped: { step: '1', reason: 'x' } }).map((l) => l.parallel), [null, 3])
})

test('beside a queue only a parallel sprint can start; else say how to mark one', () => {
  const b = { queue: ['102'], running: '101', sprint: 1, stopped: null }
  const steps = [st('101', { state: 'doing' }), st('102'), st('201', { sprint: 2 })]
  assert.deepEqual(startable(b, steps, []), [])
  assert.match(besideHint(b, steps, []), /Sprint 2 is not parallel.*press m/)
  assert.deepEqual(startable(b, steps, [2]), [2])
  assert.equal(besideHint(b, steps, [2]), '')
  assert.match(besideHint(b, [...steps, st('202', { sprint: 2, state: 'done' })], []), /has started/)
  const both = { ...b, parallel: { '2': { queue: [], running: '201', sprint: 2, stopped: null } } }
  assert.deepEqual(startable(both, steps, [2]), [])
  assert.deepEqual(startable(undefined, steps, [2]), [1, 2])
})
