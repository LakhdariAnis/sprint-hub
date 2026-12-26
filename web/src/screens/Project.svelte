<script module lang="ts">
  // Where Escape on a Step screen must land: set when a step is opened, used once by the next load.
  const back = new Map<string, { sprint: string; step: string }>()
</script>

<script lang="ts">
  import AccountTag from '../AccountTag.svelte'
  import { flash } from '../motion'
  import { inView } from '../scroll'
  import Header from '../Header.svelte'
  import Workspace from '../Workspace.svelte'
  import Copy from '../Copy.svelte'
  import Inline from '../Inline.svelte'
  import GraphPane from '../graph/GraphPane.svelte'
  import Explainer from './Explainer.svelte'
  import Mails from './Mails.svelte'
  import Tracker from './Tracker.svelte'
  import Runs from './Runs.svelte'
  import CloseSprint from '../CloseSprint.svelte'
  import BulkRun from '../BulkRun.svelte'
  import BulkLine, { stopQueue } from '../BulkLine.svelte'
  import { besideHint, going, lines, startable } from '../bulk'
  import { hub } from '../hub.svelte'
  import { chatAbout, chatNewStep } from '../chat.svelte'
  import { accountName, moveTo, pickAccount } from '../accounts.svelte'
  import { saved } from '../chat.svelte'
  import { ask, jump, say, useKeys } from '../keys.svelte'
  import { tick, untrack } from 'svelte'
  import { ACTUAL_MAX, PLANNED_MAX, agentHours, ago, fmtHours, goal, groupBySprint, loadStep, sprintReviewHash, waitingSprints, needsWork, noEnd, setAccount, setArchived, setGraph, setParallel, setWorkspace, type Step } from '../steps'
  import { accountOf, archivedOf, etas, graphOf, graphStatusOf, internship as seen, key, lists, put, bulks, steps as store, typeOf, workspaceOf } from '../store.svelte'
  import { watchEta } from '../hub.svelte'
  import { etaLine, factorNote } from '../sprints'

  let { project }: { project: string } = $props()
  // The page has three tabs; Graph exists while the project's graph is on. `lit`: what a chip of the explainer lights there.
  // An `internship` project has the Mails tab (1005) instead: its keys, `s` among them, are the mails'.
  const internship = $derived(typeOf(project) === 'internship')
  let tab = $state<'steps' | 'explainer' | 'graph' | 'mails' | 'apps' | 'leads' | 'runs'>('steps')
  let refresher = $state<Explainer>()
  let mails = $state<Mails>()
  let rows = $state<Tracker>()
  let runs = $state<Runs>()
  let lit = $state.raw<{ ids: Set<string>; note: string } | null>(null)
  type Tab = typeof tab
  $effect(() => {
    if (internship && (tab === 'mails' || tab === 'apps' || tab === 'leads' || tab === 'runs')) seen.tab = tab
  })
  const tabs = $derived<{ id: Tab; name: string; key: string }[]>(internship ? [{ id: 'mails', name: 'Mails', key: '1' }, { id: 'apps', name: 'Applications', key: '2' }, { id: 'leads', name: 'Leads', key: '3' }, { id: 'runs', name: 'Search runs', key: '4' }] : [{ id: 'steps', name: 'Steps', key: 's' }, { id: 'explainer', name: 'Explainer', key: 'e' }, ...(graphOf(project) ? [{ id: 'graph' as const, name: 'Graph', key: 'g' }] : [])])
  const show = (t: Tab) => (tab = t === 'graph' && !graphOf(project) ? (say(`The graph of ${project} is off: G turns it on`, true), tab) : t)
  // Loaded before the screen shows (nav.svelte.ts), then live from the store: no keys means that load failed.
  const ids = $derived(lists.steps[project])
  const gone = $derived(lists.projects?.find((p) => p.id === project && p.repoMissing))
  const steps = $derived((ids ?? []).map((k) => store[k]))

  // From the sprint table; asked for once per project, then kept fresh by every load (hub.svelte.ts).
  $effect(() => void watchEta(project))
  const eta = $derived(etas[project])

  const groups = $derived(groupBySprint(steps))
  const work = $derived.by(() => {
    const w = needsWork(steps)
    return groups.find((g) => w && g.steps.includes(w))
  })
  // The cursor is on a sprint and a step, not on a place in the list: rows that come, go or move never put it on another one.
  let onSprint = $state('')
  let onStep = $state<string>()
  let col = $state<'s' | 't'>('t')
  const gi = $derived(Math.max(0, groups.findIndex((g) => g.key === onSprint)))
  const group = $derived(groups[gi])
  const si = $derived(Math.max(0, group?.steps.findIndex((s) => s.step === onStep) ?? 0))
  const cur = $derived(group?.steps[si])
  const place = (g: number, s: number) => ((onSprint = groups[g]?.key ?? ''), (onStep = groups[g]?.steps[s]?.step))
  const pick = (i: number) => {
    col = 's'
    if (i !== gi) place(i, 0)
  }
  // `Close sprint` (palette): the panel for the sprint under the cursor.
  let closing = $state<{ sprint: number | null } | null>(null)
  // `B`: queue the next steps (a panel; beside a queue that goes, the parallel sprints), or stop a queue (asks first). `x` stops a queue or forgets a stop.
  let bulking = $state(false)
  const bulkKey = () => {
    if (lists.projects?.find((p) => p.id === project)?.reviewMode !== 'sprint') return say('bulk needs review: sprint', true)
    const b = bulks[project]
    const busy = lines(b).some((l) => going(l.b))
    if (!busy || startable(b, steps, parallel ?? []).length) return (bulking = true)
    stopQueue(project, parallel ? besideHint(b, steps, parallel) : '')
  }
  // `ReviewSprint` (palette) and Enter on a sprint row: the sprint's review, when it has steps waiting.
  const reviewable = (sprint: number | null) => sprint !== null && waitingSprints(steps).some((r) => r.sprint === sprint)
  const reviewKey = () => {
    if (!group || !reviewable(group.sprint)) return say(group?.sprint == null ? 'This group is no sprint' : `Sprint ${group.sprint} has nothing to review: needs review: sprint and a done step`, true)
    location.hash = sprintReviewHash(project, group.sprint!)
  }
  const closeKey = () => group && (closing = { sprint: group.sprint })
  const closed = (g: { sprint: number | null }) => g.sprint !== null && eta?.status[g.sprint] === 'closed'
  // null: the running hubd is older and has no `parallel` field, so the mark is not offered.
  const parallel = $derived(lists.projects?.find((p) => p.id === project)?.parallel ?? null)
  const isParallel = (sprint: number | null) => sprint !== null && !!parallel?.includes(sprint)
  async function toggleParallel() {
    const row = lists.projects?.find((p) => p.id === project)
    if (!row?.parallel) return say('This hubd cannot mark a sprint parallel: update it and restart', true)
    if (row.reviewMode !== 'sprint') return say('A parallel sprint needs review: sprint', true)
    const n = group?.sprint
    if (n == null) return say('This group is no sprint', true)
    const on = !row.parallel.includes(n)
    const why = await setParallel(project, n, on)
    if (why) return say(why, true)
    const now = lists.projects?.find((p) => p.id === project)
    if (now?.parallel) now.parallel = on ? [...now.parallel.filter((x) => x !== n), n] : now.parallel.filter((x) => x !== n)
    say(on ? `Sprint ${n} is parallel: B starts it beside the others` : `Sprint ${n} is not parallel`)
  }
  const clamp = (n: number, len: number) => Math.max(0, Math.min(n, len - 1))
  const href = (s: Step) => `#/steps/${encodeURIComponent(project)}/${encodeURIComponent(s.step)}`
  const open = (s: Step) => {
    back.set(project, { sprint: group.key, step: s.step })
    location.hash = href(s)
  }
  const move = (d: number) => (col === 's' ? pick(clamp(gi + d, groups.length)) : place(gi, clamp(si + d, group?.steps.length ?? 0)))
  const left = () => (col = 's')
  const right = () => (col = 't')
  // `W`: a number box in the header; ↵ saves 2 to 9, empty clears it, Esc leaves it.
  let wsEdit = $state(false)
  let wsDraft = $state('')
  let wsBox = $state<HTMLInputElement>()
  function editWorkspace() {
    wsDraft = String(workspaceOf(project) ?? '')
    wsEdit = true
    tick().then(() => (wsBox?.focus(), wsBox?.select()))
  }
  async function saveWorkspace() {
    const t = wsDraft.trim()
    const n = t ? Number(t) : null
    if (n !== null && !(Number.isInteger(n) && n >= 2 && n <= 9)) return say('Workspace is a number from 2 to 9, or empty for none', true)
    wsEdit = false
    const why = await setWorkspace(project, n)
    say(why ?? (n ? `Runs of ${project} open on workspace ${n}` : `Runs of ${project} open anywhere`), !!why)
  }
  // `A`: the project's account; Esc keeps it. Its open chats stay where they are unless he says yes to the next question.
  function toggleAccount() {
    const now = accountOf(project)
    pickAccount('Claude account', `New runs and chats of ${project} use it. Chats that are there stay where they are.`, now, async (next) => {
      if (next === now) return
      const why = await setAccount(project, next)
      if (why) return say(why, true)
      const row = lists.projects?.find((p) => p.id === project)
      if (row) row.account = next // at once: the next A reads it
      say(`Runs and chats of ${project} use ${accountName(next)}`)
      const open = (saved.list ?? []).filter((c) => c.project === project && c.open && c.account !== next)
      if (open.length)
        ask({
          title: `Move the ${open.length === 1 ? 'open chat' : `${open.length} open chats`} too?`,
          text: `${open.map((c) => c.title || 'New chat').join(', ')}. Without it they stay where they are.`,
          yes: 'Move',
          run: () => open.forEach((c) => void moveTo({ chat: c.id }, next)),
        })
    })
  }
  // The list changes at once; hubd's answer only undoes it on a refusal.
  async function toggleArchived() {
    const next = !archivedOf(project)
    const row = lists.projects?.find((p) => p.id === project)
    if (row) row.archived = next
    location.hash = next ? '#/projects' : '#/archived'
    say(next ? `${project} archived: find it under Projects › archived (a)` : `${project} is back in Projects`)
    const why = await setArchived(project, next)
    if (why && row) (row.archived = !next), say(why, true)
  }
  const archiveKey = () =>
    archivedOf(project)
      ? ask({ title: `Unarchive ${project}?`, text: 'It goes back to the Projects list.', yes: 'Unarchive', run: toggleArchived })
      : ask({ title: `Archive ${project}?`, text: 'It leaves the Projects list. Its steps and files stay; Projects › archived keeps it and X there brings it back.', yes: 'Archive', run: toggleArchived })
  // `G`: the code graph on or off. On, hubd builds it now; the row's status follows the graph_* events.
  async function toggleGraph() {
    const next = !graphOf(project)
    const row = lists.projects?.find((p) => p.id === project)
    if (row) (row.graph = next), next && (row.graphStatus = { state: 'building' })
    const why = await setGraph(project, next)
    if (why && row) (row.graph = !next), say(why, true)
    else say(next ? `Graph of ${project} on: building it` : `Graph of ${project} off: hubd no longer builds it`)
  }
  const graphKey = () =>
    graphOf(project)
      ? ask({ title: `Turn the graph of ${project} off?`, text: 'hubd stops rebuilding it. The graph built so far stays on disk.', yes: 'Turn off', run: toggleGraph })
      : ask({ title: `Turn the graph of ${project} on?`, text: 'hubd builds a code graph of the repo now (graphify, code only, no tokens) and again after each run and approve.', yes: 'Turn on', run: toggleGraph })
  const gs = $derived(graphOf(project) ? graphStatusOf(project) : null)
  // "2m ago" moves on by itself.
  let now = $state(Date.now())
  $effect(() => {
    const t = setInterval(() => (now = Date.now()), 30_000)
    return () => clearInterval(t)
  })
  // The list keys act on the Steps tab only: on the others Enter must not open a step nobody sees.
  const onSteps = (f: () => void) => () => tab === 'steps' && f()
  // The mails' keys exist on an internship project only: elsewhere the key is the page's own, or the app's (1 is Chat, 0 nothing).
  const onMails = (f: () => void) => (internship ? f : undefined)
  const inMails = (f: () => void) => () => tab === 'mails' && f()
  // Applications and Leads (1006) share one component; its keys do nothing on the other tabs.
  const inRows = (f: (r: Tracker) => void) => () => (tab === 'apps' || tab === 'leads') && rows && f(rows)
  const onRows = $derived(tab === 'apps' || tab === 'leads')
  useKeys({
    get 0() { return onMails(() => (location.hash = '#/now')) },
    get 1() { return onMails(() => show('mails')) },
    get 2() { return onMails(() => show('apps')) },
    get 3() { return onMails(() => show('leads')) },
    get 4() { return onMails(() => show('runs')) },
    r: () => (tab === 'runs' ? runs?.start() : internship && tab === 'mails' ? mails?.check() : undefined),
    f: inRows((r) => r.follow()),
    o: inRows((r) => r.open()),
    y: inMails(() => mails?.checked()),
    // n writes a new step in a chat. An internship project has no steps: there it is New chat, or in the Replies folder it skips a suggestion.
    get n() { return !internship ? () => chatNewStep(project, group?.sprint ?? null) : tab === 'mails' && mails?.inReplies() ? () => mails?.skip() : undefined },
    W: editWorkspace,
    CloseSprint: closeKey,
    ReviewSprint: reviewKey,
    B: bulkKey,
    get m() { return internship ? undefined : onSteps(toggleParallel) },
    x: () => stopQueue(project),
    G: graphKey,
    A: toggleAccount,
    X: archiveKey,
    s: () => (internship ? (onRows ? inRows((r) => r.status()) : inMails(() => mails?.sent()))() : show('steps')),
    get e() { return internship ? undefined : () => show('explainer') },
    get g() { return internship ? undefined : () => show('graph') },
    R: () => tab === 'explainer' && refresher?.refresh(),
    j: () => (tab === 'mails' ? mails?.move(1) : tab === 'runs' ? runs?.move(1) : onRows ? rows?.move(1) : onSteps(() => move(1))()),
    k: () => (tab === 'mails' ? mails?.move(-1) : tab === 'runs' ? runs?.move(-1) : onRows ? rows?.move(-1) : onSteps(() => move(-1))()),
    h: () => (tab === 'mails' ? mails?.step(-1) : onRows ? rows?.toggleAll() : onSteps(left)()),
    ArrowLeft: () => (tab === 'mails' ? mails?.step(-1) : onRows ? rows?.chance(-1) : onSteps(left)()),
    l: () => (tab === 'mails' ? mails?.step(1) : onRows ? undefined : onSteps(right)()),
    ArrowRight: () => (tab === 'mails' ? mails?.step(1) : onRows ? rows?.chance(1) : onSteps(right)()),
    Enter: () => (tab === 'mails' ? mails?.enter() : tab === 'runs' ? runs?.enter() : onRows ? rows?.enter() : onSteps(() => (col === 's' ? (group && reviewable(group.sprint) ? reviewKey() : right()) : cur && open(cur)))()),
    Escape: () => !(onRows ? rows?.escape() : tab === 'runs' && runs?.escape()) && (location.hash = archivedOf(project) ? '#/archived' : '#/projects'),
    c: () => (internship ? (tab === 'runs' ? runs?.check() : inMails(() => mails?.copy())()) : chatAbout(project)),
    w: () => jump(project),
  })
  // The list has no spec text, so the preview loads the selected step once; the store keeps it.
  // Its neighbours too, so j/k land on a loaded goal instead of a "…" frame.
  // Keyed on the string: `put` makes a new object, so reading `cur` here would reload forever.
  const near = $derived([si, si - 1, si + 1].flatMap((i) => (group?.steps[i] ? [key(project, group.steps[i].step)] : [])).join(' '))
  $effect(() => {
    const ks = near
    untrack(() => {
      for (const k of ks.split(' ')) if (k && !('spec' in store[k])) loadStep(project, store[k].step).then((d) => put(project, d), () => {})
    })
  })
  const detail = $derived(cur && 'spec' in cur ? cur : null)

  // Before the first paint of each project: back from a step, the same place. Otherwise the step that needs work.
  $effect.pre(() => {
    void project
    untrack(() => {
      col = 't'
      tab = internship ? 'mails' : 'steps'
      lit = null
      const gs = groups
      const was = back.get(project)
      back.delete(project)
      let g = gs.findIndex((x) => x.key === was?.sprint)
      let i = gs[g]?.steps.findIndex((x) => x.step === was?.step) ?? -1
      if (i < 0) {
        const w = needsWork(steps)
        g = gs.findIndex((x) => w && x.steps.includes(w))
        i = gs[g]?.steps.indexOf(w!) ?? 0
      }
      place(Math.max(g, 0), Math.max(i, 0))
    })
  })

  // The selected rows stay in view, instantly. The ETA and bulk lines above shrink the lists when they arrive.
  $effect(() => {
    void [gi, si, col, eta, bulks[project]]
    inView('.body .lr')
  })

  // The task list is the only scroller of the info column: show the current task.
  $effect(() => {
    void cur
    document.querySelector('.tl .ck.doing')?.scrollIntoView({ block: 'nearest' })
  })
</script>

{#snippet meter(what: string, hours: number, max: number)}
  <div class="m" class:over={hours > max}>
    <span class="pbar"><i style="width: {Math.min(hours / max, 1) * 100}%"></i></span>
    <span class="v">{fmtHours(hours)} h / {max} h {what}</span>
  </div>
{/snippet}

<div class="page">
<Header>
  {#snippet crumb()}<a href="#/projects">Projects</a> › {project}{/snippet}
  {project}
  {#if wsEdit}
    <input class="wsin" inputmode="numeric" maxlength="1" placeholder="none" aria-label="Workspace, 2 to 9, empty for none" bind:this={wsBox} bind:value={wsDraft} onblur={() => (wsEdit = false)}
      onkeydown={(e) => (e.key === 'Enter' && !e.isComposing ? saveWorkspace() : e.key === 'Escape' && (wsEdit = false))} />
  {:else}<Workspace n={workspaceOf(project)} />{/if}
  {#if accountOf(project) !== 'claude'}<span class="chip" title="Uses claude-{accountOf(project)}">{accountOf(project)}</span>{/if}
  {#if archivedOf(project)}<span class="chip" title="X unarchives">archived</span>{/if}
</Header>

{#if ids}
<div class="tabs" role="tablist" aria-label="Project tabs">
  {#each tabs as t (t.id)}
    <button role="tab" aria-selected={tab === t.id} class:on={tab === t.id} onclick={() => show(t.id)}>{t.name} <span class="k">{t.key}</span></button>
  {/each}
</div>
{/if}
{#if gone}
  <p class="gone">The repo {gone.path} does not exist. Steps cannot start until it is back or <span class="mono">repo:</span> is fixed in the project file.</p>
{/if}
{#if (eta || gs) && !internship}
  <div class="eta">
    {#if gs}<span class="graph" class:failed={gs.state === 'failed'} title="G turns the graph off">{gs.state === 'building' ? 'graph: building…' : gs.state === 'failed' ? `graph failed: ${gs.reason}` : `graph: ${gs.nodes} nodes · ${ago(gs.at, now)} ago`}</span>{/if}
    {#if eta}
      <span class="line">{etaLine(eta)}</span>
      {#if factorNote(eta)}<span class="note">{factorNote(eta)}</span>{/if}
    {/if}
  </div>
{/if}
<BulkLine {project} />
{#if !ids}
  <p class="dim pad">Cannot load {project}. Is hubd running?</p>
{:else}
  {#if tab === 'mails'}
    <Mails {project} bind:this={mails} onrow={(row) => ((seen.row = row), show('leads'))} />
  {:else if tab === 'apps'}
    <Tracker kind="apps" bind:this={rows} />
  {:else if tab === 'leads'}
    <Tracker kind="leads" bind:this={rows} />
  {:else if tab === 'runs'}
    <Runs {project} bind:this={runs} />
  {:else if tab === 'explainer'}
    <div class="etab"><Explainer bind:this={refresher} {project} onshow={(ids, note) => ((lit = { ids: new Set(ids), note }), (tab = 'graph'))} /></div>
  {:else if tab === 'graph'}
    <div class="gtab"><GraphPane {project} {lit} onclear={() => (lit = null)} onask={() => chatAbout(project)} /></div>
  {:else if tab === 'steps'}
  <div class="body">
    <section class="pn list" class:f={col === 's'}>
      <div class="ph"><span class="full">Sprints</span><span class="short">#</span><span class="n">{groups.length}</span></div>
      <div class="scroll">
      {#each groups as g, i (g.key)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="lr gh row" class:f={i === gi} role="button" tabindex="0" aria-label={g.sprint === null ? "Steps" : `Sprint ${g.sprint}`} aria-pressed={i === gi} onclick={() => pick(i)} onfocus={() => pick(i)}>
          <span class="nb g-{closed(g) ? 'done' : g.state}">{g.sprint ?? '–'}{#if g === work}<span class="mark" title="Holds the step that needs work">●</span>{/if}{#if isParallel(g.sprint)}<span class="pmark short" title="parallel">∥</span>{/if}</span>
          <span class="gt full">
            <b>{g.sprint === null ? 'Steps' : `Sprint ${g.sprint}`}{#if isParallel(g.sprint)}<span class="par">parallel</span>{/if}</b>
            <span class="gs">{g.done}/{g.steps.length} steps · {closed(g) ? 'closed' : g.state}</span>
          </span>
        </div>
      {:else}
        <p class="dim pad">No steps in this project.</p>
      {/each}
      </div>
    </section>

    <section class="pn list" class:f={col === 't'}>
        <div class="ph">Steps<span class="n">{group?.steps.length ?? 0}</span>{#if isParallel(group?.sprint ?? null)}<span class="par">parallel</span>{/if}<span class="r"><span class="kb">↵</span> open</span></div>
        {#if group && group.sprint !== null}
          <div class="budget" aria-label="Sprint {group.sprint} hours">
            {@render meter('planned', group.planned, PLANNED_MAX)}
            {@render meter('actual', group.actual, ACTUAL_MAX)}
          </div>
        {/if}
      <div class="scroll">
      {#each group?.steps ?? [] as s, i (s.step)}
        {@const done = s.tasks.filter((t) => t.state === 'done').length}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="lr grid row flash s-{s.state}" use:flash={[`${project}/${s.step}`, s.state]} class:blocked={s.blocked_by?.length} class:f={i === si} role="link" tabindex="0" onclick={() => ((col = 't'), place(gi, i))} ondblclick={() => open(s)} onfocus={() => ((col = 't'), place(gi, i))}>
          <span class="dot s-{s.state}"></span>
          <span class="id">{s.step}</span>
          <span class="tt"><span class="t">{s.title}</span>{#if s.blocked_by?.length}<span class="wait" title={s.blocked_why}>needs {s.blocked_by.join(', ')}</span>{/if}{#if s.bulk_no}<span class="need" title={s.bulk_no}>needs you</span>{/if}<AccountTag account={s.account} {project} /></span>
          {#if s.state === 'doing' && s.tasks.length}
            <span class="prog"><span class="pbar" style="--x: var(--b)"><i style="width: {(done / s.tasks.length) * 100}%"></i></span><span class="id">{done}/{s.tasks.length}</span></span>
          {:else}
            <span class="id">{done}/{s.tasks.length}</span>
          {/if}
          <span class="sc"><span class="chip s-{s.state}">{s.state}</span></span>
        </div>
      {/each}
      </div>
    </section>

    <section class="pn">
      <div class="ph">Step info<span class="r"><span class="kb">↵</span> open</span></div>
      {#if cur}
        {@const done = cur.tasks.filter((t) => t.state === 'done').length}
        {@const nq = hub.questions.filter((q) => q.project === cur.project && q.step === cur.step).length}
        <div class="pv">
          <div class="ti"><span class="id">{cur.step}</span> · {cur.title}</div>
          <div class="st">
            <span class="chip s-{cur.state}">{cur.state}</span><span>{cur.model ?? '–'}</span><span class="tk">{done}/{cur.tasks.length} tasks</span>
          </div>
          <div class="tm">
            <span>planned {cur.planned == null ? '–' : `${fmtHours(cur.planned)} h`}</span>
            <span>agent {fmtHours(agentHours(cur))} h</span>
            <span>Anis {cur.own_hours == null ? '–' : `${fmtHours(cur.own_hours)} h`}</span>
            {#if noEnd(cur)}<span class="noend" title="Counted as 0: hubd never saw these runs end">{noEnd(cur)} {noEnd(cur) === 1 ? 'run' : 'runs'} with no end</span>{/if}
          </div>
          <div class="br"><span class="mono">{cur.branch ?? ''}</span>{#if cur.branch}<Copy text={cur.branch} label="branch" />{/if}</div>
          <div class="lb gl">GOAL</div>
          <p class="desc">{#if detail}<Inline text={goal(detail.spec) || 'No goal in the spec.'} />{:else}…{/if}</p>
          <div class="lb">TASKS<span>{done}/{cur.tasks.length}</span></div>
          <div class="tl">
            {#each cur.tasks as t}
              <div class="ck {t.state}"><span class="box">{#if t.state === 'done'}✓{/if}</span><span><Inline text={t.text} />{#if t.state === 'doing'} <em>← now</em>{/if}</span></div>
            {:else}
              <p class="dim">No checklist yet.</p>
            {/each}
          </div>
          <div class="bar">
            <a class="btn pri" href={href(cur)} onclick={() => back.set(project, { sprint: group.key, step: cur.step })}>Open <span class="kb">↵</span></a>
            <span class="nq">{nq} open {nq === 1 ? 'question' : 'questions'}</span>
          </div>
        </div>
      {:else}
        <p class="dim pad">No step selected.</p>
      {/if}
    </section>
  </div>
  {/if}
{/if}
{#if bulking}
  <BulkRun {project} {steps} parallel={parallel ?? []} cancel={() => (bulking = false)} done={() => (bulking = false)} />
{/if}
{#if closing}
  <CloseSprint {project} sprint={closing.sprint} status={closing.sprint === null ? undefined : eta?.status[closing.sprint]}
    cancel={() => (closing = null)}
    done={() => ((closing = null), watchEta(project))} />
{/if}
</div>

<style>
  .wsin { font: inherit; color: inherit; background: var(--dk); border: 1px solid var(--ac); border-radius: 5px; padding: 0 6px; height: 26px; width: 72px; outline: none; }
  .gone { flex: none; margin: 0; padding: 8px 28px; color: var(--y); overflow-wrap: anywhere; }
  .dim { color: var(--fgd); }
  /* Under the header: the hours left and their factor. Wraps, never cuts. */
  .eta { flex: none; display: flex; flex-wrap: wrap; gap: 2px 16px; padding: 0 28px 8px; font: 12.5px var(--mono); color: var(--fg2); overflow-wrap: anywhere; }
  .eta .line { color: var(--fg); }
  .eta .graph.failed { color: var(--y); }
  .pad { padding: 12px 16px; margin: 0; }
  .tabs { flex: none; display: flex; gap: 4px; padding: 0 28px; margin-top: -14px; border-bottom: 1px solid var(--sel); } /* in the gap under the header: it costs 15 px */
  .tabs button { font: inherit; color: var(--fg2); background: none; border: 0; border-bottom: 2px solid transparent; margin-bottom: -1px; padding: 6px 14px; display: flex; gap: 8px; align-items: center; cursor: pointer; }
  .tabs button.on { color: var(--fg); border-color: var(--ac); }
  .tabs .k { font: 11px var(--mono); color: var(--fgm); }
  .gtab { flex: 1; min-height: 0; }
  .etab { flex: 1; min-height: 0; display: flex; flex-direction: column; overflow-y: auto; }
  /* Fixed fractions: the columns keep their width whatever is selected. */
  .body { flex: 1; min-height: 0; padding: 8px 28px 22px; display: grid; grid-template-columns: 220px minmax(0, 5fr) minmax(0, 4fr); gap: 20px; align-items: stretch; }
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; }
  .short { display: none; }
  /* The selected sprint's budget, next to the sprint list and above its steps. Red only past the limit. */
  .budget { flex: none; display: flex; flex-wrap: wrap; gap: 4px 16px; padding: 8px 16px; border-bottom: 1px solid var(--sel); font: 12px var(--mono); color: var(--fg2); }
  .m { flex: 1 1 170px; min-width: 0; display: flex; align-items: center; gap: 8px; --x: var(--b); }
  .m .pbar { flex: 1; min-width: 16px; }
  .v { white-space: nowrap; }
  .m.over { color: var(--r); --x: var(--r); font-weight: 600; }
  .tm { flex: none; display: flex; flex-wrap: wrap; gap: 2px 8px; font: 12.5px var(--mono); color: var(--fg2); }
  .tm > span + span::before { content: "·"; margin-right: 8px; }
  .noend { color: var(--y); }
  .grid { display: grid; align-items: center; column-gap: 12px; padding: 0 16px; grid-template-columns: 10px 40px minmax(0, 1fr) 96px 80px; }
  /* A sprint: its number in a badge coloured by state, then name and progress. Half screen keeps the badge only. */
  .lr.gh { display: flex; align-items: center; gap: 12px; padding: 0 14px; min-height: 52px; }
  .nb {
    position: relative; flex: none; width: 28px; height: 28px; border-radius: 7px; display: flex; align-items: center; justify-content: center;
    font: 600 13px var(--mono); color: var(--fg2); box-shadow: inset 0 0 0 1px var(--mu);
  }
  .nb.g-current { color: var(--ac); box-shadow: inset 0 0 0 1.5px var(--ac); }
  .nb.g-done { background: var(--g); color: var(--bg); box-shadow: none; }
  .gt { display: flex; flex-direction: column; gap: 2px; min-width: 0; }
  .gt b { font-size: 13px; font-weight: 600; }
  .gs { font: 11px var(--mono); color: var(--fgm); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .mark { position: absolute; top: -5px; right: -5px; font-size: 9px; line-height: 1; color: var(--ac); }
  .row { min-height: 40px; cursor: pointer; }
  .row:hover { background: var(--lt); }
  .row.f:hover { background: var(--sel); }
  .id { font: 12.5px var(--mono); color: var(--fg2); }
  .tt { min-width: 0; display: flex; align-items: center; gap: 8px; }
  .tt .t { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .par { font: 11px var(--mono); color: var(--ac); border: 1px solid var(--ac); border-radius: 4px; padding: 0 5px; white-space: nowrap; }
  .gt .par { margin-left: 6px; }
  .pmark { position: absolute; bottom: -5px; right: -5px; font: 600 10px var(--mono); line-height: 1; color: var(--ac); background: var(--dk); border-radius: 3px; padding: 1px 2px; }
  /* A step a bulk run stops before: it needs Anis. */
  .need { flex: none; font: 11px var(--mono); color: var(--y); border: 1px solid var(--y); border-radius: 4px; padding: 0 5px; }
  /* Blocked (1113): dimmed, still readable. */
  .wait { flex: none; font: 11px var(--mono); color: var(--fg2); border: 1px solid var(--mu); border-radius: 4px; padding: 0 5px; white-space: nowrap; }
  .row.blocked .t { color: var(--fg2); }
  .row.blocked :is(.dot, .id, .sc, .prog) { opacity: 0.6; }
  .mdl { font: 11.5px var(--mono); border: 1px solid var(--mu); border-radius: 4px; padding: 0 6px; color: var(--fg2); }
  .prog { display: flex; align-items: center; gap: 6px; }
  .prog .pbar { flex: 1; }
  /* Todo has not started: an outline, not a fill. */
  .chip.s-todo { background: none; box-shadow: inset 0 0 0 1px var(--mu); }
  .pv { padding: 16px; display: flex; flex-direction: column; gap: 10px; flex: 1; min-height: 0; }
  .pv p.dim { margin: 0; }
  .ti { font-size: 17px; font-weight: 600; line-height: 1.3; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; flex: none; }
  .ti .id { font-size: 14px; }
  .st { display: flex; align-items: center; gap: 8px; flex: none; font: 12.5px var(--mono); color: var(--fg2); white-space: nowrap; overflow: hidden; }
  .st > span + span::before { content: "·"; margin-right: 8px; }
  .lb { flex: none; display: flex; gap: 10px; font: 10.5px var(--mono); color: var(--fg2); }
  .desc { margin: 0; flex: none; font-size: 13.5px; color: var(--fg2); line-height: 1.55; height: calc(3 * 1.55em); display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
  .br { flex: none; height: 22px; display: flex; align-items: center; gap: 8px; font-size: 12.5px; color: var(--fg2); min-width: 0; }
  .br .mono { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tl { flex: 1; min-height: 0; overflow-y: scroll; }
  .ck em { font-style: normal; font-size: 12px; }
  .bar { flex: none; display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between; gap: 6px 12px; border-top: 1px solid var(--sel); padding-top: 10px; }
  .nq { font: 12.5px var(--mono); color: var(--fg2); white-space: nowrap; }
  .ck { display: grid; grid-template-columns: 20px 1fr; gap: 10px; padding: 6px 0; border-bottom: 1px solid var(--sel); font-size: 13.5px; align-items: center; }
  .ck:last-child { border-bottom: 0; }
  .ck.todo { color: var(--fg2); }
  .ck.doing { color: var(--ac); font-weight: 500; }
  .box { width: 18px; height: 18px; border-radius: 5px; display: flex; align-items: center; justify-content: center; font-size: 11px; border: 1px solid var(--mu); }
  .done .box { background: var(--g); border-color: var(--g); color: var(--bg); }
  .doing .box { border: 2px solid var(--ac); }
  .btn { height: 34px; padding: 0 12px; border-radius: 7px; display: inline-flex; align-items: center; gap: 8px; font-size: 13px; text-decoration: none; }
  .btn.pri { background: var(--ac); color: var(--bg); font-weight: 500; }
  .btn.pri .kb { background: var(--bg); color: var(--ac); }
  /* Half screen (sidebar open: ~720 px of content): Sprints shrink to a strip, Steps drop the state chip. */
  @container (max-width: 1060px) {
    .eta { padding: 0 16px 6px; }
    .tabs { padding-left: 16px; padding-right: 16px; }
    .body { grid-template-columns: 56px minmax(0, 5fr) minmax(0, 4fr); gap: 12px; padding: 8px 16px 14px; }
    .full, .ph .n { display: none; }
    .short { display: inline; }
    .lr.gh { padding: 0; justify-content: center; }
    .grid { grid-template-columns: 10px 36px minmax(0, 1fr) 56px; padding: 0 12px; column-gap: 8px; }
    .grid .sc, .ph .r, .prog .pbar, .st .tk { display: none; }
    .prog { justify-content: flex-end; }
    .pv { padding: 12px; gap: 8px; }
  }
  /* A half tile at 1.25 scale with the sidebar (~500 px): Steps above Step info, both beside the badge strip. */
  @container (max-width: 600px) {
    .tabs .k { display: none; }
    .pv { padding: 8px 12px; gap: 6px; }
    .body { grid-template-columns: 44px minmax(0, 1fr); grid-template-rows: fit-content(40%) minmax(0, 1fr); gap: 8px; padding: 4px 12px 10px; }
    .body > .pn:first-child { grid-row: 1 / span 2; }
    .nb { width: 26px; height: 26px; }
    .grid.row { min-height: 34px; }
    .desc { height: calc(2 * 1.55em); -webkit-line-clamp: 2; line-clamp: 2; }
  }
  /* Both narrow and short (743x730 too, where the hours line wraps): Step info drops its header, the branch line and the GOAL label. */
  @container (max-width: 600px) and (max-height: 700px) {
    .body > .pn:last-child > .ph, .br, .gl { display: none; }
    .pn .pv { padding: 6px 12px; gap: 4px; }
  }
  /* Short windows: the header and gaps give back room, the columns scroll alone. */
  @container (max-height: 640px) {
    .body { padding-bottom: 10px; }
    .pv { gap: 6px; }
    .desc { font-size: 13px; }
  }
</style>
