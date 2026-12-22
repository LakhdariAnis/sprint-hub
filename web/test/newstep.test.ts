import assert from 'node:assert/strict'
import { test } from 'node:test'
import { newStepText } from '../src/newstep.ts'

test('the box asks for the skill and the sprint, and ends where Anis types', () => {
  assert.equal(newStepText(11), 'Use the new-sprint-step skill to write a new step of sprint 11. The step should: ')
  assert.equal(newStepText(null), 'Use the new-sprint-step skill to write a new step. The step should: ')
})
