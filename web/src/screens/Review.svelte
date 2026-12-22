<script module lang="ts">
  // The step on show, by key, and its place: kept while Anis is on another page.
  let kept = $state({ sel: '', at: 0 })
</script>

<script lang="ts">
  import Header from '../Header.svelte'
  import Report from '../Report.svelte'
  import { useKeys } from '../keys.svelte'
  import { hub, tintOf } from '../hub.svelte'
  import { reportOf, reportsSeen } from '../report.svelte'
  import { splitNeeds, toReview } from '../review'
  import { inView } from '../scroll'
  import { key, steps } from '../store.svelte'
  import { tick } from 'svelte'

  const groups = $derived(toReview(Object.values(steps), hub.archived))
  const list = $derived(groups.flatMap((g) => g.steps))
  const keys = $derived(list.map((s) => key(s.project, s.step)))
  // By key, so a step that joins the list does not move the selection.
  const at = $derived(Math.max(0, keys.indexOf(kept.sel)))
  const cur = $derived(hub.allSteps ? list[at] : undefined)
  // The selected step left the list (checked or rerun elsewhere): the one now in its place.
  $effect(() => {
    if (!hub.allSteps || !list.length) return
    const i = keys.indexOf(kept.sel)
    if (i >= 0) kept.at = i
    else kept.sel = keys[Math.min(kept.at, keys.length - 1)]
  })

  // Which of them ask something of Anis: their row has a mark. Each report is read once, again after a report event.
  let asks = $state<Record<string, boolean>>({})
  const read = new Set<string>()
  $effect(() => {
    if (!hub.allSteps) return
    for (const s of list) {
      const k = key(s.project, s.step)
      const once = `${k} ${reportsSeen.n}`
      if (read.has(once)) continue
      read.add(once)
      reportOf(s.project, s.step).then((r) => (asks[k] = typeof r !== 'string' && splitNeeds(r.text).has))
    }
  })

  const show = (i: number) => {
    if (!cur) return
    kept.sel = keys[Math.max(0, Math.min(keys.length - 1, i))]
    tick().then(() => inView('.list .row', '.f'))
  }
  let pane = $state<HTMLElement>()
  const scroll = (d: number) => pane?.scrollBy({ top: d * pane.clientHeight * 0.85, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' })
  const hashOf = (project: string, id: string) => `#/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}`
  const nameOf = (project: string) => hub.names[project] ?? project
  const sprintOf = (n: number | null) => (n === null ? 'no sprint' : `Sprint ${n}`)

  useKeys({
    j: () => show(at + 1),
    k: () => show(at - 1),
    ' ': () => scroll(1),
    ShiftSpace: () => scroll(-1),
    Enter: () => cur && (location.hash = hashOf(cur.project, cur.step)),
  })
</script>

{#snippet mark()}<span class="mark" role="img" aria-label="needs something from you" title="Needs from you">?</span>{/snippet}

<div class="page">
  <Header>Review{#if hub.allSteps && list.length}<span class="count">{` · ${list.length} to check`}</span>{/if}</Header>

  {#if !hub.allSteps}
    <p class="calm">Loading…</p>
  {:else if !cur}
    <p class="calm">Nothing to check. <a href="#/now">Go to Now</a></p>
  {:else}
    <!-- Half screen: the list is this one line. -->
    <p class="one">
      <span class="kb">k</span> <b>{at + 1} of {list.length}</b> <span class="kb">j</span>
      <span class="t"><span style="color: {tintOf(cur.project)}">{nameOf(cur.project)}</span> · {sprintOf(cur.sprint)}</span>
      {#if asks[keys[at]]}{@render mark()}{/if}
    </p>
    <div class="body">
      <nav class="list" aria-label="Steps to check">
        {#each groups as g (`${g.project}/${g.sprint}`)}
          <section>
            <h2><span style="color: {tintOf(g.project)}">{nameOf(g.project)}</span> · {sprintOf(g.sprint)}</h2>
            {#each g.steps as s (s.step)}
              {@const k = key(s.project, s.step)}
              <!-- A click selects and keeps no focus: the next ↵ opens the step. -->
              <button type="button" class="row" class:f={s === cur} aria-current={s === cur} title={s.title} onmousedown={(e) => e.preventDefault()} onclick={() => show(keys.indexOf(k))}>
                <span class="id">{s.step}</span><span class="t">{s.title}</span>
                {#if asks[k]}{@render mark()}{/if}
              </button>
            {/each}
          </section>
        {/each}
      </nav>
      <article class="pn">
        <h2><span class="id">{cur.step}</span> <span class="t">{cur.title}</span><a class="open" href={hashOf(cur.project, cur.step)}><span class="kb">↵</span> open step</a></h2>
        <!-- Another step: a new pane, so it starts at the top. -->
        {#key key(cur.project, cur.step)}
          <div class="rep" bind:this={pane}><Report project={cur.project} id={cur.step} /></div>
        {/key}
      </article>
    </div>
  {/if}
</div>

<style>
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; }
  .count { color: var(--fg2); }
  .calm { margin: 0; padding: 8px 28px; color: var(--fgd); }
  .body { flex: 1; min-height: 0; display: grid; grid-template-columns: 280px minmax(0, 1fr); gap: 14px; padding: 0 28px 18px; }
  .list { min-height: 0; overflow: auto; }
  section { margin-bottom: 14px; }
  h2 { margin: 0; font: 12px var(--mono); color: var(--fg2); }
  section h2 { padding: 4px 10px 6px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .row { display: flex; align-items: center; gap: 10px; width: 100%; min-height: 34px; padding: 0 10px; border: 0; border-left: 3px solid transparent; border-radius: 6px; background: none; color: var(--fg2); font: inherit; text-align: left; cursor: pointer; }
  .row:hover { background: var(--lt); }
  .row.f { background: var(--sel); color: var(--fg); border-left-color: var(--ac); }
  .mark { margin-left: auto; flex: none; background: var(--y); color: var(--bg); border-radius: 8px; padding: 0 6px; font: 700 10.5px/16px var(--mono); }
  .id { font: 12px var(--mono); flex: none; }
  .t { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pn { min-width: 0; min-height: 0; display: flex; flex-direction: column; border: 1px solid var(--sel); border-radius: 10px; background: var(--dk); }
  .pn h2 { display: flex; align-items: baseline; gap: 10px; padding: 12px 18px; border-bottom: 1px solid var(--sel); font: inherit; color: var(--fg); }
  .open { margin-left: auto; flex: none; font-size: 13px; color: var(--fg2); text-decoration: none; }
  .rep { flex: 1; min-height: 0; overflow: auto; padding: 14px 18px; }
  .one { display: none; }
  @container (max-width: 800px) {
    .list { display: none; }
    .body { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); padding: 0 16px 12px; }
    .one { display: flex; align-items: center; gap: 8px; margin: 0; padding: 0 16px 10px; font-size: 13px; color: var(--fg2); white-space: nowrap; }
    .one b { color: var(--fg); }
    .one .t { margin-left: 6px; }
    .calm { padding: 8px 16px; }
  }
</style>
