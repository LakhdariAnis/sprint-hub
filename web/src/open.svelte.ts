import { edit, saved } from './chat.svelte'
import { router } from './route.svelte'

// The sidebar's OPEN section: steps opened this session and the chats kept in the vault, newest first. Keys 7 to 9 open the first three.
export type Row =
  | { kind: 'step'; key: string; project: string; id: string; at: number }
  | { kind: 'chat'; id: string; title: string; folder: string | null; at: number }

export function rows(): Row[] {
  const steps = router.open.map((key): Row => {
    const i = key.lastIndexOf('/')
    return { kind: 'step', key, project: key.slice(0, i), id: key.slice(i + 1), at: router.at[key] ?? 0 }
  })
  const chats = (saved.list ?? []).filter((c) => c.open).map((c): Row => ({ kind: 'chat', id: c.id, title: c.title, folder: c.folder, at: c.used }))
  return [...steps, ...chats].sort((a, b) => b.at - a.at)
}

// `Ctrl+W`: the row of `id` (a step's key, a chat's id) leaves OPEN and the one below shows, the one above when it was last, else Now.
// Nothing is stopped: a run or an answer goes on, and the chat stays in the vault. A chat not sent has no row.
export async function closeRow(id: string) {
  const list = rows()
  const i = list.findIndex((r) => (r.kind === 'step' ? r.key : r.id) === id)
  if (list[i]?.kind === 'chat') await edit(id, { open: false })
  else if (i >= 0) {
    router.open = router.open.filter((k) => k !== id)
    delete router.at[id]
  }
  const rest = list.filter((_, n) => n !== i)
  const next = rest[Math.max(i, 0)] ?? rest.at(-1)
  location.hash = next ? hashOf(next) : '#/now'
}

export const hashOf = (r: Row) => (r.kind === 'chat' ? `#/chat/${r.id}` : `#/steps/${encodeURIComponent(r.project)}/${encodeURIComponent(r.id)}`)
