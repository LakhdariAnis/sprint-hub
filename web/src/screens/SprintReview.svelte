<script lang="ts">
  import Header from '../Header.svelte'
  import DiffView from '../DiffView.svelte'
  import Markdown from '../Markdown.svelte'
  import Inline from '../Inline.svelte'
  import ApproveSprint from '../ApproveSprint.svelte'
  import ClientReport from '../ClientReport.svelte'
  import { readReport, reportLine, type Rep } from '../report'
  import { tick } from 'svelte'
  import { say, useKeys } from '../keys.svelte'
  import { reportSeen, sprintSeen } from '../hub.svelte'
  import { fmtHours, requestChanges } from '../steps'
  import { key, put, steps as store } from '../store.svelte'

  let { project, sprint }: { project: string; sprint: number } = $props()

  // GET /projects/{p}/sprints/{n}/review (805).
  type RStep = {
    step: string
    title: string
    state: string
    branch: string | null
    report: string
    tasks: { text: string; state: string }[]
    hours: number | null
    // Its merges into the sprint, one per run (808): the diff below is their sum.
    sprint_commit: string[]
    note: string | null
    decisions: string[]
    diff: string | null
    stat: string | null
    truncated: boolean
  }
  type Review = { project: string; sprint: number; base: string; branch: string; diff: string; stat: string; truncated: boolean; ready: boolean; steps: RStep[] }

  let data = $state<Review | null>(null)
  let error = $state('')
  // The id of the step on show, or 'all'. An id, not an index: a refresh that adds a step keeps the tab.
  let tab = $state('all')

  // Loads again on every `sprint` event; the old data stays on show meanwhile, so the tab and the scroll stay.
  $effect(() => {
    void sprintSeen.n
    const [p, n] = [project, sprint]
    fetch(`/projects/${encodeURIComponent(p)}/sprints/${n}/review`)
      .then(async (r) => {
        const body = await r.json().catch(() => null)
        if (!r.ok) throw new Error(typeof body?.detail === 'string' ? body.detail : `hubd answered ${r.status}`)
        return body as Review
      })
      .then((d) => ((data = d), (error = '')), (e: Error) => (error = e.message))
  })
  $effect(() => {
    void [project, sprint]
    tab = 'all'
  })

  // The client report (811a): only a `client:` project has one (hubd answers 409 to the others), and then a Report tab.
  let rep = $state<Rep | null>(null)
  let reportView = $state<ClientReport>()
  const loadReport = () => {
    const [p, n] = [project, sprint]
    readReport(p, n).then((r) => p === project && n === sprint && (rep = r), () => {})
  }
  $effect(() => {
    void [project, sprint]
    rep = null
  })
  $effect(() => {
    void [project, sprint, reportSeen.n]
    loadReport()
  })

  const list = $derived(data?.steps ?? [])
  const tabs = $derived([{ id: 'all', name: 'All' }, ...list.map((s) => ({ id: s.step, name: s.step })), ...(rep ? [{ id: 'report', name: 'Report' }] : [])])
  const at = $derived(Math.max(0, tabs.findIndex((t) => t.id === tab)))
  const sel = $derived(list.find((s) => s.step === tab))
  const show = (i: number) => (tab = tabs[Math.max(0, Math.min(tabs.length - 1, i))].id)

  // Not merged into the sprint: a conflict, or not run yet.
  const noCode = (s: RStep) => s.note === 'nothing to merge' && !s.sprint_commit.length
  const problem = (s: RStep) => (s.note && s.note !== 'nothing to merge' ? s.note : s.state === 'changes' ? 'changes requested, not rerun yet' : s.state === 'doing' && s.sprint_commit.length ? 'rerun in progress' : s.state === 'todo' || s.state === 'doing' ? `not run yet (${s.state})` : !s.sprint_commit.length && !noCode(s) ? 'not merged into the sprint' : '')
  const stuck = $derived(list.filter((s) => problem(s)))
  const merged = $derived(list.filter((s) => !problem(s)).length)
  const needs = (s: RStep) => store[key(project, s.step)]?.bulk_no

  // Request changes (808): the step tab has the single-step review's comment box; the All tab asks which step first.
  let comment = $state('')
  let whole = $state(false)
  let busy = $state(false)
  let moveError = $state('')
  let asking = $state(false)
  let box = $state<HTMLInputElement>()
  let choice = $state<HTMLElement>()
  const open = $derived(list.filter((s) => s.state === 'done'))
  $effect(() => {
    void tab
    ;(comment = ''), (whole = false), (moveError = ''), (asking = false)
  })
  $effect(() => {
    if (asking) choice?.querySelector('button')?.focus()
  })
  const changes = () => {
    if (sel) return void (sel.state === 'done' && box?.focus())
    if (open.length) asking = true
  }
  const pick = async (id: string) => {
    tab = id
    asking = false
    await tick()
    box?.focus()
  }
  const send = () => {
    if (!sel || busy) return
    if (!comment.trim()) return void (moveError = 'Write what should change first.')
    const [p, i] = [project, sel.step]
    busy = true
    moveError = ''
    requestChanges(p, i, comment.trim(), whole)
      .then((d) => (put(p, d), (comment = ''), (whole = false)), (e: Error) => (moveError = e.message))
      .finally(() => (busy = false))
  }
  // A one-line box: pasted lines are joined with spaces, as on the single-step review.
  const paste = (e: ClipboardEvent) => {
    const text = e.clipboardData?.getData('text')
    if (!text || !box) return
    e.preventDefault()
    box.setRangeText(text.replace(/\s*[\r\n]+\s*/g, ' '), box.selectionStart ?? 0, box.selectionEnd ?? 0, 'end')
    comment = box.value
  }

  // Approve (809): `a` opens the panel when the sprint is ready, else says which step blocks.
  let approving = $state(false)
  const approve = () => {
    if (!data) return
    if (stuck.length || !data.ready) {
      const why = stuck.map((s) => `step ${s.step}: ${problem(s)}`).join('; ')
      return say(`Sprint ${sprint} is not ready${why ? `: ${why}` : ''}`, true)
    }
    approving = true
  }

  let view = $state<DiffView>()
  const k = (name: string) => () => (view?.keymap as Record<string, () => void>)?.[name]()
  useKeys({
    h: () => show(at - 1),
    ArrowLeft: () => show(at - 1),
    l: () => show(at + 1),
    ArrowRight: () => show(at + 1),
    Escape: () => (asking ? (asking = false) : (location.hash = `#/projects/${encodeURIComponent(project)}`)),
    c: changes,
    a: approve,
    ']': k(']'),
    '[': k('['),
    j: k('j'),
    k: k('k'),
    Enter: k('Enter'),
    E: () => (tab === 'report' ? reportView?.edit() : undefined),
    z: k('z'),
  })
  const done = (s: RStep) => s.tasks.filter((t) => t.state === 'done').length
</script>

{#snippet moves()}
  <span class="mv">
    <button class="btn" type="button" disabled={!!data && !data.ready} title={data && !data.ready ? 'Not ready: press a to see which step' : undefined} onclick={approve}>Approve sprint <span class="kb">a</span></button>
    <button class="btn ghost" type="button" disabled={sel ? sel.state !== 'done' : !open.length} title={sel && sel.state !== 'done' ? `${sel.step} is ${sel.state}` : !sel && !open.length ? 'no step is done' : undefined} onclick={changes}>Request changes <span class="kb">c</span></button>
  </span>
{/snippet}

<div class="page">
<Header>
  {#snippet crumb()}<a href="#/projects">Projects</a> › <a href="#/projects/{encodeURIComponent(project)}">{project}</a> › sprint {sprint}{/snippet}
  Review of sprint {sprint}
</Header>

{#if approving}
  <ApproveSprint {project} {sprint} report={reportLine(rep)} cancel={() => (approving = false)} done={() => ((approving = false), (location.hash = `#/projects/${encodeURIComponent(project)}`))} />
{/if}

{#if error}
  <p class="err">{error}</p>
{:else if !data}
  <p class="dim pad">Loading…</p>
{:else}
  <div class="bar">
  <div class="tabs" role="tablist" aria-label="Sprint review tabs">
    {#each tabs as t (t.id)}
      {@const s = list.find((x) => x.step === t.id)}
      <button role="tab" aria-selected={tab === t.id} class:on={tab === t.id} class:bad={s && problem(s)} onclick={() => (tab = t.id)} title={s?.title}>{t.name}{#if s && problem(s)} <span class="x">!</span>{/if}</button>
    {/each}
    <span class="hint">h l</span>
  </div>
  {@render moves()}
  </div>

  {#if asking}
    <div class="ask" role="dialog" aria-label="Request changes on which step?" bind:this={choice}>
      <span>Request changes on which step?</span>
      {#each open as s (s.step)}<button class="btn ghost" type="button" onclick={() => pick(s.step)}><span class="id">{s.step}</span> {s.title}</button>{/each}
      <button class="btn ghost" type="button" onclick={() => (asking = false)}>Cancel <span class="kb">Esc</span></button>
    </div>
  {/if}

  <div class="body">
    {#if tab === 'report' && rep}
      <ClientReport bind:this={reportView} {project} {sprint} {rep} reload={loadReport} />
    {:else if sel}
      <section class="pn head">
        <div class="top">
          <h2><span class="id">{sel.step}</span> {sel.title}</h2>
          {#if needs(sel)}<span class="badge" title={needs(sel)}>needs you</span>{/if}
          <span class="chip s-{sel.state}">{sel.state}</span>
        </div>
        <div class="meta">
          <span>{sel.hours === null ? 'no hours recorded' : `${fmtHours(sel.hours)} h`}</span>
          <span class="mono">{sel.branch ?? '–'}</span>
          <span>{done(sel)}/{sel.tasks.length} tasks</span>
        </div>
        {#if problem(sel)}
          <p class="warn" role="status">{#if sel.note && sel.note !== 'nothing to merge'}{sel.note}{:else}{problem(sel)}{/if}</p>
        {/if}
        {#if sel.state === 'done'}
          <form class="act" onsubmit={(e) => (e.preventDefault(), send())}>
            <input bind:this={box} bind:value={comment} onpaste={paste} oninput={() => (moveError = '')} onkeydown={(e) => e.key === 'Escape' && box?.blur()} placeholder="What should change in {sel.step}? (c)" aria-label="Review comment" />
            <label class="whole" title="Merge {data.branch} into {sel.branch ?? 'its branch'} before the rerun"><input type="checkbox" bind:checked={whole} /> Start from the whole sprint</label>
            <button class="btn ghost" type="submit" disabled={busy}>Request changes</button>
            {#if moveError}<p class="err in">{moveError}</p>{/if}
          </form>
        {/if}
      </section>

      {#if sel.decisions.length}
        <section class="pn">
          <div class="ph">Decisions <span class="n">{sel.decisions.length}</span></div>
          <ul class="dec">
            {#if sel.decisions.at(-1)?.startsWith('STOPPED:')}<li class="stop">{sel.decisions.at(-1)}</li>{/if}
            {#each sel.decisions.filter((l, i) => !(i === sel.decisions.length - 1 && l.startsWith('STOPPED:'))) as l}<li><Inline text={l.replace(/^[-*]\s+/, '')} /></li>{/each}
          </ul>
        </section>
      {/if}

      <div class="two">
        <section class="pn">
          <div class="ph">Report</div>
          <div class="pad">{#if sel.report}<Markdown text={sel.report} />{:else}<p class="dim">No report.</p>{/if}</div>
        </section>
        <section class="pn">
          <div class="ph">Checklist <span class="n">{done(sel)}/{sel.tasks.length}</span></div>
          {#each sel.tasks as t}
            <div class="task {t.state}"><span class="mk">{t.state === 'done' ? '✓' : t.state === 'doing' ? '●' : '○'}</span><Inline text={t.text} /></div>
          {:else}
            <p class="dim pad">No checklist.</p>
          {/each}
        </section>
      </div>

      <section class="pn">
        <div class="ph">Diff <span class="n">only {sel.step}</span></div>
        {#if noCode(sel)}<p class="dim pad">No code changes.</p>
        {:else if sel.diff === null}<p class="dim pad">No diff: {sel.step} is not merged into {data.branch}.</p>
        {:else}<div class="pad"><DiffView bind:this={view} own={false} text={sel.diff} truncated={sel.truncated} cmd={sel.sprint_commit.map((c) => `git diff ${c}^1 ${c}`).join(' && ')} /></div>{/if}
      </section>
    {:else}
      {#if stuck.length}
        <section class="pn warnbox" role="status">
          <div class="ph">Not in the sprint yet <span class="n">{stuck.length}</span></div>
          {#each stuck as s}
            <p class="pad"><button class="lk" type="button" onclick={() => (tab = s.step)}><span class="id">{s.step}</span> {s.title}</button>: {problem(s)}</p>
          {/each}
        </section>
      {/if}
      <section class="pn">
        <div class="ph">{merged}/{list.length} steps merged <span class="n">{data.base}...{data.branch}</span></div>
        {#if data.stat}<pre class="pad">{data.stat}</pre>{:else}<p class="dim pad">No changes against {data.base}.</p>{/if}
      </section>
      <section class="pn">
        <div class="ph">Diff <span class="n">whole sprint</span></div>
        <div class="pad"><DiffView bind:this={view} own={false} text={data.diff} truncated={data.truncated} cmd="git diff {data.base}...{data.branch}" /></div>
      </section>
    {/if}
  </div>
{/if}
</div>

<style>
  .dim { color: var(--fgd); }
  .ask { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 12px 28px 0; padding: 10px 14px; border: 1px solid var(--ac); border-radius: 8px; }
  .ask > span { flex-basis: 100%; font-weight: 600; }
  .ask .btn { max-width: 100%; overflow: hidden; text-overflow: ellipsis; }
  .act { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding-top: 10px; border-top: 1px solid var(--sel); }
  .act > input { flex: 1; min-width: 220px; height: 34px; padding: 0 10px; border: 1px solid var(--mu); border-radius: 7px; background: var(--bg); color: var(--fg); }
  .whole { display: inline-flex; align-items: center; gap: 6px; font-size: 13px; color: var(--fg2); white-space: nowrap; }
  .act .err { flex-basis: 100%; margin: 0; }
  .kb { font: 11px var(--mono); padding: 1px 5px; border-radius: 4px; background: var(--sel); color: var(--fg2); }
  .pad { padding: 12px 16px; margin: 0; }
  .id { font: 12.5px var(--mono); color: var(--fg2); }
  .err { margin: 0 28px 14px; padding: 8px 12px; border: 1px solid var(--r); border-radius: 6px; color: var(--r); }
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; }
  .mv { display: flex; gap: 8px; }
  .bar { flex: none; display: flex; align-items: center; gap: 12px; padding-right: 28px; margin-top: -14px; border-bottom: 1px solid var(--sel); }
  .tabs { flex: 1; min-width: 0; display: flex; gap: 4px; padding: 0 28px; overflow-x: auto; }
  .tabs button { flex: none; font: inherit; color: var(--fg2); background: none; border: 0; border-bottom: 2px solid transparent; margin-bottom: 0; padding: 6px 14px; display: flex; gap: 6px; align-items: center; cursor: pointer; white-space: nowrap; }
  .tabs button.on { color: var(--fg); border-color: var(--ac); }
  .tabs button.bad .x { color: var(--r); font-weight: 700; }
  .hint { margin-left: auto; align-self: center; font: 11px var(--mono); color: var(--fgm); }
  .body { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 16px; padding: 16px 28px 22px; }
  .body > :global(*) { flex-shrink: 0; min-width: 0; }
  .head { padding: 14px 20px; gap: 8px; }
  .top { display: flex; align-items: center; gap: 12px; }
  h2 { font-size: 19px; font-weight: 500; margin: 0; flex: 1; min-width: 0; }
  h2 .id { font-size: 15px; margin-right: 6px; }
  .meta { display: flex; gap: 14px; flex-wrap: wrap; font-size: 13px; color: var(--fg2); }
  .warn { margin: 4px 0 0; padding: 8px 12px; border: 1px solid var(--y, var(--r)); border-radius: 6px; color: var(--y, var(--r)); overflow-wrap: anywhere; }
  .warnbox .pad { color: var(--y, var(--r)); }
  .lk { font: inherit; color: inherit; background: none; border: 0; padding: 0; text-decoration: underline; cursor: pointer; }
  .badge { font: 11px var(--mono); padding: 2px 8px; border-radius: 10px; border: 1px solid var(--y, var(--fg2)); color: var(--y, var(--fg2)); }
  .dec { margin: 0; padding: 10px 16px 10px 32px; font-size: 13.5px; display: grid; gap: 4px; }
  .dec .stop { list-style: none; margin-left: -16px; color: var(--y, var(--r)); font-weight: 600; }
  .two { display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 16px; align-items: start; }
  .btn { height: 34px; padding: 0 14px; border-radius: 7px; border: 1px solid var(--g); background: var(--g); color: var(--bg); font-weight: 600; cursor: pointer; white-space: nowrap; }
  .btn.ghost { background: transparent; color: var(--fg); border-color: var(--mu); font-weight: 400; }
  .btn:disabled { opacity: 0.5; cursor: default; }
  pre { margin: 0; font: 12px var(--mono); white-space: pre-wrap; overflow-wrap: anywhere; }
  .task { padding: 8px 16px; border-bottom: 1px solid var(--sel); font-size: 13.5px; }
  .task:last-child { border-bottom: 0; }
  .task.done { color: var(--fgd); }
  .mk { display: inline-block; width: 18px; color: var(--fgm); }
  .done .mk { color: var(--g); }
  .doing .mk { color: var(--ac); }
  @container (max-width: 900px) {
    .two { grid-template-columns: minmax(0, 1fr); }
    .body { padding: 12px 16px 14px; gap: 10px; }
    .tabs { padding: 0 16px; }
    .bar { padding-right: 16px; }
    .btn { height: 30px; padding: 0 10px; }
    .ask { margin: 10px 16px 0; }
    .act > input { min-width: 0; flex-basis: 100%; }
  }
</style>
