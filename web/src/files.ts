// The files Claude made for Anis (GET /steps/{p}/{id}/files and /chats/{id}/files, 1608). `why`: it is only on the laptop.
export type Made = { name: string; size: number; at: string; why: string | null }

// "340 KB", "1.2 MB": as the phone says it.
export const sizeText = (n: number) => (n < 1000 ? `${n} B` : n < 999_500 ? `${Math.round(n / 1000)} KB` : `${(n / 1_000_000).toFixed(1)} MB`)

// None when hubd does not answer, or is older and has no such route.
export async function filesOf(base: string): Promise<Made[]> {
  const r = await fetch(`${base}/files`).catch(() => null)
  return r?.ok ? r.json() : []
}
