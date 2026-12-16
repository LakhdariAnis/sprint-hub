import assert from 'node:assert/strict'
import { test } from 'node:test'
import { companyOf, readable } from '../src/internship.ts'

test('a line end of a mail stays a break, a list stays a list', () => {
  assert.equal(readable('Dear team,\n\nKind regards,\nAnis'), 'Dear team,\n\nKind regards,\n\nAnis')
  assert.equal(readable('Relevant work:\n- one\n- two\n\nThanks'), 'Relevant work:\n- one\n- two\n\nThanks')
  assert.equal(readable('1. a\n2. b'), '1. a\n2. b')
})

test('the company of a mail is its tracker row, else the address', () => {
  const t = { rows: [{ cells: { company: 'Acme Robotics' } }] }
  const mail = { folder: 'to-check', file: 'a.md', followup: false, to: 'jobs@acme.example', subject: '', row: 0, attachments: [], command: '' }
  assert.equal(companyOf(mail, t), 'Acme Robotics')
  assert.equal(companyOf({ ...mail, row: null }, t), 'jobs@acme.example')
  assert.equal(companyOf(mail, null), 'jobs@acme.example')
})
