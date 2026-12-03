<script lang="ts">
  import { parseDiff, totals } from './diff'
  import { useKeys } from './keys.svelte'

  // `cmd`: what to run in a terminal for the whole diff, shown when it was cut.
  // `own` false: the screen takes the keys (a tabbed screen has its own) and calls `keymap` for these.
  let { text, truncated = false, cmd = 'git diff', own = true }: { text: string; truncated?: boolean; cmd?: string; own?: boolean } = $props()

  const BIG = 400
  const files = $derived(parseDiff(text))
  const sum = $derived(totals(files))
  let cur = $state(0)
  // Files the reader opened or closed by hand; the rest follow their size.
  let flip = $state<Record<number, boolean>>({})
  $effect(() => {
    text
    cur = 0
    flip = {}
  })
  // A rename or binary file has one line only: nothing to fold.
  const closed = (i: number) => !!files[i].hunks.length && (flip[i] ?? files[i].shown > BIG)
  const toggle = (i: number) => files[i].hunks.length && (flip[i] = !closed(i))
  const at = $derived(Math.min(cur, files.length - 1))
  const jump = (i: number) => {
    cur = Math.max(0, Math.min(files.length - 1, i))
    document.getElementById(`diff-file-${cur}`)?.scrollIntoView({ block: 'start' })
  }
  export const keymap = {
    ']': () => jump(at + 1),
    '[': () => jump(at - 1),
    j: () => jump(at + 1),
    k: () => jump(at - 1),
    Enter: () => jump(at),
    z: () => files.length && toggle(at),
  }
  // svelte-ignore state_referenced_locally
  if (own) useKeys(keymap)
  const mark = { add: '+', del: '−', ctx: ' ', note: '' }
</script>

<div class="diff">
  {#if truncated}
    <p class="cut" role="status">diff cut at 1 MB, see <code>{cmd}</code></p>
  {/if}
  {#if !files.length}
    <p class="none">No changes.</p>
  {:else}
    <nav class="list" aria-label="Changed files">
      <div class="sum">{files.length} {files.length === 1 ? 'file' : 'files'} <span class="a">+{sum.add}</span> <span class="d">−{sum.del}</span></div>
      {#each files as f, i}
        <button class="row" class:cur={i === at} onclick={() => jump(i)}>
          <span class="p">{f.path}</span>
          <span class="n">{#if f.status === 'binary'}binary{:else if f.status === 'renamed' && !f.hunks.length}renamed{:else}<span class="a">+{f.add}</span> <span class="d">−{f.del}</span>{/if}</span>
        </button>
      {/each}
    </nav>
    {#each files as f, i}
      <section class="file" class:cur={i === at} id="diff-file-{i}">
        <button class="head" aria-expanded={!closed(i)} onclick={() => { cur = i; toggle(i) }}>
          <span class="tw">{closed(i) ? '▸' : '▾'}</span>
          <span class="p">{#if f.from}{f.from} → {/if}{f.path}</span>
          {#if f.status === 'added'}<span class="tag">new</span>{:else if f.status === 'deleted'}<span class="tag">deleted</span>{/if}
          <span class="n"><span class="a">+{f.add}</span> <span class="d">−{f.del}</span></span>
        </button>
        {#if closed(i)}
          <p class="fold">{f.shown} lines hidden, <kbd>z</kbd> opens</p>
        {:else if f.status === 'binary'}
          <p class="fold">Binary file changed.</p>
        {:else if !f.hunks.length}
          <p class="fold">{f.status === 'renamed' ? `Renamed from ${f.from}, no content change.` : 'No content change.'}</p>
        {:else}
          {#each f.hunks as h}
            <div class="hh">{h.head}</div>
            {#each h.lines as l}
              <div class="ln {l.kind}"><span class="no">{l.old ?? ''}</span><span class="no">{l.new ?? ''}</span><span class="sg">{mark[l.kind]}</span><span class="tx">{l.kind === 'note' ? `⏎ ${l.text}` : l.text}</span></div>
            {/each}
          {/each}
        {/if}
      </section>
    {/each}
  {/if}
</div>

<style>
  .diff { min-width: 0; font: 12.5px/1.55 var(--mono); }
  .cut { margin: 0 0 10px; padding: 6px 12px; border: 1px solid var(--y); border-radius: 6px; color: var(--y); }
  .none { color: var(--fgd); margin: 8px 0; }
  .a { color: var(--g); }
  .d { color: var(--r); }
  .list { background: var(--dk); border: 1px solid var(--sel); border-radius: 8px; margin-bottom: 12px; overflow: hidden; }
  .sum { padding: 6px 12px; border-bottom: 1px solid var(--sel); color: var(--fgd); }
  .row, .head { display: flex; gap: 12px; width: 100%; align-items: baseline; text-align: left; background: none; border: 0; padding: 4px 12px; cursor: pointer; font: inherit; }
  .row.cur { background: var(--sel); box-shadow: inset 3px 0 var(--ac); }
  .p { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .n { flex: none; white-space: nowrap; color: var(--fgd); }
  .file { background: var(--dk); border: 1px solid var(--sel); border-radius: 8px; margin-bottom: 12px; overflow: hidden; scroll-margin-top: 8px; }
  .file.cur { border-color: var(--ac); }
  .head { background: var(--dkr); font-weight: 600; padding: 6px 12px; }
  .tw { flex: none; color: var(--fgd); }
  .tag { flex: none; color: var(--fgd); font-weight: 400; }
  .fold { margin: 0; padding: 6px 12px; color: var(--fgd); }
  .hh { padding: 2px 12px; color: var(--fgd); background: var(--dkr); overflow-wrap: anywhere; }
  /* Text stays --fg on a 16 % tint of the state colour: the same pair theme.py checks for chips (>= 4.2:1). */
  .ln { display: grid; grid-template-columns: 4ch 4ch 2ch minmax(0, 1fr); gap: 0 6px; padding: 0 12px 0 6px; }
  .ln.add { background: color-mix(in srgb, var(--g) 16%, var(--dk)); }
  .ln.del { background: color-mix(in srgb, var(--r) 16%, var(--dk)); }
  .add .sg { color: var(--g); }
  .del .sg { color: var(--r); }
  .no { text-align: right; color: var(--fgm); user-select: none; }
  .tx { white-space: pre-wrap; overflow-wrap: anywhere; tab-size: 4; }
  .note .tx { color: var(--fgd); font-style: italic; }
</style>
