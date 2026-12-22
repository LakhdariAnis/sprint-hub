<script lang="ts">
  // The Search runs tab of the Internship project (1007): the rows of search-log.md, newest first. `r` starts a search on claude.ai, `c` checks its results in a chat.
  import { inView } from '../scroll'
  import { say } from '../keys.svelte'
  import { CHECK_PROMPT, CLAUDE_AI, loadSearchPrompt, loadSearches, newLine, runDate, type Search } from '../internship'
  import { chatWith } from '../chat.svelte'
  import { internship } from '../store.svelte'

  let { project }: { project: string } = $props()
  let runs = $state.raw<Search[] | null>(null)
  let failed = $state<string | null>(null)
  let at = $state(0)
  let detail = $state(false) // `enter`: the full text of the run
  let byHand = $state<string | null>(null) // the search prompt, when the clipboard refused it

  const load = () => loadSearches().then((r) => ((runs = r), (failed = null)), (e: Error) => (failed = e.message))
  $effect(() => {
    void internship.version
    load()
  })

  const list = $derived(runs ?? [])
  const idx = $derived(Math.min(at, Math.max(0, list.length - 1)))
  const sel = $derived<Search | undefined>(list[idx])

  export function move(d: number) {
    at = Math.max(0, Math.min(idx + d, list.length - 1))
  }
  export function enter() {
    byHand = null
    if (sel) detail = !detail
  }
  export function escape() {
    if (byHand !== null) return !(byHand = null)
    return detail ? !(detail = false) : false
  }
  // Copy first: the new tab takes the focus, and without it the clipboard refuses.
  export async function start() {
    let prompt: string
    try {
      prompt = await loadSearchPrompt()
    } catch (e) {
      return say(`No search prompt: ${(e as Error).message}`, true)
    }
    try {
      await navigator.clipboard.writeText(prompt)
      byHand = null
      say('Prompt copied: paste it on claude.ai, Research on; then c')
    } catch {
      byHand = prompt
      say('Cannot copy: select the prompt and copy it by hand', true)
    }
    window.open(CLAUDE_AI, '_blank', 'noopener')
  }
  export const check = () => chatWith(project, CHECK_PROMPT)

  $effect(() => {
    void [idx, list.length]
    inView('.runs .lr')
  })
  const empty = $derived(failed ?? (runs ? 'No run in search-log.md yet. r starts one.' : '…'))
</script>

<div class="runs">
  <section class="pn f lst" aria-label="Search runs">
    <div class="ph">Search runs<span class="r"><span class="file">search-log.md ·</span> <span class="kb">r</span> search on claude.ai <span class="kb">c</span> check results</span></div>
    <div class="th row"><span>Date</span><span>What was searched</span><span>What was new</span></div>
    <div class="scroll">
      {#each list as s, i (s.date)}
        {@const d = runDate(s)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="lr row tr" class:f={i === idx} role="button" tabindex="0" aria-label="{d.day}, {newLine(s)}" onclick={() => ((at = i), (detail = true))}>
          <span class="dl"><b>{d.day}</b>{#if d.label}<span class="mono dim">{d.label}</span>{/if}</span>
          <span class="what">{s.what}</span>
          <span class="new">{newLine(s)}</span>
        </div>
      {:else}
        <p class="dim pad">{empty}</p>
      {/each}
    </div>
  </section>
  {#if byHand !== null}
    <section class="pn rd" aria-label="Search prompt">
      <div class="ph">Copy this by hand<span class="r"><span class="kb">Esc</span> close</span></div>
      <div class="body scroll"><pre>{byHand}</pre></div>
    </section>
  {:else if detail && sel}
    {@const d = runDate(sel)}
    <section class="pn rd" aria-label="Run">
      <div class="ph">{d.day}<span class="r"><span class="kb">↵</span> close</span></div>
      <div class="body scroll">
        {#if d.label}<p class="mono dim">{d.label}</p>{/if}
        <h3>What was searched</h3>
        <p>{sel.what}</p>
        <h3>What was new</h3>
        <p>{sel.new}</p>
      </div>
    </section>
  {/if}
</div>

<style>
  .runs { flex: 1; min-height: 0; padding: 8px 28px 22px; display: grid; gap: 20px; align-items: stretch; grid-template-columns: minmax(0, 1fr); }
  .runs:has(.rd) { grid-template-columns: minmax(0, 1fr) 420px; }
  .dim { color: var(--fgm); }
  .pad { padding: 12px 16px; margin: 0; }
  .scroll { overflow-y: auto; min-height: 0; flex: 1; }
  .lst { min-height: 0; }
  .lst .ph, .lst .ph .r { white-space: nowrap; }
  .row { padding: 8px 14px; display: grid; align-items: center; gap: 14px; cursor: pointer; min-width: 0; grid-template-columns: 190px minmax(0, 1fr) minmax(0, 1.3fr); }
  .row:hover { background: var(--lt); }
  .row.f:hover { background: var(--sel); }
  .th { cursor: default; min-height: 32px; padding-top: 0; padding-bottom: 0; font: 11px var(--mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--fgm); background: var(--bg); border-bottom: 1px solid var(--sel); flex: none; }
  .th:hover { background: var(--bg); }
  .th span { font: inherit; color: inherit; }
  .dl { display: flex; flex-direction: column; min-width: 0; }
  .dl b { font: 700 12.5px var(--mono); white-space: nowrap; }
  .dl .dim { font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .what, .new { font-size: 13px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .what { color: var(--fg2); }
  .body { padding: 14px 18px; display: flex; flex-direction: column; gap: 6px; }
  .body p { margin: 0 0 8px; font-size: 13.5px; line-height: 1.5; overflow-wrap: anywhere; }
  pre { margin: 0; font: 12.5px/1.5 var(--mono); white-space: pre-wrap; overflow-wrap: anywhere; user-select: all; }
  h3 { margin: 6px 0 0; font: 11px var(--mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--fgm); font-weight: 400; }
  /* Half screen: the full text goes under the list, the searched column goes. */
  @container (max-width: 1060px) {
    .runs { padding: 8px 16px 14px; gap: 12px; }
    .file { display: none; }
    .runs:has(.rd) { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) minmax(0, 52%); }
    .row { grid-template-columns: 112px minmax(0, 1fr); }
    .row > .what { display: none; }
    .th > :nth-child(2) { display: none; }
  }
</style>
