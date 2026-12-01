// A unified diff (`git diff` text) as files, hunks and numbered lines. No library: the page reads what hubd sends.
export type Line = { kind: 'add' | 'del' | 'ctx' | 'note'; text: string; old?: number; new?: number }
export type Hunk = { head: string; lines: Line[] }
export type FileDiff = {
  path: string
  from?: string // the old path of a rename
  status: 'modified' | 'added' | 'deleted' | 'renamed' | 'binary'
  add: number
  del: number
  shown: number // lines drawn in the hunks
  hunks: Hunk[]
}

const unquote = (p: string) => p.replace(/^"(.*)"$/, '$1').replace(/^[ab]\//, '')

export function parseDiff(text: string): FileDiff[] {
  const files: FileDiff[] = []
  let f: FileDiff | undefined
  let h: Hunk | undefined
  let rem = [0, 0] // old / new lines the open hunk still owes: they end it, so a deleted `-- x` is not a header
  let o = 0
  let n = 0
  const begin = (path: string) => files.push((f = { path, status: 'modified', add: 0, del: 0, shown: 0, hunks: [] }))
  for (const raw of text.split('\n')) {
    if (h && (rem[0] > 0 || rem[1] > 0 || raw.startsWith('\\'))) {
      const c = raw[0]
      if (c === '\\') h.lines.push({ kind: 'note', text: raw.slice(2) })
      else if (c === '+') (h.lines.push({ kind: 'add', text: raw.slice(1), new: n++ }), rem[1]--, f!.add++)
      else if (c === '-') (h.lines.push({ kind: 'del', text: raw.slice(1), old: o++ }), rem[0]--, f!.del++)
      else (h.lines.push({ kind: 'ctx', text: raw.slice(1), old: o++, new: n++ }), rem[0]--, rem[1]--)
      if (c !== '\\') f!.shown++
      continue
    }
    h = undefined
    // shortcut: a path holding " b/" splits wrong here, the ---/+++ lines below fix it for files with hunks.
    const g = /^diff --git (.+) (b\/.+|"b\/.+")$/.exec(raw)
    if (g) begin(unquote(g[2]))
    else if (raw.startsWith('--- ') && (!f || f.hunks.length)) begin(unquote(raw.slice(4)))
    else if (!f) continue
    else if (raw.startsWith('new file')) f.status = 'added'
    else if (raw.startsWith('deleted file')) f.status = 'deleted'
    else if (raw.startsWith('rename from ')) (f.status = 'renamed', (f.from = raw.slice(12)))
    else if (raw.startsWith('rename to ')) f.path = raw.slice(10)
    else if (raw.startsWith('Binary files') || raw.startsWith('GIT binary patch')) f.status = 'binary'
    else if (raw.startsWith('+++ ') && raw !== '+++ /dev/null') f.path = unquote(raw.slice(4))
    else if (raw.startsWith('--- ') && raw !== '--- /dev/null') f.path = unquote(raw.slice(4))
    else {
      const m = /^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@/.exec(raw)
      if (!m) continue
      o = +m[1]
      n = +m[3]
      rem = [m[2] === undefined ? 1 : +m[2], m[4] === undefined ? 1 : +m[4]]
      f.hunks.push((h = { head: raw, lines: [] }))
    }
  }
  return files
}

export const totals = (files: FileDiff[]) => ({ add: files.reduce((s, f) => s + f.add, 0), del: files.reduce((s, f) => s + f.del, 0) })
