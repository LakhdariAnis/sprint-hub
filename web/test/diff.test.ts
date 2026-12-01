import { test } from 'node:test'
import assert from 'node:assert/strict'
import { parseDiff, totals } from '../src/diff.ts'

const mod = `diff --git a/a.py b/a.py
index 1..2 100644
--- a/a.py
+++ b/a.py
@@ -1,3 +1,3 @@ def f():
 keep
-old
+new
 tail
@@ -10 +10,2 @@
 x
+y
`

test('counts added and removed lines and numbers them old / new', () => {
  const [f] = parseDiff(mod)
  assert.equal(f.path, 'a.py')
  assert.deepEqual([f.add, f.del, f.hunks.length], [2, 1, 2])
  assert.deepEqual(f.hunks[0].lines.map((l) => [l.kind, l.old, l.new]), [['ctx', 1, 1], ['del', 2, undefined], ['add', undefined, 2], ['ctx', 3, 3]])
  assert.equal(f.hunks[1].lines[1].new, 11)
  assert.deepEqual(totals([f]), { add: 2, del: 1 })
})
test('a deleted line that starts with -- is a line, not a header', () => {
  const [f] = parseDiff('diff --git a/s.sql b/s.sql\n--- a/s.sql\n+++ b/s.sql\n@@ -1,2 +1 @@\n--- comment\n keep\n')
  assert.deepEqual([f.del, f.hunks[0].lines[0].text], [1, '-- comment'])
})
test('a rename with no change is one file, with its old path', () => {
  const [f] = parseDiff('diff --git a/old.py b/new.py\nsimilarity index 100%\nrename from old.py\nrename to new.py\n')
  assert.deepEqual([f.status, f.from, f.path, f.hunks.length], ['renamed', 'old.py', 'new.py', 0])
})
test('a binary file is one file with no hunks', () => {
  const fs = parseDiff('diff --git a/i.png b/i.png\nnew file mode 100644\nindex 0..1\nBinary files /dev/null and b/i.png differ\ndiff --git a/b.py b/b.py\n--- a/b.py\n+++ b/b.py\n@@ -1 +1 @@\n-a\n+b\n')
  assert.deepEqual(fs.map((f) => [f.path, f.status]), [['i.png', 'binary'], ['b.py', 'modified']])
  assert.equal(fs[0].hunks.length, 0)
})
test('no newline at end of file is a note, not a line', () => {
  const [f] = parseDiff('diff --git a/n b/n\n--- a/n\n+++ b/n\n@@ -1 +1 @@\n-a\n\\ No newline at end of file\n+b\n\\ No newline at end of file\n')
  assert.deepEqual(f.hunks[0].lines.map((l) => l.kind), ['del', 'note', 'add', 'note'])
  assert.deepEqual([f.add, f.del, f.shown], [1, 1, 2])
})
test('new and deleted files, an empty diff, a cut diff', () => {
  assert.deepEqual(parseDiff(''), [])
  assert.deepEqual(parseDiff('\n'), [])
  const fs = parseDiff('diff --git a/n b/n\nnew file mode 100644\n--- /dev/null\n+++ b/n\n@@ -0,0 +1,2 @@\n+a\n+b\ndiff --git a/d b/d\ndeleted file mode 100644\n--- a/d\n+++ /dev/null\n@@ -1 +0,0 @@\n-x\n')
  assert.deepEqual(fs.map((f) => [f.path, f.status, f.add, f.del]), [['n', 'added', 2, 0], ['d', 'deleted', 0, 1]])
  assert.equal(parseDiff('diff --git a/c b/c\n--- a/c\n+++ b/c\n@@ -1,9 +1,9 @@\n-a\n+b').length, 1)
})
