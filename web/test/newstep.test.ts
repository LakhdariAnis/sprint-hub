import assert from 'node:assert/strict'
import { test } from 'node:test'
import { newStepText, specsWritten } from '../src/newstep.ts'

test('the box asks for the skill and the sprint, and ends where Anis types', () => {
  assert.equal(newStepText(11), 'Use the new-sprint-step skill to write a new step of sprint 11. The step should: ')
  assert.equal(newStepText(null), 'Use the new-sprint-step skill to write a new step. The step should: ')
})

test('only a spec that was written counts', () => {
  const write = (path: string, error = false) => ({ name: 'Write', input: `file_path: ${path}\ncontent: # Step`, error })
  assert.deepEqual(specsWritten([write('/r/sprint/1119-new-step.md'), write('sprint/213a-x.md')]), ['1119', '213a'])
  const others = ['/r/sprint/progress/104.md', '/r/.claude/commands/sprint-105.md', '/r/sprint/README.md', '/r/sprint/archive/sprint-1/101-a.md']
  assert.deepEqual(specsWritten(others.map((p) => write(p))), [])
  assert.deepEqual(specsWritten([write('/r/sprint/105-a.md', true), { name: 'Read', input: 'file_path: /r/sprint/105-a.md' }]), [])
})
