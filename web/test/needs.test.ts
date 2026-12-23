import assert from 'node:assert/strict'
import { test } from 'node:test'
import { plan } from '../src/bulk.ts'
import { whyParts, type Step } from '../src/steps.ts'
import { stopOf, type Card } from '../src/tomorrow.ts'
import { stateOf, type Lane } from '../src/now.ts'

const ids = (why: string, needs: string[]) => whyParts(why, needs).flatMap((p) => (p.id ? [p.id] : []))

test('the ids of blocked_why are cut out, the sprint number is not one', () => {
  const why = 'needs 1105 (todo); needs 1106 (done, not merged into sprint/11)'
  assert.deepEqual(ids(why, ['1105', '1106']), ['1105', '1106'])
  assert.deepEqual(ids(why, ['11', '1105']), ['1105'])
  assert.equal(whyParts(why, ['1105', '1106']).map((p) => p.text).join(''), why)
})

test('a need with no step is not a link', () => {
  assert.deepEqual(whyParts('needs 999, which does not exist', ['999']), [{ text: 'needs 999, which does not exist' }])
})

const step = (id: string, needs: string[] = [], why: string | null = null) =>
  ({ step: id, state: 'todo', sprint: 1, by: 'claude', blocked_by: needs, blocked_why: why }) as unknown as Step

test('a need queued before the step does not end the bulk list', () => {
  const p = plan([step('101'), step('102', ['101'], 'needs 101 (todo)')])
  assert.deepEqual([p.run.length, p.ender], [2, null])
})

test('a need outside the list ends it, with its part of the reason', () => {
  const p = plan([step('101'), step('102', ['101', '201'], 'needs 101 (todo); needs 201 (doing)'), step('103')])
  assert.deepEqual(p.run.map((s) => s.step), ['101'])
  assert.deepEqual([p.ender?.step.step, p.ender?.reason, p.ender?.blocked], ['102', 'needs 201 (doing)', true])
})

test('a goal at or behind a blocked step stops there, one before it does not', () => {
  const steps = [{ step: '101' }, { step: '102', blocked: 'needs 201 (todo)' }, { step: '103' }]
  const at = (goal: number) => stopOf({ goal, steps } as unknown as Card)?.step ?? null
  assert.deepEqual([at(0), at(1), at(2), at(3)], [null, null, '102', '102'])
})

test('a lane that waits on a need says so', () => {
  const lane = (state: string, needs: string | null) => ({ state, current: { needs } }) as unknown as Lane
  assert.equal(stateOf(lane('idle', 'needs 101 (doing)')).text, 'Waits for a step')
  assert.equal(stateOf(lane('outside shift', 'needs 101 (doing)')).text, 'Waits for a step')
  assert.equal(stateOf(lane('idle', null)).text, 'Idle')
})

test('a lane whose step waits for room looks neither running nor stopped', () => {
  const of = (state: string) => stateOf({ state, waiting: 'waiting for RAM', current: null } as unknown as Lane)
  assert.deepEqual(of('idle'), { text: 'Waiting for room', color: 'var(--m)', live: false })
  assert.equal(of('stopped').color, 'var(--r)')
  assert.equal(of('running').color, 'var(--b)')
})
