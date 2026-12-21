import assert from 'node:assert/strict'
import { test } from 'node:test'
import { applications, chanceStep, companyOf, daysTo, leads, newLine, readable, runDate } from '../src/internship.ts'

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

const row = (cells: Record<string, string>, application = false, lead = true) => ({ cells, application, lead })

test('applications: deadline first, none last; closed rows only with all', () => {
  const t = {
    rows: [
      row({ company: 'A', deadline: '' }, true),
      row({ company: 'B', deadline: '2027-02-01' }, true),
      row({ company: 'C', deadline: '2027-01-01' }, true),
      row({ company: 'D', deadline: '2026-12-01' }, true, false),
      row({ company: 'E' }, false),
    ],
  }
  assert.deepEqual(applications(t, false).map((e) => e.cells.company), ['C', 'B', 'A'])
  assert.deepEqual(applications(t, true).map((e) => e.cells.company), ['D', 'C', 'B', 'A'])
  assert.equal(applications(t, false)[0].i, 2)
})

test('leads: fit, then chance with "?" last', () => {
  const t = { rows: [row({ company: 'A', fit_1to5: '4', chance: '' }), row({ company: 'B', fit_1to5: '4', chance: 'low' }), row({ company: 'C', fit_1to5: '5', chance: 'medium' }), row({ company: 'D', fit_1to5: '4', chance: 'good' }), row({ company: 'X', fit_1to5: '5' }, false, false)] }
  assert.deepEqual(leads(t, false).map((e) => e.cells.company), ['C', 'D', 'B', 'A'])
  assert.equal(leads(t, true).length, 5)
})

test('chance steps along the scale and stops at its ends', () => {
  assert.equal(chanceStep('good', -1), null)
  assert.equal(chanceStep('good', 1), 'medium')
  assert.equal(chanceStep('low', 1), null)
  assert.equal(chanceStep('low', -1), 'low-med')
  assert.equal(chanceStep('', 1), 'medium')
  assert.equal(chanceStep('', -1), 'medium')
})

test('days to a deadline', () => {
  const today = new Date(2026, 11, 16, 23, 0)
  assert.equal(daysTo('2026-12-31', today), 15)
  assert.equal(daysTo('2026-12-01', today), -15)
  assert.equal(daysTo('', today), null)
})

test('a search run: day and label of the date cell, first sentence of what was new', () => {
  const s = { date: '2026-12-07 (2) (posted jobs, forms OK, Sonnet)', what: 'w', new: '3 added: A, B. Everything else was tracked.' }
  assert.deepEqual(runDate(s), { day: '2026-12-07 (2)', label: 'posted jobs, forms OK, Sonnet' })
  assert.deepEqual(runDate({ ...s, date: '2026-11-10' }), { day: '2026-11-10', label: '' })
  assert.deepEqual(runDate({ ...s, date: 'last week' }), { day: 'last week', label: '' })
  assert.equal(newLine(s), '3 added: A, B')
  assert.equal(newLine({ ...s, new: '2 added: Nordlab.' }), '2 added: Nordlab')
})
