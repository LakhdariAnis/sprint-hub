// hubd's `GET /resources` (1602) and the rows of the Usage screen's list (1603). `null` is not known, never 0.
export type Program = { name: string; ram: number | null; cpu: number | null }
export type Item = { kind: 'step' | 'chat' | 'job'; id: string; title: string; ram: number | null; cpu: number | null; programs: Program[] }
export type Group = { project: string | null; ram: number | null; cpu: number | null; items: Item[] }
export type Pc = { cpu: number | null; cores: number | null; ram: number | null; ram_total: number | null; heat: number | null; fan: number | null; disk: number | null; battery: number | null; plugged: boolean | null }
export type Resources = { at: string; pc: Pc; projects: Group[]; other: { ram: number | null; cpu: number | null } }

export type Row = { key: string; level: 0 | 1 | 2; open: boolean | null; ram: number | null; cpu: number | null } & (
  | { kind: 'project'; group: Group }
  | { kind: 'item'; project: string | null; item: Item }
  | { kind: 'program'; name: string }
  | { kind: 'other' }
)

// Rows the screen held keep their order; new ones follow in hubd's (biggest first).
function held<T>(list: T[], key: (t: T) => string, order: string[] | null): [string, T][] {
  const keyed = list.map((t): [string, T] => [key(t), t])
  if (!order) return keyed
  const at = new Map(order.map((k, i) => [k, i]))
  return keyed.sort(([a], [b]) => (at.get(a) ?? order.length) - (at.get(b) ?? order.length))
}

// The list as shown. `open`: the unfolded projects and runs. `order`: the keys to keep in place, null = as hubd sorts.
export function rowsOf(r: Resources, open: Set<string>, order: string[] | null): Row[] {
  const out: Row[] = []
  for (const [p, group] of held(r.projects, (g) => `p:${g.project ?? ''}`, order)) {
    out.push({ key: p, level: 0, open: open.has(p), ram: group.ram, cpu: group.cpu, kind: 'project', group })
    if (!open.has(p)) continue
    for (const [i, item] of held(group.items, (it) => `${p}/${it.kind}:${it.id}`, order)) {
      out.push({ key: i, level: 1, open: item.programs.length ? open.has(i) : null, ram: item.ram, cpu: item.cpu, kind: 'item', project: group.project, item })
      if (!open.has(i)) continue
      // Two programs of one name (node, node): the nth of them.
      const seen: Record<string, number> = {}
      const named = item.programs.map((x) => ({ ...x, id: `${i}/${x.name}#${(seen[x.name] = (seen[x.name] ?? 0) + 1)}` }))
      for (const [key, x] of held(named, (x) => x.id, order)) out.push({ key, level: 2, open: null, ram: x.ram, cpu: x.cpu, kind: 'program', name: x.name })
    }
  }
  out.push({ key: 'other', level: 0, open: null, ram: r.other.ram, cpu: r.other.cpu, kind: 'other' })
  return out
}
