<script module lang="ts">
  // The step on show, by key, and its place: kept while Anis is on another page.
  let kept = $state({ sel: '', at: 0 })
  // What Anis typed for a step and did not send yet.
  let drafts = $state<Record<string, string>>({})

  // Now's Needs you: the page opens on this step.
  export const showOnReview = (project: string, id: string) => (kept.sel = `${project}/${id}`)
</script>

<script lang="ts">
  import AccountTag from '../AccountTag.svelte'
  import Approve from '../Approve.svelte'
  import DiffView from '../DiffView.svelte'
  import Header from '../Header.svelte'
  import Report from '../Report.svelte'
  import { say, useKeys } from '../keys.svelte'
  import { hub, tintOf } from '../hub.svelte'
  import { openReport, reportOf, reportsSeen, stepBase } from '../report.svelte'
  import { splitNeeds, toReview, type Group } from '../review'
  import { inView } from '../scroll'
  import { approveWith, checkStep, loadDiff, loadStep, requestChanges, uncheckStep, sprintReviewHash, type Step, type StepDiff } from '../steps'
  import { key, put, steps } from '../store.svelte'
  import { tick } from 'svelte'

  const groups = $derived(toReview(Object.values(steps), hub.archived))
  const list = $derived(groups.flatMap((g) => g.steps))
  // What j / k walk: each step, and a fully checked sprint's `Approve sprint` in its group's place.
  const sprintKey = (g: Group) => `${g.project}#${g.sprint}`
  const keys = $derived(groups.flatMap((g) => (g.approve ? [sprintKey(g)] : g.steps.map((s) => key(s.project, s.step)))))
  // By key, so a step that joins the list does not move the selection.
  const at = $derived(Math.max(0, keys.indexOf(kept.sel)))
  const cur = $derived(hub.allSteps ? list.find((s) => key(s.project, s.step) === keys[at]) : undefined)
  const ready = $derived(hub.allSteps ? groups.find((g) => g.approve && sprintKey(g) === keys[at]) : undefined)
  // The selected step left the list (checked or rerun elsewhere): the one now in its place.
  $effect(() => {
    if (!hub.allSteps || !keys.length) return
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
      reportOf(stepBase(s.project, s.step)).then((r) => (asks[k] = typeof r !== 'string' && splitNeeds(r.text).has))
    }
  })

  const show = (i: number) => {
    if (!keys.length || !hub.allSteps) return
    kept.sel = keys[Math.max(0, Math.min(keys.length - 1, i))]
    code = null
    tick().then(() => inView('.list .row', '.f'))
  }
  let pane = $state<HTMLElement>()
  const scroll = (d: number) => pane?.scrollBy({ top: d * pane.clientHeight * 0.85 })
  const hashOf = (project: string, id: string) => `#/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}`
  const keepFocus = (e: MouseEvent) => e.preventDefault()
  const nameOf = (project: string) => hub.names[project] ?? project
  const sprintOf = (n: number | null) => (n === null ? 'no sprint' : `Sprint ${n}`)

  // `y` `c` `a` `u` act on the step on show; it then leaves the list and the next one takes its place.
  let busy = $state(false)
  let undo = $state<Step | null>(null) // the last `y` since the page opened
  let writing = $state('') // the step whose comment box is open
  let approving = $state<{ k: string; base: string } | null>(null)
  let own = $state('')
  let box = $state<HTMLInputElement>()
  const here = $derived(cur ? keys[at] : '')
  const commenting = $derived(!!here && writing === here)
  const confirming = $derived(approving && approving.k === here ? approving : null)
  $effect(() => box?.focus())

  async function act(what: string, run: () => Promise<void>) {
    if (busy) return
    busy = true
    try {
      await run()
    } catch (e) {
      say(`${what}: ${(e as Error).message}`, true)
    } finally {
      busy = false
    }
  }
  const check = () => {
    const s = cur
    if (s)
      act('Check failed', async () => {
        const d = await checkStep(s.project, s.step)
        undo = s
        put(s.project, d)
        say(`${s.step} checked, u undoes`)
      })
  }
  const uncheck = () => {
    const s = undo
    if (!s) return say('Nothing to undo')
    act('Undo failed', async () => {
      const d = await uncheckStep(s.project, s.step)
      undo = null
      kept.sel = key(s.project, s.step)
      put(s.project, d)
      say(`${s.step} is not checked`)
    })
  }
  const comment = () => cur && ((writing = here), (approving = null), box?.focus())
  const send = () => {
    const s = cur
    const k = here
    const text = drafts[k]?.trim()
    if (!s) return
    if (!text) return say('Write what should change first.', true)
    act('Request changes failed', async () => {
      const d = await requestChanges(s.project, s.step, text)
      delete drafts[k]
      writing = ''
      put(s.project, d)
      say(`${s.step}: changes asked`)
    })
  }
  // Only a `review: step` project approves one step; a sprint's steps wait for the sprint.
  const canApprove = $derived(!!cur && !cur.sprint_branch)
  const openSprint = () => ready && (location.hash = sprintReviewHash(ready.project, ready.sprint!))
  const approve = () => {
    if (ready) return void openSprint()
    const s = cur
    const k = here
    if (!s || !canApprove) return
    if (!confirming)
      return void act('Approve failed', async () => {
        const { base } = await loadStep(s.project, s.step)
        writing = ''
        approving = { k, base: base ?? 'base' }
      })
    const { base } = confirming
    act('Approve failed', async () => {
      const { step, said } = await approveWith(s, base, own)
      approving = null
      own = ''
      put(s.project, step)
      say(said)
    })
  }

  // `d`: the step's code changes in place of its report, read from hubd only now.
  let code = $state<{ k: string; diff: StepDiff | string | null } | null>(null) // a string: why there is none
  const shown = $derived(code && code.k === here ? code : null)
  const swap = () => {
    const s = cur
    if (!s) return
    if (shown) return void (code = null)
    const mine = { k: here, diff: null }
    code = mine
    loadDiff(s.project, s.step).then(
      (d) => code?.k === mine.k && (code = { k: mine.k, diff: d }),
      (e: Error) => code?.k === mine.k && (code = { k: mine.k, diff: e.message }),
    )
  }
  let view = $state<DiffView>()
  const file = (name: ']' | '[' | 'z') => () => view?.keymap[name]()

  const browse = () => cur && openReport(stepBase(cur.project, cur.step), cur.step).then((r) => r && say(r.line, r.bad))

  useKeys({
    V: browse,
    d: swap,
    ']': file(']'),
    '[': file('['),
    z: file('z'),
    y: () => (confirming ? approve() : check()),
    u: uncheck,
    c: comment,
    a: approve,
    Escape: () => (confirming ? (approving = null) : (writing = '')),
    j: () => show(at + 1),
    k: () => show(at - 1),
    ' ': () => scroll(1),
    ShiftSpace: () => scroll(-1),
    Enter: () => (cur ? (location.hash = hashOf(cur.project, cur.step)) : openSprint()),
  })
</script>

{#snippet mark()}<span class="mark" role="img" aria-label="needs something from you" title="Needs from you">?</span>{/snippet}

<div class="page">
  <Header>Review{#if hub.allSteps && keys.length}<span class="count">{#if list.length}{` · ${list.length} to check`}{/if}{#if keys.length > list.length}{` · ${keys.length - list.length} to approve`}{/if}</span>{/if}</Header>

  {#if !hub.allSteps}
    <p class="calm">Loading…</p>
  {:else if !keys.length}
    <p class="calm">Nothing to check. <a href="#/now">Go to Now</a>{#if undo}{' · '}<span class="kb">u</span> undoes {undo.step}{/if}</p>
  {:else}
    <!-- Half screen: the list is this one line. -->
    <p class="one">
      <span class="kb">k</span> <b>{at + 1} of {keys.length}</b> <span class="kb">j</span>
      <span class="t"><span style="color: {tintOf((cur ?? ready!).project)}">{nameOf((cur ?? ready!).project)}</span> · {sprintOf((cur ?? ready!).sprint)}</span>
      {#if asks[keys[at]]}{@render mark()}{/if}
    </p>
    <div class="body">
      <nav class="list" aria-label="Steps to check">
        {#each groups as g (`${g.project}/${g.sprint}`)}
          <section>
            <h2><span style="color: {tintOf(g.project)}">{nameOf(g.project)}</span> · {sprintOf(g.sprint)}</h2>
            {#if g.approve}
              <button type="button" class="row go" class:f={g === ready} aria-current={g === ready} onmousedown={keepFocus} onclick={() => show(keys.indexOf(sprintKey(g)))}>
                <span class="id">✓</span><span class="t">Approve sprint</span>
              </button>
            {/if}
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
      {#if ready}
        <article class="pn">
          <h2><span class="t">{nameOf(ready.project)} · {sprintOf(ready.sprint)}</span></h2>
          <div class="rep">
            <p>Every step is checked ({ready.approve}). Checked is not approve: the sprint review merges it.</p>
          </div>
          <div class="bar">
            <button class="btn pri" type="button" onmousedown={keepFocus} onclick={openSprint}>Approve sprint <span class="kb">↵</span></button>
            {#if undo}<button class="btn" type="button" disabled={busy} onmousedown={keepFocus} onclick={uncheck}>Undo {undo.step} <span class="kb">u</span></button>{/if}
          </div>
        </article>
      {:else if cur}
      <article class="pn">
        <h2><span class="id">{cur.step}</span> <span class="t">{cur.title}</span><AccountTag account={cur.account} project={cur.project} /><a class="open" href={hashOf(cur.project, cur.step)}><span class="kb">↵</span> open step</a></h2>
        <!-- Another step: a new pane, so it starts at the top. -->
        {#key key(cur.project, cur.step)}
          <div class="rep" bind:this={pane}>
            {#if !shown}
              <Report base={stepBase(cur.project, cur.step)} />
            {:else if shown.diff === null}
              <p class="dim">Loading the code changes…</p>
            {:else if typeof shown.diff === 'string'}
              <p class="dim">{shown.diff}</p>
            {:else if shown.diff.no_code}
              <p class="dim">No code changes.</p>
            {:else}
              <DiffView bind:this={view} own={false} text={shown.diff.diff} truncated={shown.diff.truncated} cmd={shown.diff.cmd} />
            {/if}
          </div>
        {/key}
        <div class="bar" role="group" aria-label="Check this step">
          {#if confirming}
            <Approve step={cur} base={confirming.base} {busy} bind:own onyes={approve} oncancel={() => (approving = null)} />
          {:else if commenting}
            <form onsubmit={(e) => (e.preventDefault(), send())}>
              <input bind:this={box} bind:value={drafts[here]} onkeydown={(e) => e.key === 'Escape' && ((writing = ''), box?.blur())} placeholder="What should change in {cur.step}?" aria-label="Review comment" />
              <button class="btn" type="submit" disabled={busy}>Request changes <span class="kb">↵</span></button>
            </form>
          {:else}
            <button class="btn pri" type="button" disabled={busy} onmousedown={keepFocus} onclick={check}>Checked <span class="kb">y</span></button>
            <button class="btn" type="button" onmousedown={keepFocus} onclick={comment}>Changes <span class="kb">c</span></button>
            <button class="btn" type="button" onmousedown={keepFocus} onclick={swap}>{shown ? 'Report' : 'Code'} <span class="kb">d</span></button>
            <button class="btn" type="button" onmousedown={keepFocus} onclick={browse}>Open in browser <span class="kb">V</span></button>
            {#if canApprove}<button class="btn" type="button" disabled={busy} onmousedown={keepFocus} onclick={approve}>Approve <span class="kb">a</span></button>{/if}
            {#if undo}<button class="btn" type="button" disabled={busy} onmousedown={keepFocus} onclick={uncheck}>Undo {undo.step} <span class="kb">u</span></button>{/if}
          {/if}
        </div>
      </article>
      {/if}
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
  .bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 18px; border-top: 1px solid var(--sel); }
  .bar form { display: flex; flex: 1; gap: 8px; min-width: 0; }
  .bar input { flex: 1; min-width: 0; height: 34px; padding: 0 10px; border: 1px solid var(--mu); border-radius: 7px; background: var(--bg); color: var(--fg); }
  /* Approve.svelte's own buttons keep their green: these are only the bar's. */
  .bar > .btn, .bar form .btn { height: 34px; padding: 0 14px; display: inline-flex; align-items: center; gap: 8px; flex: none; border-radius: 7px; border: 1px solid var(--mu); background: transparent; color: var(--fg); font: inherit; cursor: pointer; }
  .bar > .btn.pri { border-color: var(--ac); background: var(--ac); color: var(--bg); font-weight: 500; }
  .bar > .btn.pri .kb { background: var(--bg); color: var(--ac); }
  .bar .btn:disabled { opacity: 0.5; cursor: default; }
  .bar input:focus-visible, .bar .btn:focus-visible { outline: 2px solid var(--ac); outline-offset: 2px; }
  .dim { margin: 0; color: var(--fgd); }
  .one { display: none; }
  @container (max-width: 800px) {
    .list { display: none; }
    .body { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); padding: 0 16px 12px; }
    .one { display: flex; align-items: center; gap: 8px; margin: 0; padding: 0 16px 10px; font-size: 13px; color: var(--fg2); white-space: nowrap; }
    .one b { color: var(--fg); }
    .one .t { margin-left: 6px; }
    .calm { padding: 8px 16px; }
    .bar { gap: 6px; padding: 10px 12px; }
    .bar > .btn { padding: 0 9px; gap: 6px; }
  }
</style>
