<script lang="ts">
  import AccountTag from '../AccountTag.svelte'
  import { untrack } from 'svelte'
  import { flash } from '../motion'
  import { inView } from '../scroll'
  import AccountLine from '../AccountLine.svelte'
  import { pickMove } from '../accounts.svelte'
  import Approve from '../Approve.svelte'
  import Copy from '../Copy.svelte'
  import Inline from '../Inline.svelte'
  import Report from '../Report.svelte'
  import Pictures from '../Pictures.svelte'
  import Spec from '../Spec.svelte'
  import Workspace from '../Workspace.svelte'
  import { hub } from '../hub.svelte'
  import { chatAbout } from '../chat.svelte'
  import { ask, escArm, jump, newChat, say, useKeys } from '../keys.svelte'
  import { nav } from '../nav.svelte'
  import { loadNow, now as day } from '../now.svelte'
  import type { NowView } from '../now'
  import { ago, approveWith, checkStep, finishStep, goal, loadStep, markDone, reopenStep, requestChanges, resetStep, startedOn, startStep, stopStep, tickTask, whyParts, type Step } from '../steps'
  import { closeRow } from '../open.svelte'
  import { openReport, reportOf, reportsSeen, stepBase } from '../report.svelte'
  import { accountOf, key, put, remoteControlOf, steps, workspaceOf } from '../store.svelte'

  let { project, id }: { project: string; id: string } = $props()
  let error = $state('')

  const s = $derived(steps[key(project, id)])
  const done = $derived(s?.tasks.filter((t) => t.state === 'done').length ?? 0)

  // Only these states have a `start` move in the state table (src/hubd/states.py); hubd never runs `by: me` steps.
  const manual = $derived(s?.by === 'me')
  const canStart = $derived(s && (s.state === 'todo' || s.state === 'changes') && !manual)
  // A step with a need still open cannot start (1113): the buttons are off and the line below says why.
  const blocked = $derived(canStart && s?.blocked_by?.length ? (s.blocked_why ?? `needs ${s.blocked_by.join(', ')}`) : '')
  let busy = $state(false)
  // From `changes`, `s` resumes the last chat; `n` opens a new one when that chat cannot be resumed.
  const canFresh = $derived(s?.state === 'changes' && !manual)
  const start = (fresh = false) => {
    busy = true
    error = ''
    startStep(project, id, fresh)
      .then((d) => (put(project, d), say(startedOn(workspaceOf(project)))), (e: Error) => (error = `Start failed: ${e.message}`))
      .finally(() => (busy = false))
  }

  // A run whose end never arrived gets out of `doing` here: first press asks, second moves it.
  const canFinish = $derived(s?.state === 'doing' && !manual)
  const ticked = $derived(canFinish && !!s?.tasks.length && done === s.tasks.length)
  let confirming = $state(false)
  const finish = () => {
    busy = true
    error = ''
    finishStep(project, id)
      .then((d) => put(project, d), (e: Error) => (error = `Finish failed: ${e.message}`))
      .finally(() => ((busy = false), (confirming = false)))
  }
  const finishKey = () => canFinish && !busy && (confirming ? finish() : (confirming = true))

  // 1605: Esc twice or the red button ends the run's Claude (1504). It is more than one turn, so it asks once.
  const canStop = $derived(s?.state === 'doing' && !manual && !s.run_gone)
  const stop = (project: string, id: string) => {
    ask({ title: `Stop step ${id}?`, text: `Claude ends, with all it started. What it wrote stays, and starting the step goes on in the same chat. A bulk run it is in stops too.`, yes: 'Stop', run: () =>
      void stopStep(project, id).then(() => say(`${id} stopped by you`), (e: Error) => say(e.message, true)),
    })
  }

  // The terminal was closed: the last run's chat opens again. hubd says why when it cannot (chat still open…).
  const canReopen = $derived(!!s?.runs.length && !manual && (s.state === 'done' || (s.state === 'doing' && !!s.run_gone)))
  const reopen = () => {
    if (!canReopen || busy) return
    busy = true
    error = ''
    reopenStep(project, id)
      .then((d) => (put(project, d), say(startedOn(workspaceOf(project)))), (e: Error) => say(e.message, true))
      .finally(() => (busy = false))
  }
  const canReset = $derived(!manual && (s?.state === 'doing' || s?.state === 'done' || s?.state === 'changes'))
  const reset = () => {
    if (!canReset || busy) return
    ask({ title: `Reset ${id}?`, text: `${id} goes back to todo; s starts a new chat. Its runs, branch and commits stay.`, yes: 'Reset', run: () => {
      busy = true
      resetStep(project, id)
        .then((d) => (put(project, d), say(`${id} is todo again: s starts it`)), (e: Error) => say(e.message, true))
        .finally(() => (busy = false))
    } })
  }
  const canMark = $derived(!manual && (s?.state === 'todo' || s?.state === 'changes'))
  const mark = () => {
    if (!canMark || busy) return
    ask({ title: `Mark ${id} done?`, text: `For work done outside the hub: ${id} goes to review${s?.sprint_branch ? `, its branch merges into ${s.sprint_branch}` : ''}. No run is added.`, yes: 'Mark done', run: () => {
      busy = true
      markDone(project, id)
        .then((d) => (put(project, d), say(`${id} is done: review it`)), (e: Error) => say(e.message, true))
        .finally(() => (busy = false))
    } })
  }
  // The bar of a done step (908): `y` checked in a with-me lane of the started day, `a` approve in a `review: step` project
  // (a `review: sprint` step waits in its sprint's review), `c` request changes.
  const lane = $derived(day.view?.lanes.find((l) => l.project === project && l.mode === 'with-me' && l.state === 'waits' && l.current?.step === id))
  const canCheck = $derived(s?.state === 'done' && !s.checked && !!lane)
  const fix = (s: Step) => s.own_folder ? `cd '${s.folder}' && git merge ${s.sprint_branch}` : `${s.folder ? `cd '${s.folder}' && ` : ''}git switch ${s.sprint_branch} && git merge ${s.branch}`
  const canApprove = $derived(s?.state === 'done' && !s.sprint_branch)
  const bar = $derived(!!s && (canCheck || canApprove) && s.state === 'done')
  const upNext = $derived(lane?.next[0]?.step)
  let approving = $state(false)
  let own = $state('')
  let comment = $state('')
  let box = $state<HTMLInputElement>()
  let said = $state('')
  let leaving: ReturnType<typeof setTimeout> | undefined
  // Checked: shows what started, then goes back to Now; Esc in that moment stays here.
  const check = () => {
    if (!canCheck || busy || !lane) return
    const nextId = upNext
    busy = true
    error = ''
    checkStep(project, id)
      .then(async (d) => {
        put(project, d)
        // Read apart from the store: a `now` event's own read may be newer than ours and not in yet.
        const v: NowView | null = await fetch('/now').then((r) => r.json(), () => null)
        loadNow().catch(() => {})
        const l = v?.lanes.find((x) => x.project === project)
        said = !nextId ? 'Checked · the lane is at its goal' : l?.current?.step === nextId && (l.state === 'running' || l.state === 'asks') ? `Checked · ${nextId} started` : `Checked · ${nextId} waits for the next shift`
        leaving = setTimeout(() => ((leaving = undefined), (location.hash = '#/now')), 1100)
      }, (e: Error) => (error = `Check failed: ${e.message}`))
      .finally(() => (busy = false))
  }
  const approve = () => {
    if (!s || busy) return
    busy = true
    error = ''
    approveWith(s, s.base ?? 'base', own).then(({ step, said: line }) => {
      put(project, step)
      approving = false
      own = ''
      said = line
    }, (e: Error) => (error = e.message)).finally(() => (busy = false))
  }
  const changes = () => {
    if (!s || busy) return
    if (!comment.trim()) return void (error = 'Write what should change first.')
    busy = true
    error = ''
    requestChanges(project, id, comment.trim()).then((d) => (put(project, d), (comment = '')), (e: Error) => (error = e.message)).finally(() => (busy = false))
  }
  // A one-line box: pasted lines are joined with spaces (the browser would run them together).
  const paste = (e: ClipboardEvent) => {
    const text = e.clipboardData?.getData('text')
    if (!text || !box) return
    e.preventDefault()
    box.setRangeText(text.replace(/\s*[\r\n]+\s*/g, ' '), box.selectionStart ?? 0, box.selectionEnd ?? 0, 'end')
    comment = box.value
  }
  const yes = () => (approving ? approve() : confirming ? finishKey() : check())
  const back = () => (location.hash = `#/projects/${encodeURIComponent(project)}`)

  // The cursor starts on the current task: the one doing, else the first todo.
  // `by: me`: j/k pick a task, x or a click ticks it; hubd moves the step.
  let pick = $state<number | null>(null)
  const current = $derived.by(() => {
    const t = s?.tasks ?? []
    const i = t.findIndex((x) => x.state === 'doing')
    return i >= 0 ? i : Math.max(0, t.findIndex((x) => x.state === 'todo'))
  })
  const sel = $derived(pick ?? current)
  const tick = (n: number) => {
    error = ''
    pick = n
    tickTask(project, id, n).then((d) => put(project, d), (e: Error) => (error = `Tick failed: ${e.message}`))
  }
  const walk = (d: number) => manual && s && (pick = Math.max(0, Math.min(s.tasks.length - 1, sel + d)))

  // Close the tab (the sidebar's OPEN entry) and fall back to Now.
  const chat = $derived(hub.demo && hub.demo.chat.step === key(project, id) ? hub.demo.chat : null)
  // A finished step shows its report in place of the spec; `r` goes back and forth. A step that is not finished can have one
  // too, when Anis asked its chat for it (1705): `r` shows it, and it says so.
  const finished = $derived(s?.state === 'done' || s?.state === 'approved')
  let early = $state(false)
  $effect(() => {
    void reportsSeen.n
    const base = stepBase(project, id)
    if (s?.state !== 'doing') return void (early = false)
    let live = true
    reportOf(base).then((r) => live && (early = typeof r !== 'string' && r.source === 'report'))
    return () => (live = false)
  })
  let want = $state<boolean | null>(null) // the report (true) or the spec or chat (false) was asked for
  const reporting = $derived((finished || early) && (want ?? finished))
  const swap = () => (finished || early) && (want = !reporting)
  const view = () => (finished || early) && openReport(stepBase(project, id), id).then((r) => r && say(r.line, r.bad))
  let reportBody = $state<HTMLDivElement>()
  // The page takes j / k and the arrows from the browser: they scroll the report here.
  const scroll = (d: number) => reporting && (focus === 't' || !manual) && reportBody?.scrollBy({ top: d * 80 })
  let chosen = $state<'p' | 't' | null>(null) // p: checklist (from sprint/progress), t: report, chat or spec
  const focus = $derived(chosen ?? (finished || reporting ? 't' : 'p')) // a finished step is opened to read its report
  // Open questions first, answered ones after (stable sort keeps file order).
  const qs = $derived([...(s?.questions ?? [])].sort((a, b) => +a.answered - +b.answered))

  // `Ctrl+W`: out of OPEN, on to the next row. A typed comment or hours are asked about first; a run goes on.
  const leave = () => {
    const gone = () => ((comment = ''), (own = ''), closeRow(key(project, id)))
    if (!comment.trim() && !own.trim()) return void gone()
    ;(document.activeElement as HTMLElement | null)?.blur()
    ask({ title: `Close ${id}?`, text: 'What you typed is not sent and will be lost.', yes: 'Close', run: gone })
  }
  // The vault step wins over its command file; the screen says so when they differ.
  // The step's own `remote_control:` wins over the project's (same rule as hubd).
  const rc = $derived(s?.remote_control ?? remoteControlOf(project))
  const model = $derived(s?.model ?? s?.command_model ?? '–')
  const overridden = $derived(!!s?.model && !!s?.command_model && s.model !== s.command_model)
  const lastRun = $derived(s?.runs.at(-1))
  // Runs without a fence have no peak: they are left out, not 0.
  const peaks = $derived((s?.runs ?? []).flatMap((r) => (r.peak == null ? [] : [`${r.peak.toFixed(1)} GB`])))
  const est = '–' // shortcut: the step file has no estimate field yet; show it when hubd serves one
  // First paragraph under `## Goal`, else the first paragraph of the spec.
  const lead = $derived((goal(s?.spec) || s?.spec || '').split(/\n\s*\n/)[0].replace(/^#+\s.*\n?/, '').trim())

  const goBack = () => (leaving ? (clearTimeout(leaving), (leaving = undefined)) : approving ? (approving = false) : confirming ? (confirming = false) : back())
  // The first Esc does what it did (it leaves the page), so the second one is caught wherever it lands.
  function esc() {
    const armed = canStop && !leaving && !approving && !confirming
    const at = [project, id] as const
    goBack()
    if (armed) escArm(`Esc again to stop ${at[1]}`, () => {
      const run = steps[key(...at)]
      if (run?.state !== 'doing' || run.run_gone) return false
      stop(...at)
      return true
    })
  }
  // Only a step with a chat of Claude can go on elsewhere.
  const moveAway = () => (s?.runs.length && !manual ? pickMove({ project, step: id }, s.account ?? accountOf(project)) : say(`${id} has no chat to move`, true))
  // Full or room again: hubd sends no step event for it.
  $effect(() => {
    void hub.usage
    untrack(() => s?.runs.length && loadStep(project, id).then((d) => put(project, d), () => {}))
  })
  useKeys({ close: leave, M: () => void moveAway(), j: () => scroll(1) || walk(1), k: () => scroll(-1) || walk(-1), r: swap, V: view, x: () => manual && s?.tasks.length && tick(sel), p: () => (chosen = 'p'), c: () => (bar ? box?.focus() : chatAbout(project, id)), t: () => (chosen = 't'), s: () => canStart && !busy && (blocked ? say(`${id} cannot start: ${blocked}`, true) : start()), n: () => (canFresh ? !busy && (blocked ? say(`${id} cannot start: ${blocked}`, true) : start(true)) : newChat()), f: finishKey, o: reopen, R: reset, D: mark, w: () => jump(project), a: () => canApprove && !busy && (approving ? approve() : (approving = true)), y: yes, Escape: esc, ArrowLeft: goBack })

  // Ticked tasks show the clock time, the current one its minutes so far (re-read every 30 s).
  let now = $state(Date.now())
  $effect(() => {
    const t = setInterval(() => (now = Date.now()), 30_000)
    return () => clearInterval(t)
  })
  const time = (t: { state: string; at?: string }) =>
    !t.at || t.state === 'todo' ? '—'
    : t.state === 'done' ? t.at.slice(11, 16)
    : `${Math.max(0, Math.floor((now - Date.parse(t.at)) / 60_000))}m`

  const label = $derived.by(() => {
    if (s?.state !== 'doing') return s?.state ?? ''
    const t = ago(s.runs.at(-1)?.started, now)
    return t === '–' ? 'running' : `running · ${t}`
  })

  // Instant, no smooth scroll: the task is in view when the step opens.
  $effect(() => {
    void [sel, s?.tasks.length]
    inView('.rows .task', '.sel')
  })

  // Loaded before the screen shows (nav.svelte.ts); `nav.failed` says why when that load did not work.
  const loadError = $derived(nav.failed == null ? '' : nav.failed === 404 ? `No step ${id} in ${project}.` : `Cannot load ${project}/${id}. Is hubd running?`)
  $effect(() => {
    void [project, id]
    error = ''
    confirming = false
    approving = false
    own = ''
    comment = ''
    said = ''
    want = null
    chosen = null
    clearTimeout(leaving)
    leaving = undefined
    loadNow().catch(() => {})
  })
</script>

<div class="page">
<div class="hd">
  <div class="crumb"><a href="#/projects/{encodeURIComponent(project)}">{project}</a> › <span class="cur">{id}</span></div>
  {#if s}<Workspace n={workspaceOf(project)} /><span class="chip flash s-{s.state}" use:flash={[`${project}/${id}`, s.state]}><span class:breathe={s.state === 'doing'}>●</span> {label}</span>{#if manual}<span class="chip">manual</span>{/if}<AccountTag account={s.account} {project} />{/if}
  <span class="acts">
    {#if canStart}
      <button class="btn pri" type="button" disabled={busy || !!blocked} title={blocked} onclick={() => start()}>{s?.state === 'changes' ? 'Continue chat' : 'Start'} <span class="kb">s</span></button>
      {#if canFresh}
        <button class="btn" type="button" disabled={busy || !!blocked} onclick={() => start(true)} title={blocked || 'Claude cannot resume the old chat: start a new one with your comment'}>New chat <span class="kb">n</span></button>
      {/if}
    {:else if canStop}
      <button class="btn stop" type="button" title="Stop the run (Esc Esc)" onclick={() => stop(project, id)}>Stop <span class="kb">Esc Esc</span></button>
    {/if}
    {#if canReopen}
      <button class="btn" type="button" disabled={busy} onclick={reopen}><span class="t">Reopen chat</span> <span class="kb">o</span></button>
    {/if}
    {#if canMark}
      <button class="btn" type="button" disabled={busy} onclick={mark}><span class="t">Mark done</span> <span class="kb">D</span></button>
    {/if}
    {#if canReset}
      <button class="btn" type="button" disabled={busy} onclick={reset}><span class="t">Reset</span> <span class="kb">R</span></button>
    {/if}
    {#if canFinish}
      <button class="btn" type="button" disabled={busy} onclick={finishKey}><span class="t">Finish</span> <span class="kb">f</span></button>
    {/if}
    <button class="btn dim" type="button" onclick={leave}><span class="t">Close tab</span> <span class="kb">^W</span></button>
  </span>
</div>
{#if error || loadError}
  <p class="err">{error || loadError}</p>
{/if}
{#if confirming && canFinish}
  <p class="note ask">Finish this run? {id} goes to done, even if Claude is still working. <span class="kb">f</span> or <span class="kb">y</span> finish, <span class="kb">Esc</span> cancel.</p>
{:else if s?.run_gone && canFinish}
  <p class="note ask">The run is gone: no Claude session for it is running, and its end never arrived. <span class="kb">o</span> reopens the chat, <span class="kb">f</span> finishes it, <span class="kb">R</span> resets it.</p>
{:else if ticked}
  <p class="note">All tasks ticked. Exit Claude (<code>/exit</code>) to send it to review.</p>
{/if}
{#if blocked}
  <p class="note ask" role="note">{id} cannot start: {#each whyParts(blocked, s!.blocked_by!) as part}{#if part.id}<a href="#/steps/{encodeURIComponent(project)}/{encodeURIComponent(part.id)}">{part.text}</a>{:else}{part.text}{/if}{/each}</p>
{/if}
{#if s}<div class="acc-line"><AccountLine target={{ project, step: id }} full={s.full} move={s.move} /></div>{/if}
<!-- 802: why the run's end did not merge the step into its sprint branch. -->
{#if said}<p class="note" role="status">{said}</p>{/if}
{#if bar}
  <div class="bar" role="group" aria-label="Check this step">
    {#if approving}
      <Approve step={s!} base={s!.base ?? 'base'} {busy} bind:own onyes={approve} oncancel={() => (approving = false)} />
    {:else}
      {#if canCheck}<span class="q">Looked at it? <span class="kb">y</span> checked{#if upNext}, next: <b>{upNext}</b> starts{/if}</span>
        <button class="btn pri" type="button" disabled={busy} onclick={check}>Checked <span class="kb">y</span></button>{/if}
      {#if canApprove}<button class="btn" type="button" disabled={busy} onclick={() => (approving = true)}>Approve <span class="kb">a</span></button>{/if}
    {/if}
    <form onsubmit={(e) => (e.preventDefault(), changes())}>
      <input bind:this={box} bind:value={comment} onpaste={paste} oninput={() => (error = '')} onkeydown={(e) => e.key === 'Escape' && box?.blur()} placeholder="What should change? (c)" aria-label="Review comment" />
      <button class="btn" type="submit" disabled={busy}>Request changes</button>
    </form>
  </div>
{/if}
<!-- 1611b -->
{#if s?.own_folder && s.state === 'doing'}
  <p class="note" role="note">This chat works in a folder of its own: <code>{s.folder}</code></p>
{:else if s?.own_folder && s.folder_kept}
  <p class="note ask" role="note">Its own folder <code>{s.folder}</code> stays: {s.folder_kept}.</p>
{/if}
<!-- 802 -->
{#if s?.sprint_note && s.state === 'done'}
  {@const stuck = s.sprint_note !== 'nothing to merge'}
  <!-- One box with the fix command: two did not fit a half-screen tile. -->
  <p class="note" class:ask={stuck}>{s.sprint_branch}: {s.sprint_note}.{#if stuck}{' '}{s.own_folder ? 'The other steps go on without it: tell its chat to merge the sprint branch, or do it by hand.' : 'The next step of the sprint waits: merge it by hand, or request changes.'}{/if}{#if stuck && s.branch && s.sprint_note.startsWith('merge conflict')}<br />Fix by hand in {s.own_folder ? 'its own folder' : s.folder ? 'the folder of the sprint' : 'the repo'}: <code>{fix(s)}</code>, resolve the files, <code>git commit</code>. <Copy text={fix(s)} label="command" />{/if}</p>
{/if}
{#if s}
  {#if s.messages?.length}
    <!-- 1214: written from the phone, on its way to Claude. -->
    <section class="wait" aria-label="Messages that wait">
      <div class="q">{s.messages.length === 1 ? 'Your message waits' : `Your ${s.messages.length} messages wait`} for Claude{#if s.messages[0].reason}: {s.messages[0].reason}{/if}</div>
      {#each s.messages as m (m.id)}<div class="ms"><span class="tm">{m.at.slice(11, 16)}</span><span class="tx" title={m.text}>{m.text}</span>{#if m.pictures?.length}<Pictures urls={m.pictures} small />{/if}</div>{/each}
    </section>
  {/if}
  <div class="body" class:finished={finished || reporting}>
    <section class="pn head">
      <div class="crumb">STEP {s.step}</div>
      <h1>{s.title}</h1>
      {#if lead}<p><Inline text={lead} /></p>{/if}
      <div class="meta">
        <div title={overridden ? `The vault step says ${s.model}, .claude/commands/sprint-${s.step}.md says ${s.command_model}. The vault step wins.` : ''}><span>MODEL</span>{model}{#if overridden} <i class="over">not {s.command_model}</i>{/if}</div>
        <div><span>EST.</span>{est}</div>
        <div title={s.branch ?? ''}><span>BRANCH</span>{s.branch ?? '–'}</div>
        <div><span>BY</span>{s.by}</div>
      </div>
      {#if rc}<div class="last">Remote Control: on</div>{/if}
      {#if lastRun}
        <div class="last">{s.runs.length} {s.runs.length === 1 ? 'run' : 'runs'} · last started {lastRun.started?.slice(0, 16).replace('T', ' ')} · {lastRun.model}</div>
        {#if peaks.length}<div class="last cm"><span>RAM PEAK</span> {peaks.join(' · ')}</div>{/if}
        <!-- For the times hubd is down: the same chat by hand, from the repo. -->
        {#if lastRun.session && !manual}<div class="last cm resume" title="Session {lastRun.session}: run this in the repo to open the chat without hubd"><span>SESSION</span> <code>claude --resume {lastRun.session}</code></div>{/if}
      {/if}
      {#each s.ram_notes ?? [] as line}<div class="last cm ram">{line}</div>{/each}
      {#if s.review?.comment}<div class="last cm"><span>YOUR LAST COMMENT</span> {s.review.comment}</div>{/if}
    </section>

    <section class="pn ck" class:f={focus === 'p'} class:short={!s.tasks.length && !qs.length}>
      <div class="ph"><span class="hk">p</span>Checklist<span class="n">from sprint/progress/{s.step}.md</span><span class="r">live</span></div>
      {#if s.tasks.length}
        <div class="big">
          <b>{done}<span class="of"> / {s.tasks.length}</span></b>
          <div class="segs">
            {#each s.tasks as t}<i class={t.state}></i>{/each}
          </div>
        </div>
      {/if}
      <div class="rows">
        {#each s.tasks as t, i}
          <!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_no_noninteractive_tabindex, a11y_click_events_have_key_events -->
          <div class="task {t.state}" class:man={manual} class:sel={i === sel} role={manual ? "button" : undefined} tabindex={manual ? 0 : undefined} onclick={manual ? () => tick(i) : undefined}>
            <span class="ix">{i + 1}</span>
            <span class="box" aria-label={t.state}>{#if t.state === 'done'}✓{:else if t.state === 'doing'}<span class="spin"></span>{/if}</span>
            <span class="tx"><Inline text={t.text} /></span>
            {#if t.state === 'doing'}<span class="chip" style="--x: var(--ac)">now</span>{:else}<span class="tm">{time(t)}</span>{/if}
          </div>
        {:else}
          <p class="dim pad">No checklist yet.</p>
        {/each}
      </div>
      {#if qs.length}
        <div class="qa">
          <div class="l">? QUESTIONS · {qs.filter((q) => !q.answered).length} open<span class="from">from sprint/questions/{s.step}.md</span></div>
          {#each qs as q}
            <div class="qt" class:ans={q.answered}>
              {q.text}{#if q.answered && q.answer}<span class="a"> → {q.answer}</span>{/if}
            </div>
          {/each}
        </div>
      {/if}
    </section>

    <section class="pn right" class:f={focus === 't'}>
      {#if reporting}
        <div class="ph"><span class="hk">t</span>Report<span class="r"><button class="sw" type="button" onclick={view}><span class="kb">V</span> open in browser</button><button class="sw" type="button" onclick={swap}><span class="kb">r</span> spec</button></span></div>
        <div class="spec" bind:this={reportBody}>
          {#if !finished}<p class="early" role="status">not finished</p>{/if}
          <Report base={stepBase(project, id)} />
        </div>
      {:else if chat}
        <div class="ph">
          <span class="hk">t</span>Chat<span class="n">session {chat.session} · {chat.count} messages</span>
          <span class="r">{#if finished || early}<button class="sw" type="button" onclick={swap}><span class="kb">r</span> report</button>{/if}<span class="kb">^F</span> find <span class="kb">G</span> latest</span>
        </div>
        <div class="chat">
          {#each chat.messages as m}
            {#if m.kind === 'time'}
              <div class="ts">{m.text}</div>
            {:else if m.kind === 'me'}
              <div class="me">{m.text}</div>
            {:else}
              <div class="ai">
                <span class="av">C</span>
                <div>
                  <p><Inline text={m.text} /></p>
                  {#if m.tool}
                    <div class="tool">
                      {#if m.tool.ok === null}<span class="spin"></span>{:else}<span style="color: var(--{m.tool.ok ? 'g' : 'r'})">{m.tool.ok ? '✓' : '✗'}</span>{/if}
                      {m.tool.name} <span style="color: var(--fg)">{m.tool.arg}</span><span>{m.tool.info}</span>
                    </div>
                  {/if}
                </div>
              </div>
            {/if}
          {/each}
        </div>
        <!-- Replies come with the chat in a later sprint: the composer only shows where it will be. -->
        <div class="comp">
          <div class="in">Reply… type / for commands</div>
          <div class="bt"><span class="pill">{s.model ?? 'model'}</span><span>resumes {chat.session}</span><span class="go">^↵ send</span></div>
        </div>
      {:else}
        <div class="ph"><span class="hk">t</span>Spec<span class="n">from the repo</span>{#if finished || early}<span class="r"><button class="sw" type="button" onclick={swap}><span class="kb">r</span> report</button></span>{/if}</div>
        <div class="spec">
          {#if s.spec}
            <Spec text={s.spec} />
          {:else}
            <p class="dim">Spec missing: no spec file for this step in the repo.</p>
          {/if}
        </div>
      {/if}
    </section>
  </div>
{/if}
</div>

<style>
  /* Fills the window: no page scroll; the task list, spec and chat scroll inside their panes. */
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; }
  .dim { color: var(--fgd); }
  .pad { padding: 12px 16px; }
  .err { margin: 14px 20px 0; padding: 8px 12px; border: 1px solid var(--r); border-radius: 6px; color: var(--r); }
  .acc-line { flex: none; margin: 14px 20px 0; }
  .acc-line:empty { display: none; }
  .note { flex: none; margin: 14px 20px 0; padding: 8px 12px; border: 1px solid var(--g); border-radius: 6px; color: var(--g); }
  .note.ask { border-color: var(--y); color: var(--y); }
  /* Never taller than a few lines: the panes below keep their room. */
  .wait { flex: none; max-height: 132px; overflow: auto; margin: 14px 20px 0; padding: 9px 12px; border: 1px solid var(--sel); border-left: 3px solid var(--ac); border-radius: 6px; font-size: 13.5px; }
  .wait .q { color: var(--fg2); }
  .wait .ms { display: flex; align-items: baseline; gap: 10px; margin-top: 6px; }
  .wait .tx { min-width: 0; white-space: pre-line; display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
  @container (max-width: 700px) { .wait { max-height: 104px; } .wait .tx { -webkit-line-clamp: 1; line-clamp: 1; } }
  .note a { color: inherit; font-weight: 600; text-decoration: underline; }
  .bar { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; margin: 12px 20px 0; padding: 10px 14px; border: 1px solid var(--y); border-radius: 8px; background: color-mix(in srgb, var(--y) 8%, transparent); animation: unfold var(--t-move) var(--ease); }
  .bar .q { color: var(--y); }
  .bar form { display: flex; flex: 1; gap: 8px; min-width: 240px; }
  .bar input { flex: 1; min-width: 0; height: 34px; padding: 0 10px; border: 1px solid var(--mu); border-radius: 7px; background: var(--bg); }
  .bar :global(.btn.ghost) { background: transparent; }
  .bar input:focus-visible, .bar .btn:focus-visible { outline: 2px solid var(--ac); outline-offset: 2px; }
  .head .last.ram { color: var(--y); }
  .hd { height: 60px; flex: none; display: flex; align-items: center; gap: 12px; padding: 0 24px; border-bottom: 1px solid var(--sel); }
  .crumb { font: 12.5px var(--mono); color: var(--fg2); white-space: nowrap; }
  .crumb a { color: var(--fg2); text-decoration: none; }
  .crumb a:hover, .crumb .cur { color: var(--fg); }
  .acts { margin-left: auto; display: flex; gap: 8px; min-width: 0; }
  .btn {
    height: 34px; padding: 0 12px; border-radius: 7px; display: inline-flex; align-items: center; gap: 8px; font-size: 13px;
    border: 1px solid var(--sel); color: var(--fg); background: var(--dk); cursor: pointer;
  }
  /* Too narrow for every button (a gone run has three): labels cut with …, the keys stay. */
  .btn { min-width: 0; }
  .btn .t { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .btn .kb { flex: none; }
  .btn.dim { flex-shrink: 100; } /* Close tab goes first: ^W does the same */
  .btn.pri { border-color: var(--ac); background: var(--ac); color: var(--bg); font-weight: 500; }
  .btn.pri .kb { background: var(--bg); color: var(--ac); }
  .btn.dim { color: var(--fg2); }
  .btn.stop { border-color: var(--r); background: var(--r); color: var(--bg); font-weight: 500; }
  .btn.stop .kb { background: var(--bg); color: var(--r); }
  .btn:disabled { opacity: 0.5; cursor: default; }
  .body { flex: 1; padding: 16px 20px; display: grid; grid-template-columns: minmax(360px, 5fr) minmax(0, 7fr); grid-template-rows: auto minmax(0, 1fr); gap: 16px; min-height: 0; }
  .head { grid-column: 1; grid-row: 1; padding: 18px 20px; gap: 10px; }
  .head h1 { margin: 0; font-size: 23px; font-weight: 600; line-height: 1.25; }
  .head p { margin: 0; color: var(--fg2); font-size: 14px; line-height: 1.6; display: -webkit-box; -webkit-line-clamp: 3; line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
  .meta { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin-top: 4px; }
  .meta div { border: 1px solid var(--sel); border-radius: 7px; padding: 6px 10px; background: var(--bg); font-size: 13px; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .meta span { display: block; font: 10.5px var(--mono); color: var(--fg2); letter-spacing: 0.05em; }
  .over { font-style: normal; color: var(--y); }
  .last { font: 12px var(--mono); color: var(--fg2); overflow-wrap: anywhere; }
  .cm span { color: var(--fgd); }
  .resume { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; user-select: text; }
  .resume code { color: var(--fg); }
  .ck { grid-column: 1; grid-row: 2; }
  /* No checklist yet: the pane hugs its one line instead of filling the column. */
  .ck.short { align-self: start; }
  .right { grid-column: 2; grid-row: 1 / span 2; }
  .big { display: flex; align-items: center; gap: 14px; padding: 14px 16px; border-bottom: 1px solid var(--sel); }
  .big b { font-size: 26px; font-weight: 500; line-height: 1; }
  .of { color: var(--fg2); font-size: 16px; }
  .segs { flex: 1; display: flex; gap: 4px; }
  .segs i { flex: 1; height: 10px; border-radius: 3px; background: var(--sel); }
  .segs i.done { background: var(--g); }
  .segs i.doing { background: var(--ac); opacity: 0.6; }
  .rows { overflow: auto; min-height: 0; flex: 1; }
  .task {
    display: grid; grid-template-columns: 26px 24px minmax(0, 1fr) auto; align-items: center; gap: 10px; padding: 0 16px;
    min-height: 50px; border-bottom: 1px solid var(--sel); font-size: 14.5px; position: relative;
  }
  .ix { font: 12px var(--mono); color: var(--fgm); }
  .tm { font: 11.5px var(--mono); color: var(--fg2); }
  .task.man { cursor: pointer; }
  .task.sel { box-shadow: inset 3px 0 0 var(--ac); background: var(--sel); }
  .task.done { color: var(--fg2); }
  .task.todo .tx { color: var(--fg2); }
  .task.doing { background: color-mix(in srgb, var(--ac) 12%, transparent); }
  .task.doing::before { content: ''; position: absolute; left: 0; top: 0; bottom: 0; width: 3px; background: var(--ac); }
  .task.doing .ix { color: var(--ac); }
  .task.doing .tx { font-weight: 600; }
  .box { width: 22px; height: 22px; border-radius: 6px; display: flex; align-items: center; justify-content: center; font-size: 13px; font-weight: 700; border: 1.5px solid var(--mu); }
  .done .box { background: var(--g); border-color: var(--g); color: var(--bg); }
  .doing .box { border: 2px solid var(--ac); }
  .spin { width: 10px; height: 10px; border-radius: 50%; border: 2px solid var(--sel); border-top-color: var(--ac); animation: spin 1s linear infinite; }
  @keyframes spin { to { transform: rotate(360deg); } }
  .qa { flex: none; max-height: 30%; overflow: auto; margin: 14px 16px; border: 1px solid var(--y); border-radius: 8px; padding: 12px 14px; background: color-mix(in srgb, var(--y) 8%, transparent); }
  .qa .l { font: 11px var(--mono); color: var(--y); letter-spacing: 0.06em; }
  .qa .from { margin-left: 8px; color: var(--fgm); letter-spacing: 0; }
  .qt { margin-top: 6px; font-size: 14px; }
  .qt.ans { color: var(--fgm); }
  .qt .a { color: var(--fg2); }
  .spec { padding: 16px 20px; overflow: auto; min-height: 0; font-size: 14.5px; }
  .early { margin: 0 0 12px; padding: 4px 12px; border-left: 3px solid var(--y); color: var(--y); }
  .sw { background: none; border: 0; padding: 0; font: inherit; color: inherit; cursor: pointer; }
  .chat { flex: 1; padding: 20px 28px; display: flex; flex-direction: column; gap: 18px; overflow: auto; font-size: 15px; line-height: 1.65; }
  .ts { align-self: center; color: var(--fgm); font: 11.5px var(--mono); display: flex; align-items: center; gap: 10px; }
  .ts::before, .ts::after { content: ''; width: 50px; height: 1px; background: var(--sel); }
  .me { align-self: flex-end; max-width: 74%; background: var(--sel); border-radius: 14px 14px 4px 14px; padding: 9px 16px; }
  .ai { display: flex; gap: 14px; max-width: 92%; }
  .ai p { margin: 0 0 8px; }
  .av { flex: none; width: 28px; height: 28px; border-radius: 7px; background: var(--ac); color: var(--bg); font: 700 12px var(--mono); display: flex; align-items: center; justify-content: center; margin-top: 2px; }
  .tool { display: flex; align-items: center; gap: 10px; padding: 5px 12px; border: 1px solid var(--sel); border-radius: 6px; font: 12px var(--mono); color: var(--fg2); width: max-content; max-width: 100%; margin-bottom: 6px; background: var(--bg); }
  .tool .spin { width: 12px; height: 12px; }
  .comp { margin: 0 16px 16px; border: 1px solid var(--sel); border-radius: 10px; background: var(--bg); padding: 12px 14px 8px; opacity: 0.6; }
  .comp .in { color: var(--fgm); font-size: 14.5px; min-height: 26px; }
  .bt { display: flex; align-items: center; gap: 10px; font: 12px var(--mono); color: var(--fg2); }
  .pill { border: 1px solid var(--sel); border-radius: 10px; padding: 0 8px; }
  .go { margin-left: auto; font-weight: 700; color: var(--bg); background: var(--ac); padding: 2px 10px; border-radius: 4px; }
  /* Half screen (sidebar open: ~720 px of content): one slim column pair, smaller texts. */
  @container (max-width: 1060px) {
    .hd { padding: 0 16px; }
    .body { padding: 12px 16px; gap: 12px; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
    .head { padding: 14px 16px; }
    .head h1 { font-size: 20px; }
    .meta { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .meta div { white-space: normal; overflow-wrap: anywhere; }
    .ck .ph .n { display: none; }
    .task { padding: 0 12px; gap: 8px; }
    .spec, .chat { padding: 12px 16px; }
  }
  /* A half tile at 1.25 scale with the sidebar (~500 px): the head spans the width so the facts fit in one row,
     Checklist and Spec share the row below. A long branch wraps instead of being cut. */
  @container (max-width: 600px) {
    .btn { white-space: nowrap; padding: 0 8px; gap: 6px; }
    .hd, .acts { gap: 6px; }
    .btn.stop .kb { display: none; }
    .body { grid-template-columns: minmax(0, 5fr) minmax(0, 4fr); }
    .head { grid-column: 1 / -1; }
    .right { grid-row: 2; }
    .meta { grid-template-columns: repeat(4, minmax(0, 1fr)); }
    /* Finished: two panes side by side are too narrow to read a report. One takes the width, p / t pick it. */
    .body.finished .ck, .body.finished .right { grid-column: 1 / -1; grid-row: 2; }
    .body.finished .pn:not(.f):not(.head) { display: none; }
    .body.finished .head .last:not(.cm) { display: none; }
    .ix { display: none; }
    .task { grid-template-columns: 24px minmax(0, 1fr) auto; }
  }
  /* Short windows: the header band and head pane give back room. */
  @container (max-height: 640px) {
    .hd { height: 48px; }
    .body { padding-top: 8px; padding-bottom: 8px; gap: 8px; }
    .head { padding: 10px 14px; gap: 6px; }
    .head h1 { font-size: 17px; }
    .head p { -webkit-line-clamp: 1; line-clamp: 1; }
    .meta { grid-template-columns: repeat(4, minmax(0, 1fr)); margin-top: 0; }
    .meta div { padding: 3px 8px; }
    .big { padding: 8px 14px; }
    .task { min-height: 40px; }
    .qa { margin: 8px 12px; padding: 8px 12px; }
  }
</style>
