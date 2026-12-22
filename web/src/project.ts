// How a project looks on every screen: its colour and its short name. `ids` = every project's id (hub.names), so all screens agree.
const tints = ['--b', '--g', '--m', '--y', '--o', '--c']

// By the project's place among the sorted ids: up to six projects never share a colour.
export const colorOf = (project: string, ids: string[]) => `var(${tints[Math.max([...ids].sort().indexOf(project), 0) % tints.length]})`

// Initials of a name with several words, else its first two letters; a name already taken by an earlier id tries other letters.
export function shortOf(project: string, ids: string[]): string {
  const taken = new Set<string>()
  for (const id of [...new Set([...ids, project])].sort()) {
    const words = id.toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(Boolean)
    const all = words.join('') || id
    const tries = [words.length > 1 ? words.map((w) => w[0]).join('').slice(0, 3) : all.slice(0, 2), all.slice(0, 3), ...[...all.slice(2)].map((c) => all[0] + c)]
    let short = tries.find((t) => !taken.has(t))
    for (let n = 2; !short; n++) if (!taken.has(all[0] + n)) short = all[0] + n
    if (id === project) return short
    taken.add(short)
  }
  return '' // not reached: the loop holds `project`
}
