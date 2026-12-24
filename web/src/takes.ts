// hubd's `GET /resources` (1602), as the Usage screen reads it (1603). `null` is not known, never 0.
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

