import assert from 'node:assert/strict'
import { test } from 'node:test'
import { colorFor, colorOf, pixelPath, shortFor, shortOf } from '../src/project.ts'

test('a colour follows the project, not the order it is asked in', () => {
  assert.equal(colorOf('notes', ['notes', 'demo']), colorOf('notes', ['demo', 'notes']))
  assert.notEqual(colorOf('notes', ['demo', 'notes']), colorOf('demo', ['demo', 'notes']))
})

test('colours repeat past six projects, the letters still differ', () => {
  const ids = ['aa', 'ab', 'ac', 'ad', 'ae', 'af', 'ag']
  assert.equal(colorOf('ag', ids), colorOf('aa', ids))
  assert.equal(new Set(ids.map((i) => shortOf(i, ids))).size, ids.length)
})

test('short names: 2 or 3 letters, never the same twice', () => {
  const ids = ['demo', 'design', 'sprint-hub-v2', 'ros2-car', 'de', 'dex']
  const shorts = ids.map((i) => shortOf(i, ids))
  assert.equal(shortOf('sprint-hub-v2', ids), 'shv')
  assert.equal(shortOf('ros2-car', ids), 'rc')
  assert.equal(new Set(shorts).size, ids.length)
  assert.ok(shorts.every((s) => s.length >= 2 && s.length <= 3), shorts.join())
})

test("hubd's colour and short name win; an older hubd sends none", () => {
  const ids = ['demo', 'notes']
  assert.equal(colorFor('demo', ids, { color: 'r' }), 'var(--r)')
  assert.equal(shortFor('demo', ids, { short: 'DM' }), 'DM')
  assert.equal(colorFor('demo', ids, {}), colorOf('demo', ids))
  assert.equal(shortFor('demo', ids), shortOf('demo', ids))
})

test('an icon is one path: a run of squares per part, nothing for what is not 9 by 9', () => {
  const row = '.........'
  assert.equal(pixelPath(['11..1....', ...Array(8).fill(row)].join('|')), 'M0 0h2v1h-2zM4 0h1v1h-1z')
  assert.equal(pixelPath([...Array(8).fill(row), '........1'].join('|')), 'M8 8h1v1h-1z')
  for (const bad of [undefined, '', 'rocket', Array(8).fill(row).join('|'), `${Array(8).fill(row).join('|')}|"><script>`]) assert.equal(pixelPath(bad), '')
})
