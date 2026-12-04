import { test } from 'node:test'
import assert from 'node:assert/strict'
import { askAll, askOne, canPush, todayLine, type PushRow } from '../src/push.ts'

const row = (project: string, over: Partial<PushRow> = {}): PushRow =>
  ({ project, base: 'main', upstream: 'origin/main', ahead: 2, behind: 0, commits: [], more: 0, can_push: true, reason: null, ...over })

test('the confirm names the commits, the project and the upstream', () => {
  assert.equal(askOne(row('a')), 'Push 2 commits of a to origin/main?')
  assert.equal(askOne(row('a', { ahead: 1 })), 'Push 1 commit of a to origin/main?')
  assert.equal(askAll([row('a'), row('b', { ahead: 1 })]), 'Push 2 commits of a to origin/main, 1 commit of b to origin/main?')
})

test('only rows that can push are pushed; the Today line counts every row', () => {
  const rows = [row('a'), row('b', { can_push: false, reason: 'local only' })]
  assert.deepEqual(canPush(rows).map((r) => r.project), ['a'])
  assert.equal(todayLine(rows), '2 projects not pushed · P')
  assert.equal(todayLine([row('a')]), '1 project not pushed · P')
  assert.equal(todayLine([]), '')
})
