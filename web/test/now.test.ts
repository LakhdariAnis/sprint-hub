import assert from 'node:assert/strict'
import { test } from 'node:test'
import { cardKey, cardsOf, needName, type Need, type NowView } from '../src/now.ts'

const view = (started: boolean, parallel?: [string | null, string, number][]) =>
  ({
    day: { started },
    lanes: [{ lane: 'A', project: 'hub' }, { lane: 'B', project: 'bot' }],
    parallel: parallel?.map(([lane, project, sprint]) => ({ lane, project, sprint })),
  }) as unknown as NowView
const shown = (v: NowView) => cardsOf(v).map((l) => `${l.lane} ${cardKey(l)}`)

test('a parallel card follows its lane; one with no lane comes last', () => {
  assert.deepEqual(shown(view(true, [['A', 'hub', 3], [null, 'other', 2]])), ['A hub/', 'A hub/3', 'B bot/', '· other/2'])
})

test('no day started: the parallel cards alone; an older hubd sends none', () => {
  assert.deepEqual(shown(view(false, [['A', 'hub', 3]])), ['A hub/3'])
  assert.deepEqual(shown(view(false)), [])
  assert.deepEqual(shown(view(true)), ['A hub/', 'B bot/'])
})

test('a need names its sprint only when hubd sends one', () => {
  const need = { kind: 'question', project: 'hub', step: '301' }
  assert.equal(needName({ ...need, sprint: 3 } as Need), 'hub · sprint 3 · 301 asks')
  assert.equal(needName(need as Need), 'hub · 301 asks')
})
