import { ask, keys, say } from './keys.svelte'
import { hub } from './hub.svelte'
import { leftOf, type Account } from './usage'

export const COLORS = ['ac', 'y', 'o', 'g', 'm', 'r']

// One row of GET /accounts (1707).
export type Card = Account & { folder: string; projects: string[]; open: string[]; chats: number; mail: string | null; plan: string | null; hooks: string | null }

// A small form over the page (Form.svelte): Enter saves, Esc closes.
export type Field = { name: string; label: string; value: string; options?: [string, string][] }
export type Form = { title: string; text: string; yes: string; fields: Field[]; run: (values: Record<string, string>) => void }
export const form = (f: Form) => (keys.form = f)

export async function send(path: string, method: string, body?: object): Promise<Record<string, any>> {
  const r = await fetch(path, { method, ...(body && { headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }) }).catch(() => null)
  if (!r) throw new Error('hubd is not running. Start it with `uv run hubd`.')
  const answer = await r.json().catch(() => null)
  if (!r.ok) throw new Error(typeof answer?.detail === 'string' ? answer.detail : `hubd answered ${r.status}`)
  return answer
}

export const accountName = (account: string) => hub.usage.find((a) => a.account === account)?.title || account

// Every account with what it has left, also one that was added a moment ago; `run` gets the one picked.
// Without waiting: a digit typed right after the key goes to the list, not to a tab.
export function pickAccount(title: string, text: string, current: string | null, run: (account: string) => void) {
  const list = hub.usage // hubd sends a `usage` event when the list changes
  if (!list.length) return say('hubd is not running', true)
  const now = Date.now()
  ask({
    title,
    text,
    yes: current ?? list[0].account,
    choices: list.map((a) => a.account),
    hints: list.map((a) => (a.login === false ? 'not logged in' : leftOf(a, now))),
    run: (next) => next && run(next),
  })
}

export type Target = { chat: string } | { project: string; step: string }

export function moveTo(target: Target, account: string) {
  const path = 'chat' in target ? `/chats/${target.chat}/move` : `/steps/${encodeURIComponent(target.project)}/${encodeURIComponent(target.step)}/move`
  return send(path, 'POST', { account }).then(
    (m) => say(m.reason ?? `Moving to ${accountName(account)}`),
    (e: Error) => say(e.message, true),
  )
}

// `M`: the chat or step he is on goes on in another account.
export const pickMove = (target: Target, current: string) =>
  pickAccount('Move to another account', `It goes on there as the same chat. Now: ${accountName(current)}.`, current, (next) => next !== current && void moveTo(target, next))
