import { test } from 'node:test'
import assert from 'node:assert/strict'
import { split } from '../src/explainer.ts'

test('split: sections in order, the note before the first heading, no heading inside a code block', () => {
  const t = '> Type guessed by Claude: app.\n\n## One\n\nA\n\n## Two\n\n```bash\n## not a heading\n```\n'
  const { note, sections } = split(t)
  assert.equal(note, 'Type guessed by Claude: app.')
  assert.deepEqual(sections.map((s) => [s.n, s.title]), [[1, 'One'], [2, 'Two']])
  assert.match(sections[1].body, /## not a heading/)
})
