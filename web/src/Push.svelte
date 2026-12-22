<script lang="ts">
  import { inView } from './scroll'
  import { onMount, tick } from 'svelte'
  import { keys } from './keys.svelte'
  import { loadPush } from './hub.svelte'
  import { askAll, askOne, canPush, plural, pushAll, pushOne, type PushRow } from './push'
  import { pushes } from './store.svelte'

  let { cancel }: { cancel: () => void } = $props()
  // How a push went, by project: `ok`, or git's error line. A pushed row stays (dimmed, no button) until the panel closes.
  let result = $state<Record<string, string>>({})
  let kept = $state<Record<string, PushRow>>({})
  let open = $state<string[]>([])
  let at = $state(0)
  let asking = $state<'all' | string | null>(null)
  let busy = $state(false)
  let root = $state<HTMLElement>()

  // The rows hubd lists, then the ones pushed meanwhile (they left hubd's list).
  const rows = $derived([...pushes.rows, ...Object.values(kept).filter((k) => !pushes.rows.some((r) => r.project === k.project))])
  const live = $derived(canPush(pushes.rows).filter((r) => result[r.project] !== 'ok'))
  const cur = $derived(rows[Math.min(at, rows.length - 1)])
  const question = $derived(
    asking === 'all' ? askAll(live) : asking ? askOne(rows.find((r) => r.project === asking)!) : '',
  )

  onMount(() => {
    loadPush()
    tick().then(() => root?.focus())
  })

  // Instant: the row, opened or not, stays in view.
  $effect(() => {
    void at
    inView('.box .list .row', '.sel')
  })

  const refocus = () => tick().then(() => root?.focus())
  const ask = (what: 'all' | string) => {
    if (busy) return
    if (what === 'all' ? live.length : rows.find((r) => r.project === what)?.can_push) (asking = what), refocus()
  }
  async function confirm() {
    const what = asking
    if (!what || busy) return
    busy = true
    asking = null
    refocus()
    try {
      for (const r of what === 'all' ? live : [rows.find((x) => x.project === what)!]) kept[r.project] = r
      if (what === 'all') {
        const { rows: done, error } = await pushAll()
        for (const d of done ?? []) result[d.project] = d.pushed ? 'ok' : (d.error ?? 'push failed')
        if (error) for (const r of live) result[r.project] ??= error
      } else {
        const { error } = await pushOne(what)
        result[what] = error ?? 'ok'
      }
    } finally {
      busy = false
      await loadPush()
      refocus() // the clicked button is gone
    }
  }
  const toggle = (p: string) => (open = open.includes(p) ? open.filter((x) => x !== p) : [...open, p])

  // Every key stays in the panel (j, k, ? would act on the screen behind it), except Ctrl+K.
  function onkey(e: KeyboardEvent) {
    if (e.isComposing) return
    if (e.ctrlKey && e.key.toLowerCase() === 'k') return
    e.stopPropagation()
    const onButton = (e.target as HTMLElement).closest('button')
    if (asking) {
      if (e.key === 'y' || e.key === 'Enter') confirm()
      else if (e.key === 'n' || e.key === 'Escape') (asking = null), refocus()
      else return
    } else if (e.key === 'Escape') cancel()
    else if (e.key === 'j' || e.key === 'ArrowDown') at = Math.min(rows.length - 1, at + 1)
    else if (e.key === 'k' || e.key === 'ArrowUp') at = Math.max(0, at - 1)
    else if (e.key === 'Enter' && onButton) return
    else if (e.key === 'Enter') cur && toggle(cur.project)
    else if (e.key === 'ArrowRight') cur && !open.includes(cur.project) && toggle(cur.project)
    else if (e.key === 'ArrowLeft') cur && open.includes(cur.project) ? toggle(cur.project) : cancel()
    else if (e.key === 'p' && cur) ask(cur.project)
    else if (e.key === 'a') ask('all')
    else return
    e.preventDefault()
  }
</script>

<div class="back" role="presentation" onclick={cancel}>
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <div class="box" role="dialog" aria-modal="true" aria-label="Push" tabindex="-1" bind:this={root} onkeydown={onkey} onclick={(e) => e.stopPropagation()}>
    <h2>Push</h2>
    <div class="list">
      {#each rows as r, i (r.project)}
        {@const res = result[r.project]}
        <div class="row" class:sel={i === at} data-project={r.project}>
          <button class="head" type="button" aria-expanded={open.includes(r.project)} onclick={() => ((at = i), toggle(r.project))}>
            <span class="nm">{r.project}</span>
            <span class="id">{r.base} → {r.upstream ?? 'no upstream'}</span>
            <span class="id">{plural(r.ahead, 'commit')}</span>
          </button>
          {#if res === 'ok'}
            <span class="ok">pushed ✔</span>
          {:else if r.can_push}
            <button class="go" type="button" disabled={busy} onclick={() => ((at = i), ask(r.project))}>Push <span class="kb">p</span></button>
          {:else}
            <span class="why">{r.reason}</span>
          {/if}
          {#if res && res !== 'ok'}<p class="err" role="alert">{res}</p>{/if}
          {#if open.includes(r.project)}
            <ul>
              {#each r.commits as c}<li>{c}</li>{/each}
              {#if r.more}<li class="dim">and {r.more} more</li>{/if}
            </ul>
          {/if}
        </div>
      {/each}
      {#if !pushes.rows.length}<p class="dim">Everything is pushed</p>{/if}
    </div>
    {#if asking}
      <div class="ask" role="alertdialog" aria-label="Confirm push">
        <p>{question}</p>
        <div class="bt">
          <button class="yes" type="button" onclick={confirm}>Push <span class="kb">y</span></button>
          <button class="no" type="button" onclick={() => ((asking = null), refocus())}>Cancel <span class="kb">Esc</span></button>
        </div>
      </div>
    {:else}
      <div class="bt">
        {#if live.length}<button class="yes" type="button" disabled={busy} onclick={() => ask('all')}>Push all ({live.length}) <span class="kb">a</span></button>{/if}
        <button class="no" type="button" onclick={cancel}>Close <span class="kb">Esc</span></button>
      </div>
    {/if}
  </div>
</div>

<style>
  .back { position: fixed; inset: 0; background: color-mix(in srgb, var(--bg) 80%, transparent); display: grid; place-items: center; z-index: 20; padding: 16px; }
  .box { background: var(--dkr); border: 2px solid var(--y); border-radius: 12px; padding: 20px 24px; width: min(620px, 100%); max-height: 100%; display: flex; flex-direction: column; gap: 12px; box-shadow: 0 20px 60px rgb(0 0 0 / 0.5); outline: none; }
  h2 { font-size: 20px; margin: 0; flex: none; }
  .list { min-height: 0; overflow-y: auto; }
  p { margin: 0; font-size: 14px; line-height: 1.5; color: var(--fg2); overflow-wrap: anywhere; }
  .dim { color: var(--fgd); }
  .err { flex-basis: 100%; color: var(--r); font: 12.5px var(--mono); }
  .row { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; padding: 6px 8px; border-bottom: 1px solid var(--sel); }
  .row.sel { background: var(--sel); box-shadow: inset 3px 0 0 var(--ac); }
  .head { all: unset; cursor: pointer; flex: 1 1 260px; min-width: 0; display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 12px; }
  .head:focus-visible { outline: 1px solid var(--ac); }
  .nm { font-weight: 600; overflow-wrap: anywhere; }
  .id { font: 12.5px var(--mono); color: var(--fg2); overflow-wrap: anywhere; }
  .ok { color: var(--g); font-size: 14px; }
  .why { color: var(--y); font-size: 13px; overflow-wrap: anywhere; }
  ul { flex-basis: 100%; margin: 0; padding: 0 0 0 16px; list-style: none; font: 12.5px var(--mono); color: var(--fg2); overflow-wrap: anywhere; }
  .ask { flex: none; display: flex; flex-direction: column; gap: 10px; }
  .bt { flex: none; display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap; }
  button { height: 38px; padding: 0 16px; border-radius: 8px; font-size: 14px; display: inline-flex; align-items: center; gap: 10px; cursor: pointer; border: 1px solid var(--mu); background: var(--dk); color: var(--fg); }
  .go { height: 30px; padding: 0 12px; }
  .yes { background: var(--y); color: var(--bg); border-color: var(--y); font-weight: 600; }
  .yes .kb { background: var(--bg); color: var(--y); }
</style>
