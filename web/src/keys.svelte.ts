import { onMount } from 'svelte'
import type { Form } from './accounts.svelte'
import { hashOf, rows } from './open.svelte'
import { cycleProfile } from './profile'
import { parse } from './route.svelte'
import { screenOff } from './screen'
import { focusProject } from './steps'

// The one key handler of the app. Screens add their own keys with `useKeys`; `g` + letter and `?` live here; a screen that defines `g` (the chat's split) takes the key instead.
// `rail`: the sidebar is collapsed to its icon rail (^B). `shown`: the URL hash of the screen on show (nav.svelte.ts).
const railKey = 'sprint-hub:rail'
const saved = (() => { try { return localStorage.getItem(railKey) === '1' } catch { return false } })()
export const keys = $state({ help: false, errors: false, palette: false, push: false, pending: false, rail: saved, shown: null as string | null, notice: null as { text: string; bad: boolean } | null, confirm: null as Ask | null, again: null as string | null, form: null as Form | null })
// A yes / no popup (Confirm.svelte): y or Enter runs `run`, n or Esc closes; every other key waits.
// With `choices`: one button each, 1 to 9 runs `run` with that choice instead of y.
// With `hints` too: a list, one line each, `at` is its cursor (j k, ↵); it starts on `yes`.
export type Ask = { title: string; text: string; yes: string; run: (choice?: string) => void; choices?: string[]; hints?: string[]; at?: number }
export const ask = (a: Ask) => (keys.confirm = { ...a, at: Math.max(0, a.choices?.indexOf(a.yes) ?? 0) })
export function answer(yes: boolean, choice?: string) {
  const a = keys.confirm
  keys.confirm = null
  if (yes) a?.run(choice)
}

export function toggleRail() {
  keys.rail = !keys.rail
  try { localStorage.setItem(railKey, keys.rail ? '1' : '0') } catch {}
}

// One line in the status line (a toast): a result or a reason, gone after a few seconds.
let noticeTimer: ReturnType<typeof setTimeout> | undefined
export function say(text: string | null, bad = false) {
  if (!text) return
  keys.notice = { text, bad }
  clearTimeout(noticeTimer)
  noticeTimer = setTimeout(() => (keys.notice = null), 6000)
}
// `w`: the project's workspace; the status line says why when hubd cannot.
export const jump = (project: string) => focusProject(project).then((why) => why && say(why, true))

// Esc twice stops Claude (1605): the screen arms after the first Esc, `keys.again` is the line shown for 1.5 s,
// and the second Esc runs `run`, also when the first one already left the screen. Any other key disarms.
let armed: (() => boolean) | null = null
let armedTimer: ReturnType<typeof setTimeout> | undefined
export function escArm(line: string, run: () => boolean) {
  clearTimeout(armedTimer)
  armed = run
  keys.again = line
  armedTimer = setTimeout(() => escOff(), 1500)
}
// `run`: only if it is the one armed.
export function escOff(run?: () => boolean) {
  if (run && run !== armed) return
  clearTimeout(armedTimer)
  armed = keys.again = null
}
// True: this Esc was the second one and did its work. False: nothing armed, or Claude is done: Esc as ever.
export function escAgain() {
  const run = armed
  escOff()
  return !!run?.()
}

export const openPalette = () => (keys.palette = true)
// `P`, from any screen: the night push panel (813).
export const openPush = () => (keys.push = true)
// `n`: a screen with its own `n` (the Step screen's fresh chat) wins; elsewhere it opens New chat.
export const newChat = () => (location.hash = '#/chat')

type Handlers = Record<string, (() => void) | undefined>
let current: Handlers = {}
// Screen keys pressed while the URL is ahead of the screen (hashchange fires late, then the data loads): they belong to the next screen.
let held: string[] = []
// The handler of a screen key; `n` falls back on New chat.
const screenKey = (key: string) => current[key] ?? current[alias[key] ?? key] ?? (key === 'n' ? newChat : undefined)

// The screen of `hash` is on show: run what was typed meanwhile on it.
export function release(hash: string) {
  keys.shown = hash
  if (location.hash !== hash) return
  for (const key of held.splice(0)) screenKey(key)?.()
}

// Runs a key of the screen at `hash` (a palette action): at once if it is on show, else when it shows.
export function press(hash: string, key: string) {
  if (keys.shown === hash && location.hash === hash) return void screenKey(key)?.()
  held.push(key)
  location.hash = hash
}

// Keys of the screen on show, by `KeyboardEvent.key`; an arrow can have its own handler, else it acts as j / k / Enter / Esc. Handlers read state when called, so pass the map once.
export function useKeys(map: Handlers) {
  onMount(() => {
    current = map
    return () => current === map && (current = {})
  })
}

const go: Handlers = {
  c: () => (location.hash = '#/chat'),
  m: () => (location.hash = '#/tomorrow'),
  n: () => (location.hash = '#/now'),
  s: () => (location.hash = '#/settings'),
  p: () => (location.hash = '#/projects'),
  q: () => (location.hash = '#/questions'),
}
const review = () => (location.hash = '#/review')
// `S`: the phone's look at this screen ends (1610).
// Plain digits, `b` and `e`: 1–6 and 0 tabs, 7–9 the OPEN steps and chats, b the icon rail, e the broken-files list (a screen with its own `e`, the Project page's Explainer tab, takes it). Ctrl+1–6 (app window only, see below) = the tabs too.
const openRow = (n: number) => {
  const row = rows()[n]
  if (row) location.hash = hashOf(row)
}
const plain: Handlers = { '/': openPalette, U: () => (location.hash = '#/usage'), P: openPush, S: () => void screenOff(), v: () => void cycleProfile(), '1': go.c, '2': go.n, '3': go.m, '4': go.p, '5': go.q, '6': go.s, '0': review, b: () => (current.b ? current.b() : toggleRail()), e: () => (current.e ? current.e() : (keys.errors = true)) }
for (const n of [7, 8, 9]) plain[n] = () => openRow(n - 7)
// A normal Chrome tab keeps Ctrl+1…9 for its own tabs; the `--app` window (bin/sprint-hub-app) has none, so the page gets them.
const ctrl: Handlers = { '1': go.c, '2': go.n, '3': go.m, '4': go.p, '5': go.q, '6': go.s }
const alias: Record<string, string> = { ArrowDown: 'j', ArrowUp: 'k', ArrowRight: 'Enter', ArrowLeft: 'Escape' }
let timer: ReturnType<typeof setTimeout>
// A screen that sets a number (Tomorrow's strip, 905) takes 0–9 and `.` before the tabs; the screen calls this when the number is not its own.
export const plainKey = (key: string) => plain[key]?.()

// A clicked sidebar tab keeps focus, so the next Enter would click it again instead of opening the selected row.
addEventListener('hashchange', () => {
  const el = document.activeElement
  if (el instanceof HTMLElement && el.closest('nav')) el.blur()
})

addEventListener('keydown', (e) => {
  // The palette's box has its own keys.
  if (keys.palette) return
  if (keys.form) return void (e.key === 'Escape' && (keys.form = null))
  if (keys.confirm) {
    const { choices, hints, at = 0 } = keys.confirm
    const step = e.key === 'j' || e.key === 'ArrowDown' ? 1 : e.key === 'k' || e.key === 'ArrowUp' ? -1 : 0
    if (hints && step) keys.confirm.at = Math.max(0, Math.min(choices!.length - 1, at + step))
    else if (hints && e.key === 'Enter') answer(true, choices![at])
    else if (e.key === 'n' || e.key === 'Escape') answer(false)
    else if (choices) { if (choices[Number(e.key) - 1]) answer(true, choices[Number(e.key) - 1]) }
    else if (e.key === 'y' || e.key === 'Enter') answer(true)
    return e.preventDefault()
  }
  // Ctrl+K opens it, also from a box.
  if (e.ctrlKey && !e.shiftKey && !e.metaKey && !e.altKey && (e.key.toLowerCase() === 'k' || e.code === 'KeyK')) {
    keys.palette = true
    return e.preventDefault()
  }
  // Ctrl+W on a chat or a step closes that row, not the window, also from a box; elsewhere the browser keeps it (leave.ts).
  // By the letter typed, so AZERTY's Ctrl+Z (on the KeyW key) stays undo; a non-Latin layout goes by the key.
  const w = e.key.toLowerCase() === 'w' || (e.code === 'KeyW' && /^[^\x00-\x7f]$/.test(e.key))
  if (w && e.ctrlKey && !e.shiftKey && !e.metaKey && !e.altKey && ['chat', 'step'].includes(parse(location.hash).name)) {
    e.preventDefault()
    // A held key closes one row only.
    if (!e.repeat) location.hash === keys.shown ? current.close?.() : held.push('close')
    return
  }
  const el = e.target as HTMLElement
  // Off while typing, and on the split's handle (its arrows are its own); Enter on a focused button or link keeps its own click.
  if (el.closest('input, textarea, select, [contenteditable], [role="separator"]') || e.metaKey || e.altKey) return
  if (e.ctrlKey) {
    if (!e.shiftKey && ctrl[e.key]) {
      ctrl[e.key]?.()
      e.preventDefault()
    }
    return
  }
  if (e.key === 'Enter' && el.closest('a, button')) return
  // A held Esc is one press.
  if (e.key === 'Escape' && e.repeat) return
  if (e.key === 'Escape' && !keys.help && !keys.errors && escAgain()) return e.preventDefault()
  if (e.key !== 'Escape') escOff()
  // A screen that scrolls with Space / Shift+Space (Review) leaves a focused button its own Space.
  if (e.key === ' ' && current.ShiftSpace && el.closest('button, summary')) return
  // Non-Latin layout (Arabic…): `e.key` is not "b", but the physical key is still KeyB.
  const k = e.key === ' ' && e.shiftKey && current.ShiftSpace ? 'ShiftSpace' : alias[e.key] ?? (/^[^\x00-\x7f]$/.test(e.key) && /^Key[A-Z]$/.test(e.code) ? e.code[3].toLowerCase() : e.key)

  let run: (() => void) | undefined
  if (keys.help || keys.errors) {
    if (k === 'Escape' || k === (keys.help ? '?' : 'e')) keys.help = keys.errors = false
    else if (k === 'j' || k === 'k') document.querySelector('.back > .box')?.scrollBy({ top: k === 'j' ? 80 : -80 })
  } else if (keys.pending) {
    run = go[k]
  } else if (k === 'g' && !current.g) {
    keys.pending = true
    clearTimeout(timer)
    timer = setTimeout(() => (keys.pending = false), 1500)
  } else if (k === '?') {
    keys.help = true
  } else {
    run = (/^[0-9.]$/.test(k) && current[k]) || plain[k] || (location.hash !== keys.shown ? () => held.push(e.key) : (k === 'ShiftSpace' ? current[k] : current[e.key]) ?? screenKey(k))
  }
  if (keys.pending && k !== 'g') keys.pending = false
  if (run) run()
  if (run || k === 'g' || k === '?' || keys.help || keys.errors) e.preventDefault()
})
