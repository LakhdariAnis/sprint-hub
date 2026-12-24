import assert from 'node:assert/strict'
import test from 'node:test'
import { sizeText } from '../src/files.ts'

test('a size as a person reads it', () => {
  assert.deepEqual([640, 339_600, 999_600, 1_240_000, 48_200_000].map(sizeText), ['640 B', '340 KB', '1.0 MB', '1.2 MB', '48.2 MB'])
})
