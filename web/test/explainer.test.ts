import { test } from 'node:test'
import assert from 'node:assert/strict'
import { bars, split, stages, wrap } from '../src/explainer.ts'

test('split: sections in order, the note before the first heading, no heading inside a code block', () => {
  const t = '> Type guessed by Claude: app.\n\n## One\n\nA\n\n## Two\n\n```bash\n## not a heading\n```\n'
  const { note, sections } = split(t)
  assert.equal(note, 'Type guessed by Claude: app.')
  assert.deepEqual(sections.map((s) => [s.n, s.title]), [[1, 'One'], [2, 'Two']])
  assert.match(sections[1].body, /## not a heading/)
})

test('stages: five cells per line, missing ones empty', () => {
  assert.deepEqual(stages('data | csv | windows | 12 | a.py\nsplit | x'), [
    { name: 'data', input: 'csv', output: 'windows', numbers: '12', files: 'a.py' },
    { name: 'split', input: 'x', output: '', numbers: '', files: '' },
  ])
})

test('bars: one scale, the largest is full width and best', () => {
  const b = bars('a | 50\nb | 100\nc | n/a')
  assert.deepEqual(b.map((x) => [x.pct, x.best]), [[50, false], [100, true], [0, false]])
  assert.equal(b[1].value, '100')
})

test('wrap: a long name breaks at the middle space, a short one stays', () => {
  assert.deepEqual(wrap('data'), ['data'])
  assert.deepEqual(wrap('nodes and topics'), ['nodes and', 'topics'])
})
