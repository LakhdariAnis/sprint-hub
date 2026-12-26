import assert from 'node:assert/strict'
import test from 'node:test'
import { reportText } from '../src/report.ts'

test('the line of a report: the time, and the day when it is not today', () => {
  const now = new Date('2026-12-26T20:00:00')
  assert.equal(reportText('2026-12-26T14:32:05', now), 'report, 14:32')
  assert.equal(reportText('2026-12-24T09:05:00', now), 'report, 24 Dec 09:05')
})
