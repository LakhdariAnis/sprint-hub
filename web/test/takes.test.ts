import assert from 'node:assert/strict'
import { test } from 'node:test'
import { rowsOf, type Resources } from '../src/takes.ts'

const item = (id: string, ram: number, programs: string[] = []) => ({ kind: 'step' as const, id, title: id, ram, cpu: 1, programs: programs.map((name) => ({ name, ram, cpu: 1 })) })
const group = (project: string, ...items: ReturnType<typeof item>[]) => ({ project, ram: 1, cpu: 1, items })
const res = (...projects: ReturnType<typeof group>[]) => ({ at: '', pc: {} as Resources['pc'], projects, other: { ram: 3, cpu: 5 } })
const keys = (r: Resources, open: string[], order: string[] | null = null) => rowsOf(r, new Set(open), order).map((x) => x.key)

test('projects, their runs when unfolded, programs when those are, everything else last', () => {
  const r = res(group('a', item('1', 2, ['node', 'node'])), group('b', item('2', 1)))
  assert.deepEqual(keys(r, []), ['p:a', 'p:b', 'other'])
  assert.deepEqual(keys(r, ['p:a', 'p:a/step:1']), ['p:a', 'p:a/step:1', 'p:a/step:1/node#1', 'p:a/step:1/node#2', 'p:b', 'other'])
})

test('a held order stays when hubd sorts anew; what is new comes after, everything else stays last', () => {
  const before = res(group('a', item('1', 2), item('2', 1)), group('b', item('3', 1)))
  const order = keys(before, ['p:a'])
  const after = res(group('c', item('4', 9)), group('b', item('3', 5)), group('a', item('2', 4), item('1', 2)))
  assert.deepEqual(keys(after, ['p:a'], order), ['p:a', 'p:a/step:1', 'p:a/step:2', 'p:b', 'p:c', 'other'])
  assert.deepEqual(keys(after, ['p:a']), ['p:c', 'p:b', 'p:a', 'p:a/step:2', 'p:a/step:1', 'other'])
})
