import { test } from 'node:test'
import assert from 'node:assert/strict'
import { build, fit, flip, lanes, move, ownText, payload, pillOf, setGoal, sum, toEnd, toggle, total, warning, noShiftLeft, opensOn, type Cand } from '../src/tomorrow.ts'

const cand = (project: string, n: number, over: Partial<Cand> = {}): Cand =>
  ({ project, name: project, sprint: 1, steps: Array.from({ length: n }, (_, i) => ({ step: `${i + 1}`, title: `t${i + 1}`, state: 'todo' })), minutes: 10, mode: null, goal: null, ...over })
const day = () => build([cand('a', 4), cand('b', 3), cand('c', 0)], { projects: [] })
const goal = (d: ReturnType<typeof day>, p: string) => d.cards.find((c) => c.project === p)!.goal

test('the goal stops at the last step and at the first one', () => {
  let d = setGoal(day(), 'a', 2)
  d = move(move(move(move(d, 'a', 1), 'a', 1), 'a', 1), 'a', 1)
  assert.equal(goal(d, 'a'), 4)
  d = move(move(move(move(move(d, 'a', -1), 'a', -1), 'a', -1), 'a', -1), 'a', -1)
  assert.equal(goal(d, 'a'), 1)
  assert.equal(goal(setGoal(day(), 'a', 99), 'a'), 4)
  assert.equal(goal(setGoal(day(), 'a', -3), 'a'), 1)
})
test('a project that is off does not move; e goes to the end of the sprint and turns it on', () => {
  assert.equal(goal(move(day(), 'a', 1), 'a'), 0)
  const d = toEnd(day(), 'b')
  assert.equal(goal(d, 'b'), 3)
  assert.deepEqual(d.order, ['b'])
})
test('off keeps the last goal, on comes back to it, and a first time it is the first step', () => {
  let d = toggle(setGoal(day(), 'a', 3), 'a')
  assert.equal(goal(d, 'a'), 0)
  assert.deepEqual(d.order, [])
  d = toggle(d, 'a')
  assert.equal(goal(d, 'a'), 3)
  assert.equal(goal(toggle(day(), 'b'), 'b'), 1)
})
test('a project without steps cannot be turned on', () => {
  assert.equal(toggle(day(), 'c').order.length, 0)
  assert.equal(setGoal(day(), 'c', 1).order.length, 0)
})
test('lanes follow the order the projects were turned on, as letters', () => {
  let d = toggle(toggle(day(), 'b'), 'a')
  assert.deepEqual(lanes(d).map((l) => [l.letter, l.card.project]), [['A', 'b'], ['B', 'a']])
  d = toggle(d, 'b')
  assert.deepEqual(lanes(d).map((l) => [l.letter, l.card.project]), [['A', 'a']])
})
test('sums: steps, minutes, sprint done; and the total', () => {
  const d = toEnd(setGoal(day(), 'a', 2), 'b')
  assert.deepEqual(sum(d.cards[0]), { steps: 2, minutes: 20, end: false })
  assert.deepEqual(sum(d.cards[1]), { steps: 3, minutes: 30, end: true })
  assert.deepEqual(total(d), { steps: 5, minutes: 50 })
})
test('three with me warns, alone does not count', () => {
  let d = build([cand('a', 2), cand('b', 2), cand('c', 2)], { projects: [] })
  for (const p of 'abc') d = toggle(d, p)
  assert.match(warning(d), /^3 projects with me/)
  assert.equal(warning(flip(d, 'c')), '')
})
test('a saved day loads; a goal no longer open loads as off; the payload names the goal step', () => {
  const d = build([cand('a', 4, { mode: 'alone', goal: '2' }), cand('b', 3)], { projects: [{ project: 'b', mode: 'alone', goal: '3' }, { project: 'a', mode: 'with-me', goal: '9' }] })
  assert.deepEqual(d.order, ['b'])
  assert.equal(d.cards[0].last, 2) // the goal of the last day
  assert.deepEqual(payload(d, { day: '10-19' }, { a: 1 }), { shifts: { day: '10-19' }, own_time: { a: 1 }, projects: [{ project: 'b', mode: 'alone', goal: '3' }] })
})
test('the fit line', () => {
  assert.equal(fit(4), 'light day')
  assert.equal(fit(15), 'your usual is 15 · fits')
  assert.equal(fit(19), 'more than your usual 15')
})

test('own-time pills: . is a half, 3 is 3+, a comma works as a point', () => {
  assert.deepEqual(['0', '.', ',', '1', '2', '3', '4'].map((k) => pillOf(k)?.v), [0, 0.5, 0.5, 1, 2, 3, undefined])
  assert.equal(ownText(3), '3+ h')
  assert.equal(ownText(0.5), '½ h')
})

test('the page opens on today until 05:00, then on tomorrow', () => {
  assert.deepEqual([0, 1, 4, 5, 14, 23].map((h) => opensOn(new Date(2026, 0, 1, h, 59))), [0, 0, 0, 1, 1, 1])
})
test('no shift left only when every shift on has ended', () => {
  const at = (h: number) => new Date(2026, 0, 1, h)
  assert.equal(noShiftLeft({ day: '10-19' }, at(18)), false)
  assert.equal(noShiftLeft({ day: '10-19' }, at(19)), true)
  assert.equal(noShiftLeft({ day: '10-19', night: '22-01' }, at(23)), false) // the night runs past midnight
  assert.equal(noShiftLeft({ day: '10-24' }, at(23)), false)
  assert.equal(noShiftLeft({}, at(23)), false) // a day off says so itself
})
