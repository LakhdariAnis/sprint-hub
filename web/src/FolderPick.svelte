<script lang="ts">
  import { tick } from 'svelte'
  import { inView } from './scroll'

  // `/project` › `folder…` (1611c): a path is typed, or picked from the list, with the keyboard alone.
  let { onpick, onback }: { onpick: (folder: string, project: string | null) => void; onback: () => void } = $props()

  let path = $state('')
  let got = $state<{ path: string; folders: string[] }>()
  let at = $state(0) // -1: the typed folder itself, only after a `/`
  let failed = $state('')
  // Only the rows of what the field holds now: Enter never takes a row of an older text.
  const rows = $derived(got?.path === path ? got.folders : [])
  const first = () => (path.endsWith('/') ? -1 : 0)

  const read = async (url: string) => {
    const r = await fetch(url).catch(() => null)
    if (!r) throw new Error('hubd is not running. Start it with `uv run hubd`.')
    const body = await r.json().catch(() => null)
    if (!r.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `hubd answered ${r.status}`)
    return body
  }
  $effect(() => {
    const asked = path
    read(`/folders?path=${encodeURIComponent(asked)}`).then((b) => asked === path && (got = { path: asked, folders: b.folders }), (e: Error) => (failed = e.message))
  })
  $effect(() => {
    void [at, rows]
    tick().then(() => inView('.pick [role=option]', '.foc'))
  })

  function type(next: string) {
    path = next
    at = first()
    failed = ''
  }
  async function choose(folder: string) {
    failed = ''
    await read(`/folders/pick?path=${encodeURIComponent(folder)}`).then((b) => onpick(b.folder, b.project), (e: Error) => (failed = e.message))
  }
  function onkeydown(e: KeyboardEvent) {
    if (e.isComposing) return
    if (e.key === 'ArrowDown') at = Math.min(rows.length - 1, at + 1)
    else if (e.key === 'ArrowUp') at = Math.max(first(), at - 1)
    else if (e.key === 'Tab') {
      const row = rows[Math.max(at, 0)]
      if (row) type(`${row}/`)
    } else if (e.key === 'Enter') {
      if (rows[at] ?? path) choose(rows[at] ?? path)
    } else if (e.key === 'Escape') onback()
    else return
    e.preventDefault()
    e.stopPropagation()
  }
  const focus = (el: HTMLInputElement) => el.focus()
</script>

<div class="pick">
  <input aria-label="Folder" placeholder="~/…  Tab completes · ↵ chooses · Esc goes back" spellcheck="false" autocomplete="off" use:focus value={path} oninput={(e) => type(e.currentTarget.value)} {onkeydown} />
  {#if failed}<div class="err" role="alert">{failed}</div>{/if}
  <div class="rows" role="listbox" aria-label="Folders">
    {#each rows as row, i (row)}
      <button type="button" tabindex="-1" role="option" aria-selected={i === at} class:foc={i === at} onmousedown={(e) => e.preventDefault()} onclick={() => choose(row)}>{row}</button>
    {:else}
      {#if got?.path === path}<div class="none">{!path ? 'No folder of an earlier chat: type ~/' : !path.startsWith('~') && !path.startsWith('/') ? 'Start with ~/' : path.endsWith('/') ? 'No folder in it: ↵ takes this one' : 'No folder fits'}</div>{/if}
    {/each}
  </div>
</div>

<style>
  /* In the place of the `/` menu. */
  .pick { position: absolute; left: 0; right: 0; bottom: calc(100% + 8px); display: flex; flex-direction: column; gap: 6px; padding: 8px; max-height: min(320px, 55cqh); background: var(--dk); border: 1px solid var(--sel); border-radius: 14px; box-shadow: 0 10px 32px rgb(0 0 0 / 0.35); z-index: 5; }
  input { flex: none; font: 13px var(--mono); color: inherit; background: var(--lt); border: 1px solid var(--mu); border-radius: 8px; padding: 6px 10px; outline: none; }
  input:focus { border-color: var(--ac); }
  .rows { min-height: 0; overflow-y: auto; display: flex; flex-direction: column; }
  button { flex: none; font: 13px var(--mono); color: inherit; background: none; border: 0; border-radius: 6px; padding: 4px 8px; text-align: left; overflow-wrap: anywhere; cursor: pointer; }
  button.foc { background: var(--sel); outline: 1px solid var(--ac); }
  .none { padding: 4px 8px; font-size: 11px; color: var(--fgd); }
  .err { font-size: 12px; color: var(--r); overflow-wrap: anywhere; }
</style>
