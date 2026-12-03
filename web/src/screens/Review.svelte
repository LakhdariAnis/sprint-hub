<script lang="ts">
  import Header from '../Header.svelte'
  import NoProjects from '../NoProjects.svelte'
  import Copy from '../Copy.svelte'
  import Inline from '../Inline.svelte'
  import Spec from '../Spec.svelte'
  import { say, useKeys } from '../keys.svelte'
  import { nav } from '../nav.svelte'
  import { approveStep, loadDiffstat, loadStep, requestChanges, sprintReviewHash, waitingSprints, type Step } from '../steps'
  import { put, steps } from '../store.svelte'

  let { project, id }: { project?: string; id?: string } = $props()
  // Every project's steps are in the store before the screen shows (nav.svelte.ts); SSE events keep them fresh.
  const error = $derived(nav.failed == null ? '' : 'Cannot load steps. Is hubd running?')

  const started = (s: { runs: { started?: string }[] }) => s.runs.at(-1)?.started ?? ''
  // Newest first: latest run, then the newest sprint, then the highest id.
  const newest = (a: Step, b: Step) => started(b).localeCompare(started(a)) || (b.sprint ?? 0) - (a.sprint ?? 0) || b.step.localeCompare(a.step, undefined, { numeric: true })
  const inState = (state: string) => Object.values(steps).filter((s) => s.state === state).sort(newest)
  // A `review: sprint` step waits in its sprint's review (807), not here.
  const waiting = $derived(inState('done').filter((s) => !s.sprint_branch))
  const sprints = $derived(waitingSprints(Object.values(steps)))
  const changes = $derived(inState('changes'))
  const approved = $derived(inState('approved'))
  const groups = $derived([
    { state: 'done', title: 'Waiting for you', list: waiting, empty: 'Nothing to review.' },
    { state: 'changes', title: 'Changes requested', list: changes, empty: 'None.' },
    { state: 'approved', title: 'Approved', list: approved, empty: 'None yet.' },
  ])

  // No step in the URL: the first waiting one.
  const sel = $derived(project && id ? steps[`${project}/${id}`] : waiting[0])
  const open = (p: string, i: string) => (location.hash = `#/review/${encodeURIComponent(p)}/${encodeURIComponent(i)}`)
  const done = $derived(sel?.tasks.filter((t) => t.state === 'done').length ?? 0)
  const base = $derived(sel?.base ?? 'base')

  // Both moves are only valid from `done`; hubd's refusal (e.g. a merge conflict) shows under the buttons.
  let confirming = $state(false)
  let comment = $state('')
  let busy = $state(false)
  let moveError = $state('')
  // The own-hours field. Empty = not recorded; it never stops the merge.
  let own = $state('')
  let ownBox = $state<HTMLInputElement>()
  $effect(() => {
    if (confirming) ownBox?.focus()
  })
  // Stays after the step leaves `done` and the selection moves on.
  let merged = $state('')
  const move = (run: () => Promise<unknown>) => {
    if (!sel) return
    busy = true
    moveError = ''
    merged = ''
    run().then(() => ((confirming = false), (comment = '')), (e: Error) => (moveError = e.message)).finally(() => (busy = false))
  }
  const approve = () => {
    if (!sel) return
    const [p, i, into, text] = [sel.project, sel.step, base, own.trim()]
    const hours = text ? Number(text.replace(',', '.')) : null
    const good = hours === null || (Number.isFinite(hours) && hours >= 0)
    // Fast review: the next waiting step opens after the merge, so `a` `a` goes down the list.
    const at = waiting.indexOf(sel)
    const next = waiting[at + 1] ?? waiting[at - 1]
    move(() =>
      approveStep(p, i, good ? hours : null).then(({ commit, ...d }) => {
        put(p, d)
        if (next) open(next.project, next.step)
        own = ''
        merged = (commit ? `${i} merged into ${into} as ${commit}, not pushed.` : `${i} approved, nothing to merge.`) + (good ? '' : ` Hours "${text}" not understood: not recorded.`)
      }),
    )
  }
  // `A`: every waiting step, oldest id first per project so stacked branches merge in order.
  // Stops at the first refusal (e.g. a conflict); the rest stay waiting.
  let confirmingAll = $state(false)
  const approveAll = async () => {
    const list = [...waiting].sort((a, b) => a.project.localeCompare(b.project) || a.step.localeCompare(b.step, undefined, { numeric: true }))
    confirmingAll = false
    busy = true
    merged = ''
    let n = 0
    for (const s of list) {
      try {
        const { commit, ...d } = await approveStep(s.project, s.step, null)
        put(s.project, d)
        merged = `${++n}/${list.length} approved` + (commit ? `, ${s.step} merged as ${commit}, not pushed.` : '.')
      } catch (e) {
        open(s.project, s.step)
        say(`${s.project} ${s.step} not approved: ${(e as Error).message}`, true)
        break
      }
    }
    busy = false
  }
  const changesRequested = () => {
    if (!sel) return
    if (!comment.trim()) return void (moveError = 'Write what should change first.')
    move(() => requestChanges(sel.project, sel.step, comment.trim()).then((d) => put(sel.project, d)))
  }
  // A one-line box: pasted lines are joined with spaces (the browser would run them together).
  const paste = (e: ClipboardEvent) => {
    const text = e.clipboardData?.getData('text')
    if (!text || !box) return
    e.preventDefault()
    box.setRangeText(text.replace(/\s*[\r\n]+\s*/g, ' '), box.selectionStart ?? 0, box.selectionEnd ?? 0, 'end')
    comment = box.value
  }

  // j/k walk the three groups as one list; the URL holds the selection.
  const flat = $derived(groups.flatMap((g) => g.list))
  // `sp`: the sprint row that has the focus, -1 when a step has it. The rows are links: Enter on one opens its review.
  let sp = $state(-1)
  const rows = () => document.querySelectorAll<HTMLElement>('.row.sp')
  const step = (d: number) => {
    if (sp >= 0 || (d < 0 && sprints.length && flat.indexOf(sel!) <= 0)) {
      const to = sp + d
      if (to >= 0 && to < sprints.length) return rows()[to].focus()
      if (to < 0 && sp >= 0) return
      if (d < 0) return rows()[sprints.length - 1].focus()
      sp = -1
      return waiting[0] && open(waiting[0].project, waiting[0].step)
    }
    const n = flat[Math.max(0, Math.min(flat.length - 1, flat.indexOf(sel!) + d))]
    if (n) open(n.project, n.step)
  }
  let box = $state<HTMLInputElement>()
  const confirmKey = () => (busy ? undefined : confirmingAll ? approveAll() : confirming && approve())
  useKeys({
    j: () => step(1),
    k: () => step(-1),
    a: () => (sel?.state !== 'done' ? undefined : confirming ? confirmKey() : (confirming = true)),
    y: confirmKey,
    c: () => sel?.state === 'done' && box?.focus(),
    A: () => !busy && waiting.length && (confirmingAll = true),
    Escape: () => ((confirming = false), (confirmingAll = false)),
  })

  let stat = $state<string | null>(null)
  let statError = $state('')
  // Keyed on strings, not on `sel`: `put` makes a new object, so reading `sel` here would reload forever.
  const selProject = $derived(sel?.project)
  const selStep = $derived(sel?.step)
  $effect(() => {
    if (!selProject || !selStep) return
    const [p, i] = [selProject, selStep]
    stat = null
    confirming = false
    own = ''
    moveError = ''
    statError = ''
    loadStep(p, i).then((d) => put(p, d), () => {})
    loadDiffstat(p, i).then((d) => (stat = d), (e: Error) => (statError = e.message))
  })
</script>

<div class="page">
<Header>
  {#snippet crumb()}{waiting.length} waiting for you{/snippet}
  Review
</Header>

<NoProjects />
{#if error}<p class="err">{error}</p>{/if}
{#if merged}<p class="merged" role="status">{merged}</p>{/if}
{#if confirmingAll}
  <div class="all">
    <span>Approve and merge all {waiting.length} waiting steps, own hours not recorded?</span>
    <button class="btn" type="button" onclick={approveAll}>Yes, all <span class="kb">y</span></button>
    <button class="btn ghost" type="button" onclick={() => (confirmingAll = false)}>Cancel <span class="kb">Esc</span></button>
  </div>
{/if}
<div class="grid">
  <section class="pn queue">
    {#each groups as g}
      <div class="gr"><span class="dot s-{g.state}"></span>{g.title.toUpperCase()}<span class="cnt">{g.list.length + (g.state === 'done' ? sprints.length : 0)}</span></div>
      {#if g.state === 'done'}
        {#each sprints as r, i (r.project + '/' + r.sprint)}
          <a class="row sp" href={sprintReviewHash(r.project, r.sprint)} onfocus={() => (sp = i)}>
            <span class="id">S{r.sprint}</span>
            <span class="t">Sprint {r.sprint} review <span class="dim">· {r.merged}/{r.steps.length} steps merged</span></span>
            <span class="id">{r.project}</span>
          </a>
        {/each}
      {/if}
      {#each g.list as s (s.project + '/' + s.step)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="row" class:on={sel === s} role="link" tabindex="0" onclick={() => open(s.project, s.step)} onfocus={() => ((sp = -1), open(s.project, s.step))}>
          <span class="id">{s.step}</span>
          <span class="t">{s.title}</span>
          <span class="id">{s.project}</span>
        </div>
      {:else}
        {#if g.state !== 'done' || !sprints.length}<p class="dim pad">{g.empty}</p>{/if}
      {/each}
    {/each}
  </section>

  {#if sel}
    <div class="detail">
      <section class="pn head">
        <div class="top">
          <h2><span class="id">{sel.step}</span> {sel.title}</h2>
          <span class="chip s-{sel.state}">{sel.state}</span>
        </div>
        <div class="meta">
          <span>{sel.project}</span>
          <span class="mono">{sel.branch ?? '–'}</span>{#if sel.branch}<Copy text={sel.branch} label="branch" />{/if}
          <span>{done}/{sel.tasks.length} tasks</span>
        </div>
        {#if sel.state === 'done'}
          <div class="act">
            {#if confirming}
              <span>{#if sel.branch}Merge <span class="mono">{sel.branch}</span> into <span class="mono">{base}</span>?{:else}Approve? Nothing to merge.{/if}</span>
              <label class="own">Your hours, not overlapping a run
                <input bind:this={ownBox} bind:value={own} inputmode="decimal" placeholder="empty = not recorded" onkeydown={(e) => {
                  if (e.key === 'Escape') confirming = false
                  // No number has these letters: `a` then `a` or `y` still merges with the cursor here.
                  else if (['Enter', 'a', 'y'].includes(e.key) && !busy) (e.preventDefault(), approve())
                }} />
              </label>
              <button class="btn" type="button" disabled={busy} onclick={approve}>Yes, approve <span class="kb">y</span></button>
              <button class="btn ghost" type="button" disabled={busy} onclick={() => (confirming = false)}>Cancel <span class="kb">Esc</span></button>
            {:else}
              <button class="btn" type="button" disabled={busy} onclick={() => (confirming = true)}>Approve <span class="kb">a</span></button>
            {/if}
            <form onsubmit={(e) => (e.preventDefault(), changesRequested())}>
              <input bind:this={box} bind:value={comment} onpaste={paste} oninput={() => (moveError = '')} onkeydown={(e) => e.key === 'Escape' && box?.blur()} placeholder="What should change? (c)" aria-label="Review comment" />
              <button class="btn ghost" type="submit" disabled={busy}>Request changes</button>
            </form>
            {#if moveError}<p class="err in">{moveError}</p>{/if}
          </div>
        {/if}
      </section>

      <div class="two">
        <section class="pn">
          <div class="ph">Report</div>
          <div class="pad">
            {#each sel.runs as r}
              <p class="mono dim">{r.started?.slice(0, 16).replace('T', ' ')} · {r.minutes ?? '?'} min</p>
            {:else}
              <p class="dim">No runs.</p>
            {/each}
            {#if sel.review?.comment}<p><span class="dim">Your last comment:</span> {sel.review.comment}</p>{/if}
            {#if sel.spec}<Spec text={sel.spec} />{/if}
          </div>
        </section>
        <div class="col">
          <section class="pn">
            <div class="ph">Diffstat <span class="n">{base}...{sel.branch ?? '–'}</span></div>
            {#if statError}<p class="err in">{statError}</p>
            {:else if stat === null}<p class="dim pad">Loading…</p>
            {:else if stat}<pre class="pad">{stat}</pre>
            {:else}<p class="dim pad">No changes against {base}.</p>{/if}
          </section>
          <section class="pn">
            <div class="ph">Checklist <span class="n">{done}/{sel.tasks.length}</span></div>
            {#each sel.tasks as t}
              <div class="task {t.state}"><span class="mk">{t.state === 'done' ? '✓' : t.state === 'doing' ? '●' : '○'}</span><Inline text={t.text} /></div>
            {:else}
              <p class="dim pad">No checklist.</p>
            {/each}
          </section>
        </div>
      </div>
    </div>
  {:else}
    <p class="dim pad">Select a step.</p>
  {/if}
</div>
</div>

<style>
  .dim { color: var(--fgd); }
  .pad { padding: 12px 16px; margin: 0; }
  .pad > p { margin: 0 0 10px; }
  .id { font: 12.5px var(--mono); color: var(--fg2); }
  .err { margin: 0 20px 14px; padding: 8px 12px; border: 1px solid var(--r); border-radius: 6px; color: var(--r); }
  .err.in { margin: 12px 16px; }
  .all { flex: none; display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin: 0 28px 6px; }
  .merged { flex: none; margin: 0 28px 6px; color: var(--g); font: 13px var(--mono); overflow-wrap: anywhere; }
  /* Fills the window: no page scroll. The queue, Report, Diffstat and Checklist scroll inside their panes; the head with the action bar stays. */
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; }
  .grid { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 4fr) minmax(0, 8fr); gap: 20px; padding: 8px 28px 22px; align-items: stretch; }
  .detail, .col { display: grid; gap: 20px; min-width: 0; min-height: 0; }
  .detail { grid-template-rows: auto minmax(0, 1fr); }
  .col { grid-template-rows: minmax(0, 1fr) minmax(0, 1fr); }
  .two { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 20px; min-height: 0; }
  .queue, .two .pn { overflow-y: auto; }
  /* Rows keep their height: a shrinking flex row would run its text over the next row. */
  .queue > :global(*) { flex-shrink: 0; }
  .ph { position: sticky; top: 0; background: var(--dk); z-index: 1; }
  .gr:not(:first-child) { margin-top: 6px; border-top: 1px solid var(--sel); }
  .cnt { margin-left: auto; }
  .row { display: grid; grid-template-columns: 36px minmax(0, 1fr) auto; align-items: center; column-gap: 12px; min-height: 44px; padding: 0 16px; border-bottom: 1px solid var(--sel); cursor: pointer; font-size: 14px; }
  a.row { color: inherit; text-decoration: none; }
  .row:hover, .row:focus { background: var(--lt); }
  .row.on { background: var(--sel); box-shadow: inset 3px 0 0 var(--ac); }
  .head { padding: 16px 20px; gap: 10px; }
  .top { display: flex; align-items: center; gap: 12px; }
  h2 { font-size: 20px; font-weight: 500; margin: 0; flex: 1; min-width: 0; }
  h2 .id { font-size: 15px; margin-right: 6px; }
  .meta { display: flex; align-items: center; gap: 14px; flex-wrap: wrap; font-size: 13px; color: var(--fg2); }
  .act { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding-top: 10px; border-top: 1px solid var(--sel); }
  .act form { display: flex; flex: 1; gap: 8px; min-width: 260px; }
  .act input { flex: 1; height: 34px; padding: 0 10px; border: 1px solid var(--mu); border-radius: 7px; background: var(--bg); }
  .act .err { flex-basis: 100%; margin: 0; }
  .own { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; font-size: 13px; color: var(--fg2); }
  .act .own input { flex: none; width: 170px; }
  .btn { height: 34px; padding: 0 14px; display: inline-flex; align-items: center; gap: 8px; border-radius: 7px; border: 1px solid var(--g); background: var(--g); color: var(--bg); font-weight: 600; cursor: pointer; }
  .btn .kb { background: color-mix(in srgb, var(--bg) 25%, transparent); color: var(--bg); }
  .btn.ghost { background: transparent; color: var(--fg); border-color: var(--mu); font-weight: 400; }
  .btn:disabled { opacity: 0.6; cursor: default; }
  pre { margin: 0; font: 12px var(--mono); white-space: pre-wrap; }
  .task { padding: 8px 16px; border-bottom: 1px solid var(--sel); font-size: 13.5px; }
  .task:last-child { border-bottom: 0; }
  .task.done { color: var(--fgd); }
  .mk { display: inline-block; width: 18px; color: var(--fgm); }
  .done .mk { color: var(--g); }
  .doing .mk { color: var(--ac); }
  @container (max-width: 1060px) {
    .grid { grid-template-columns: minmax(0, 2fr) minmax(0, 5fr); gap: 12px; padding: 8px 16px 14px; }
    .detail, .col { gap: 12px; }
    .two { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 12px; }
    .row { grid-template-columns: 36px minmax(0, 1fr); padding: 0 12px; }
    .row > :last-child { display: none; }
    .head { padding: 12px 14px; }
    .act form { min-width: 0; flex-basis: 100%; }
  }
  /* List on top, detail below; the head with the action bar stays, Report, Diffstat and Checklist scroll under it. */
  @container (max-width: 700px) {
    .grid { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) minmax(0, 3fr); gap: 10px; padding: 8px 12px 12px; }
    .detail, .col { gap: 10px; }
    .two { display: flex; flex-direction: column; overflow-y: auto; gap: 10px; }
    .col { display: contents; }
    .two .pn { flex: none; overflow: visible; }
    .head { padding: 10px 12px; gap: 6px; }
    h2 { font-size: 17px; }
    .row { min-height: 38px; }
  }
  @container (max-height: 640px) {
    .grid { gap: 10px; padding-bottom: 10px; }
    .detail, .col, .two { gap: 10px; }
    .head { padding: 10px 14px; gap: 6px; }
    h2 { font-size: 17px; }
    .row { min-height: 38px; }
  }
</style>
