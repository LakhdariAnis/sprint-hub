import assert from 'node:assert/strict'
import { test } from 'node:test'
import { shownOf, startsOf, wordsOf, type Account, type Limit } from '../src/usage.ts'

const NOW = new Date(2026, 11, 24, 15, 0).getTime()
const at = (min: number) => new Date(NOW + min * 60_000).toISOString()
const limit = (percent: number, min: number | null): Limit => ({ percent, level: 'ok', resets_at: min === null ? null : at(min) })
const account = (a: Partial<Account>): Account => ({ account: 'claude', five_hour: limit(62, 100), week: limit(38, 3 * 1440), at: at(-2), why: null, ...a })

test('a fresh number is not old, and has no reason', () => {
  const s = shownOf(account({}), NOW)
  assert.deepEqual([s.five?.percent, s.week?.percent, s.old, s.why], [62, 38, false, null])
})

test('after two missed looks the number says its age', () => {
  assert.equal(shownOf(account({ at: at(-10) }), NOW).old, false)
  const old = (min: number) => (({ old, age }) => [old, age])(shownOf(account({ at: at(-min) }), NOW))
  assert.deepEqual([old(12), old(180), old(4320)], [[true, '12 min'], [true, '3 h'], [true, '3 days']])
})

test('no number: never 0, no age, and hubd’s reason', () => {
  const none = account({ five_hour: null, week: null, at: null, why: 'Claude could not get it' })
  assert.deepEqual(shownOf(none, NOW), { five: null, week: null, why: 'Claude could not get it', age: '0 min', old: false })
  assert.equal(wordsOf(none, NOW), 'Claude account claude: 5 hours not known · week not known · Claude could not get it')
})

test('a limit that started again while hubd is down is not known', () => {
  const s = shownOf(account({ five_hour: limit(62, 0) }), NOW)
  assert.deepEqual([s.five, s.week?.percent, s.why], [null, 38, 'started again, not read since'])
})

test('0 % that Claude gives is a number', () => {
  assert.equal(shownOf(account({ five_hour: limit(0, null) }), NOW).five?.percent, 0)
})

test('when it starts again', () => {
  assert.deepEqual([60, 3 * 1440, 6 * 1440 + 60, null].map((m) => startsOf(limit(1, m), NOW)), ['16:00', 'Sun', '30 Dec', ''])
})

test('the words', () => {
  assert.equal(wordsOf(account({}), NOW), 'Claude account claude: 5 hours 62 %, starts again 16:40 · week 38 %, starts again Sun · read 2 min ago')
})
