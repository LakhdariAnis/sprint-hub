<script lang="ts">
  import { tick } from 'svelte'
  import { inView } from '../scroll'
  import { onMount } from 'svelte'
  import { cubicOut } from 'svelte/easing'
  import { flip } from 'svelte/animate'
  import { fade, fly } from 'svelte/transition'
  import { stopSprint } from '../BulkLine.svelte'
  import Header from '../Header.svelte'
  import NoProjects from '../NoProjects.svelte'
  import Room from '../Room.svelte'
  import { hub, loadPush, tintOf } from '../hub.svelte'
  import { jump, keys, openPush, say, toggleRail, useKeys } from '../keys.svelte'
  import { internship, pushes } from '../store.svelte'
  import { todayLine } from '../push'
  import { showOnReview } from './Review.svelte'
  import { actLabel, agoOf, cardKey, cardsOf, fmtMin, needName, ringOf, startWhy, stateOf, stepHash, stepOf, stripBars, waitsOnNeed, type Lane } from '../now'
  import { loadNow, now, panel, togglePanel } from '../now.svelte'
  import { startStep } from '../steps'

  const v = $derived(now.view)
  const lanes = $derived(v?.lanes ?? [])
  const needs = $derived(v?.needs ?? [])
  const started = $derived(!!v?.day.started)
  const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches
  const dur = (ms: number) => (reduced() ? 0 : ms)
  const slide = (x: number) => ({ x, duration: dur(180), easing: cubicOut })
  const rise = (delay = 0) => ({ y: 10, duration: dur(180), delay: dur(delay), easing: cubicOut })
  const C = 2 * Math.PI * 42

  const cards = $derived(v ? cardsOf(v) : [])
  let picked = $state('')
  let sel = $state(0)
  let msg = $state('')
  let bad = $state(false)
  const say_ = (text: string, isBad = false) => ((msg = text), (bad = isBad))
  let tickAt = $state(Date.now())
  const cur = $derived<Lane | undefined>(cards.find((l) => cardKey(l) === picked) ?? cards[0])
  const colorOf = (letter: string | null) => {
    const p = letter === '@' ? v?.mail?.project : lanes.find((l) => l.lane === letter)?.project
    return p ? tintOf(p) : 'var(--fg2)'
  }
  const dateText = $derived(v ? new Date(`${v.day.date}T12:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }).replace(',', '') : '')
  const left = $derived(!v?.day.left ? '' : v.day.left >= 60 ? `${Math.floor(v.day.left / 60)} h ${v.day.left % 60} min` : `${v.day.left} min`)
  const clock = $derived(v?.day.shift ? `${v.day.shift} shift${left ? `, ${left} left` : ''}` : v?.day.next_shift ? `outside the shifts, next ${v.day.next_shift}` : 'outside the shifts')
  // A lane's steps today (squares): done or checked ones are filled, a done step waiting for checked is half.
  const mine = (letter: string) => v?.steps.items.filter((s) => s.lane === letter) ?? []
  const isDone = (s: { state: string }) => s.state === 'done' || s.state === 'approved'
  const bars = $derived(v ? stripBars(v) : [])
  const total = $derived(bars.reduce((a, b) => a + b.w, 0) || 1)
  const hhmm = (iso: string) => iso.slice(11, 16)

  // The top line (from Today): deadlines of the next 7 days, a sync conflict in the vault, commits not pushed.
  let showConflicts = $state(false)
  $effect(() => void loadPush())
  const days = (iso: string) => {
    const [y, m, d] = iso.split('-').map(Number)
    const t = new Date(tickAt)
    return Math.round((Date.UTC(y, m - 1, d) - Date.UTC(t.getFullYear(), t.getMonth(), t.getDate())) / 86_400_000)
  }
  const when = (n: number) => (n < 0 ? `${-n} d late` : n === 0 ? 'today' : `in ${n} d`)

  // Pick keys for lane letters; `b` and `e` fall back on their app keys when the plan has no such lane.
  function pick(i: number, quiet = false) {
    if (!cards.length) return
    const l = cards[(i + cards.length) % cards.length]
    picked = cardKey(l)
    onNeed = false
    if (!quiet) say_(`lane ${l.lane}: ${l.name}${l.sprint ? `, sprint ${l.sprint}` : ''}`)
    tick().then(() => inView('.lane', '.focus', reduced() ? 'auto' : 'smooth'))
  }
  // The selected need stays in view in the rail.
  $effect(() => {
    void sel
    if (onNeed) tick().then(() => inView('.list .ni', '.focus'))
  })
  // A letter again moves on to its parallel sprint's card, and around.
  const step = (by: number) => pick((cur ? cards.indexOf(cur) : 0) + by)
  const letter = (c: string) => () => {
    const of = cards.filter((l) => l.lane === c.toUpperCase())
    if (of.length) pick(cards.indexOf(of[(of.indexOf(cur!) + 1) % of.length]))
    else if (c === 'b') toggleRail()
    else if (c === 'e') keys.errors = true
    else if (started) say_(`no lane ${c.toUpperCase()}`)
  }
  const letterKeys = Object.fromEntries([...'abcdef'].map((c) => [c, letter(c)]))
  const sure = (r: Response | null) => r?.ok

  async function reason(r: Response | null) {
    const why = r && (await r.json().catch(() => null))?.detail
    return typeof why === 'string' ? why : r ? `hubd answered ${r.status}` : 'hubd did not answer'
  }
  async function post(url: string) {
    const r = await fetch(url, { method: 'POST' }).catch(() => null)
    if (sure(r)) return null
    return reason(r)
  }

  // Opening a step from here counts as a look at its lane (the strip).
  // `hash`: where to, when not the Step page.
  function open(project: string, id: string, hash = stepHash(project, id)) {
    fetch(`/steps/${encodeURIComponent(project)}/${encodeURIComponent(id)}/looked`, { method: 'POST' }).catch(() => {})
    location.hash = hash
  }
  function openStep() {
    const id = cur && stepOf(cur)
    if (cur && id) open(cur.project, id)
    else say_('this lane has no step to open', true)
  }
  async function startDay() {
    if (!v?.start) return say_(started ? 'every lane goes on' : 'nothing planned: Tomorrow makes the plan', true)
    const why = await post(`/days/${v.day.date}/start`)
    if (why) return say_(why, true)
    say_('the day started')
    loadNow().catch(() => {})
  }
  const outside = () => say_(`sprint ${cur!.sprint} is not part of the day plan`)
  function stopQueue() {
    if (cur?.sprint) stopSprint(cur.project, cur.sprint)
    else say_('x stops the queue of a parallel sprint’s card')
  }
  async function startNext() {
    if (!cur) return
    if (cur.sprint) return outside()
    const stop = startWhy(cur)
    if (stop) return say_(stop)
    try {
      await startStep(cur.project, cur.next[0].step)
      say_(`${cur.lane}: ${cur.next[0].step} started`)
    } catch (e) {
      say_((e as Error).message, true)
    }
  }
  async function pause() {
    if (!cur || !v) return
    if (cur.sprint) return outside()
    if (cur.mode !== 'alone') return say_(`p pauses a lane that runs alone: ${cur.lane} is with you`)
    const resume = cur.state === 'stopped'
    const why = await post(resume ? `/days/${v.day.date}/start` : `/days/${v.day.date}/lanes/${encodeURIComponent(cur.project)}/pause`)
    if (why) return say_(why, true)
    say_(resume ? `${cur.lane} goes on` : `${cur.lane} paused: the step running ends, nothing new starts`)
    loadNow().catch(() => {})
  }
  const workspace = () => (cur?.workspace ? jump(cur.project) : say_(`${cur?.name ?? 'this lane'} has no workspace: W on its Project page sets one`, true))
  function move(by: number) {
    if (!needs.length) return say_('nothing waits')
    sel = Math.min(Math.max(sel + by, 0), needs.length - 1)
    onNeed = true
    togglePanel(true)
    say_(`${sel + 1} of ${needs.length}: ${needName(needs[sel])}`)
  }
  // The @ item opens the Internship project's Mails on the folder that waits; `c` copies its send command, the hub never sends.
  let onNeed = $state(false)
  function doNeed(i = sel) {
    const n = needs[i]
    if (!n) return say_('nothing waits')
    if (n.kind === 'check') return (showOnReview(n.project, n.step!), open(n.project, n.step!, '#/review'))
    if (!n.mail) return open(n.project, n.step!)
    internship.tab = 'mails'
    internship.go = n.mail.folder
    location.hash = `#/projects/${encodeURIComponent(n.project)}`
  }
  async function copyCommand() {
    const cmd = needs[sel]?.mail?.command
    if (!cmd) return say_('nothing in To send to copy', true)
    try {
      await navigator.clipboard.writeText(cmd)
      say_('copied: the hub never sends, run it in a terminal, then press s in To send')
    } catch {
      say_('Cannot copy: open To send and copy the command by hand', true)
    }
  }
  const mailAt = () => needs.findIndex((n) => n.mail)
  function pickMail() {
    const i = mailAt()
    if (i < 0) return say_('no mails wait')
    sel = i
    onNeed = true
    togglePanel(true)
    say_(`@ ${needs[i].why}`)
  }
  // `c` is lane C, unless the @ item was picked on purpose: then it copies.
  const cKey = () => (started && onNeed && needs[sel]?.mail ? copyCommand() : letterKeys.c())
  // Enter: the day not started starts it; a started one does the selected item.
  const enter = () => (started ? doNeed() : startDay())
  const click = (f: () => void) => (e: MouseEvent) => ((e.currentTarget as HTMLElement).blur(), f())

  useKeys({
    ...letterKeys, c: cKey, '@': () => started && pickMail(),
    ArrowLeft: () => cards.length && step(-1), ArrowRight: () => cards.length && step(1),
    o: () => cards.length && openStep(), s: () => cards.length && startNext(), p: () => cards.length && pause(), w: () => cards.length && workspace(),
    x: () => cards.length && stopQueue(),
    j: () => started && move(1), k: () => started && move(-1),
    Enter: enter, StartDay: startDay,
    '\\': () => (togglePanel(), say_(panel.open ? 'Needs you shown' : 'Needs you hidden')),
    t: () => (location.hash = '#/tomorrow'),
  })

  // A need that left shortens the list: the selection stays on the list.
  $effect(() => {
    if (sel > needs.length - 1) sel = Math.max(needs.length - 1, 0)
  })
  onMount(() => {
    const t = setInterval(() => ((tickAt = Date.now()), loadNow().catch(() => {})), 60000)
    return () => clearInterval(t)
  })
</script>

<div class="page">
<Header>
  {#snippet crumb()}Day{/snippet}
  Now
  {#snippet aside()}{#if v}{dateText} · {clock}{/if}{/snippet}
</Header>

<NoProjects />
{#if v?.room && v.profile}<Room room={v.room} profile={v.profile} />{/if}
{#if hub.deadlines.length || hub.conflicts.length || pushes.rows.length}
  <div class="top" aria-label="Deadlines and warnings">
    {#if hub.deadlines.length}
      <div class="dls" aria-label="Deadlines, next 7 days">
        <span class="lbl">Due</span>
        {#each hub.deadlines as dl (dl.date + dl.text)}
          <span class="dl" class:late={dl.overdue} title={dl.date}><b class="mono">{when(days(dl.date))}</b> {dl.text}{#if dl.link} <a class="mono" href="#/steps/{dl.link}">{dl.link}</a>{/if}</span>
        {/each}
      </div>
    {/if}
    {#if hub.conflicts.length}
      <div class="sc">
        <button type="button" class="scb" title={hub.conflicts.join('\n')} onclick={() => (showConflicts = !showConflicts)}>⚠ {hub.conflicts.length} sync {hub.conflicts.length === 1 ? 'conflict' : 'conflicts'} in the vault</button>
        {#if showConflicts}
          {#each hub.conflicts as c}<div class="scf">{c}</div>{/each}
          <div class="scf">Syncthing kept both versions. Compare them in Obsidian, then delete the copy by hand.</div>
        {/if}
      </div>
    {/if}
    {#if pushes.rows.length}<button type="button" class="scb np" onclick={openPush}>{todayLine(pushes.rows)}</button>{/if}
  </div>
{/if}

{#if !v}
  <p class="empty">{now.failed ? 'Cannot read Now. Is hubd running?' : 'Loading…'}</p>
{:else}
<div class="wrap" class:shut={!panel.open}>
  <div class="main">
    {#if !started}
      <section class="start" aria-label="Start the day" out:fade={{ duration: dur(120) }}>
        {#if v.lanes.length && v.start}
          <button type="button" class="big" onclick={click(startDay)}><span class="kb">Enter</span> Start the day</button>
          <p class="hint">{v.lanes.length} lane{v.lanes.length > 1 ? 's' : ''} run today. Nothing starts by itself.</p>
          <ul class="plan">
            {#each v.lanes as l (l.lane)}
              <li style="--x: {tintOf(l.project)}"><span class="tag">{l.lane}</span><b title={l.name}>{l.name}</b><span class="sub">{l.mode === 'alone' ? 'alone, to its goal' : 'with you, each step checked'} · goal {l.goal}</span>{#if l.current?.needs}<span class="sub wait">{l.current.step} {l.current.needs}</span>{/if}</li>
            {/each}
          </ul>
        {:else}
          <h2>Nothing planned for today</h2>
          <p class="hint">{v.lanes.length ? 'The plan has no shift left to run in.' : 'The day has no lane yet.'} <a href="#/tomorrow">Plan it on Tomorrow</a> <span class="kb">t</span></p>
        {/if}
      </section>
    {:else}
      <section class="today" aria-label="Steps today" in:fly={rise(120)}>
        <div class="count"><span class="n">{v.steps.done}</span><span class="of">/ {v.steps.planned} steps</span></div>
        <div class="squares" role="img" aria-label="{v.steps.done} of {v.steps.planned} steps done today">
          {#each v.steps.items as s (s.lane + s.step)}
            <span class="sq" class:fill={isDone(s) && s.checked} class:half={isDone(s) && !s.checked} class:now={s.state === 'doing'} style="--x: {tintOf(s.project)}" title="{s.lane} {s.step}"></span>
          {/each}
        </div>
        <div class="strip">
          <div class="lbl">Who you worked on today</div>
          {#if bars.length}
            <div class="bars" role="img" aria-label="Today from {hhmm(v.strip[0].from)}: {v.strip.map((s) => s.lane).join(', ')}">
              {#each bars as b, i (i)}<i style="flex: {b.w / total} 1 0; background: {tintOf(b.project)}">{b.lane}</i>{/each}
            </div>
            <div class="mono axis"><span>{hhmm(v.strip[0].from)}</span><span>{hhmm(v.strip[v.strip.length - 1].to)}</span></div>
          {:else}
            <div class="none">Nothing yet: it fills as you look at, check or work on a lane.</div>
          {/if}
        </div>
      </section>
    {/if}

    {#if started || cards.length}
      <section class="lanes" aria-label="Lanes" in:fly={rise(120)}>
        {#each cards as l, i (cardKey(l))}
          {@const st = stateOf(l)}
          {@const x = tintOf(l.project)}
          {@const done = mine(l.lane).filter(isDone).length}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
          <article class="lane" class:me={l.mode === 'with-me'} class:par={!!l.sprint} class:focus={cur === l} style="--x: {x}; --s: {st.color}" aria-label="Lane {l.lane}{l.sprint ? `, sprint ${l.sprint}` : ''}: {l.name}" onclick={() => pick(i)}>
            <div class="lt">
              <span class="tag">{l.lane}</span>
              <div class="who">{#if l.sprint}<div class="nm row" title="{l.name} · sprint {l.sprint}"><span>{l.name}</span><b>· sprint {l.sprint}</b></div>{:else}<div class="nm" title={l.name}>{l.name}</div>{/if}<div class="sub">{l.sprint ? 'parallel · not in the day plan' : l.mode === 'alone' ? 'alone · runs to its goal' : 'with me · you check each step'}</div></div>
              {#if !l.sprint}<span class="mono done">{done}/{mine(l.lane).length} today</span>{/if}
            </div>
            <span class="state"><span class="pulse" class:live={st.live}></span>{st.text}</span>
            <div class="body">
              <div class="ring">
                <svg aria-hidden="true" width="92" height="92" viewBox="0 0 100 100">
                  <circle cx="50" cy="50" r="42" fill="none" stroke="var(--sel)" stroke-width="8" />
                  <circle class="arc" cx="50" cy="50" r="42" fill="none" stroke-width="8" stroke-linecap="round" style="stroke-dasharray: {l.state === 'waits' ? C : ringOf(l) * C} {C}" transform="rotate(-90 50 50)" />
                </svg>
                <span class="inner">
                  {#if l.state === 'waits'}<span class="big2">done</span><span class="mono rs">{l.current ? fmtMin(l.current.minutes) : ''}</span>
                  {:else if l.state === 'running' || l.state === 'asks'}<span class="big2">{fmtMin(l.current?.minutes ?? 0).replace(' min', '')}</span><span class="mono rs">{l.current?.median ? `of ~${l.current.median} min` : 'min'}</span>
                  {:else}<span class="big2">–</span><span class="mono rs">no run</span>{/if}
                </span>
              </div>
              <div class="cur">
                {#if l.current}
                  <div class="clamp" title="{l.current.step} {l.current.title}"><span class="mono id">{l.current.step}</span> {l.current.title}</div>
                  <div class="sub">checklist {l.current.tasks[0]}/{l.current.tasks[1]}</div>
                {:else}<div class="sub">no step yet</div>{/if}
                {#if l.waiting}<div class="sub room">{l.waiting}</div>{:else if waitsOnNeed(l)}<div class="sub wait">{l.current!.needs}</div>{:else if l.reason && l.state !== 'stopped'}<div class="sub">{l.reason}</div>{/if}
              </div>
            </div>
            <div class="nx">
              <span class="lbl">{l.sprint ? `Next in sprint ${l.sprint}` : `Next in lane · goal ${l.goal}`}</span>
              {#each l.next as n (n.step)}
                <div class="q"><span class="mono id">{n.step}</span><span class="t clamp" title={n.title}>{n.title}</span><span class="chip" class:auto={n.how === 'auto'} class:you={n.how === 'needs you'}>{n.how}</span></div>
              {:else}<div class="q none">nothing after this</div>{/each}
            </div>
            <div class="acts">
              <button type="button" class="btn" onclick={click(() => (pick(i, true), openStep()))}><span class="kb">o</span> Open {stepOf(l) ?? ''}</button>
              {#if l.sprint}
                <button type="button" class="btn" onclick={click(() => (pick(i, true), stopSprint(l.project, l.sprint!)))}><span class="kb">x</span> {l.state === 'stopped' ? 'Dismiss' : 'Stop queue'}</button>
              {:else if l.mode === 'alone'}
                <button type="button" class="btn" onclick={click(() => (pick(i, true), pause()))}><span class="kb">p</span> {l.state === 'stopped' ? 'Go on' : 'Pause'}</button>
              {:else}
                <button type="button" class="btn" onclick={click(() => (pick(i, true), startNext()))}><span class="kb">s</span> Start next</button>
              {/if}
              {#if l.workspace}<button type="button" class="btn" onclick={click(() => (pick(i, true), workspace()))}><span class="kb">w</span> Workspace {l.workspace}</button>{/if}
            </div>
          </article>
        {/each}
        {#if started && v.mail}
          {@const m = v.mail}
          {@const mi = mailAt()}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
          <article class="lane mail" class:focus={mi >= 0 && onNeed && sel === mi} style="--x: {tintOf(m.project)}; --s: var(--y)" aria-label="Lane @: {m.project}" onclick={() => pickMail()} in:fly={rise(160)}>
            <div class="lt">
              <span class="tag">@</span>
              <div class="who"><div class="nm">Internship</div><div class="sub">mails · with me · no shift time</div></div>
            </div>
            <span class="state"><span class="pulse"></span>Waits for you · {m.why}</span>
            <div class="nx">
              <span class="lbl">Mails</span>
              <div class="q"><span class="t">To check → To send</span><span class="chip" class:you={m.check}>{m.check ? `${m.check} left` : 'none'}</span></div>
              <div class="q"><span class="t">Run the send command yourself</span><span class="chip" class:you={m.send}>{m.send ? `${m.send} to run` : 'none'}</span></div>
              {#if m.reply}<div class="q"><span class="t">Replies with a suggested status</span><span class="chip you">{m.reply}</span></div>{/if}
            </div>
            <div class="sub">Nothing is sent from here: <span class="mono">send_mail.py --send</span> is yours to run.</div>
            <div class="acts">
              <button type="button" class="btn" onclick={click(() => (pickMail(), doNeed(mailAt())))}><span class="kb">Enter</span> {actLabel(needs[mi])}</button>
              {#if m.command}<button type="button" class="btn" onclick={click(() => (pickMail(), copyCommand()))}><span class="kb">c</span> Copy send command</button>{/if}
            </div>
          </article>
        {/if}
      </section>
    {/if}

    <footer class="keys mono">
      {#if !started && cards.length}
        <span><span class="kb">Enter</span> start the day</span>
        <span><span class="kb">←</span><span class="kb">→</span> pick card</span>
        <span><span class="kb">o</span> open its step</span>
        <span><span class="kb">w</span> its workspace</span>
        <span><span class="kb">x</span> stop its queue</span>
      {:else if started}
        <span>{#each lanes.slice(0, 6) as l}<span class="kb">{l.lane.toLowerCase()}</span>{/each}<span class="kb">←</span><span class="kb">→</span> pick lane</span>
        <span><span class="kb">o</span> open its step</span>
        <span><span class="kb">s</span> start next</span>
        <span><span class="kb">p</span> pause / go on</span>
        <span><span class="kb">w</span> its workspace</span>
        {#if v.parallel?.length}<span><span class="kb">x</span> stop a parallel queue</span>{/if}
        <span><span class="kb">j</span><span class="kb">k</span> Needs you</span>
        <span><span class="kb">Enter</span> do the selected one</span>
        {#if v.mail}<span><span class="kb">@</span> its mails <span class="kb">c</span> copy send command</span>{/if}
        <span><span class="kb">\</span> hide / show panel</span>
      {:else}
        <span><span class="kb">Enter</span> start the day</span>
      {/if}
      <span><span class="kb">t</span> Tomorrow</span>
      <span class="msg" class:bad role="status" aria-live="polite">{msg}</span>
    </footer>
  </div>

  {#if started}
    {#if panel.open}
      <aside class="side" aria-label="Needs you" transition:fly={slide(40)}>
        <div class="sh"><span class="h">Needs you</span><span class="cnt">{needs.length}</span><button type="button" class="btn hide" aria-label="Hide panel" onclick={click(() => togglePanel(false))}><span class="kb">\</span> hide</button></div>
        <span class="sub">Oldest first.</span>
        <div class="list">
          {#each needs as n, i (n.kind + n.project + n.step + n.since + n.why)}
            <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
            <div class="ni" class:first={i === 0} class:focus={i === sel} style="--x: {colorOf(n.lane)}" role="group" aria-label="{n.project} {n.step ?? 'mails'}: {n.action}" in:fly={slide(24)} out:fly={slide(24)} animate:flip={{ duration: dur(160), easing: cubicOut }} onclick={() => ((sel = i), (onNeed = true))}>
              <div class="nt">
                <span class="tag sm">{n.lane ?? '·'}</span>
                <div class="who"><div class="nm" title={n.mail ? `${n.project} · mails` : needName(n)}>{n.mail ? 'Internship · mails' : needName(n)}</div><div class="mono sub" data-tick={tickAt}>{agoOf(n.since, tickAt)}</div></div>
              </div>
              <div class="why">{n.why}</div>
              <div><button type="button" class="btn" class:pri={i === sel} onclick={click(() => ((sel = i), doNeed(i)))}>{#if i === sel}<span class="kb">Enter</span>{/if} {actLabel(n)}</button></div>
            </div>
          {:else}
            <div class="why none">Nothing waits. Every lane runs: look at a lane's step or plan tomorrow.</div>
          {/each}
        </div>
      </aside>
    {:else}
      <button type="button" class="tab" aria-label="Show Needs you" onclick={click(() => togglePanel(true))} transition:fly={slide(24)}>
        <span class="cnt">{needs.length}</span><span class="kb">\</span><span class="vt">Needs you</span>
      </button>
    {/if}
  {/if}
</div>
{/if}
</div>

<style>
  .page { height: 100%; display: flex; flex-direction: column; container-type: inline-size; }
  .top { flex: none; padding: 0 28px 4px; display: flex; flex-direction: column; gap: 4px; font-size: 13.5px; }
  .dls { display: flex; flex-wrap: wrap; gap: 4px 18px; align-items: baseline; color: var(--fg2); }
  .dls .lbl { font: 11px var(--mono); letter-spacing: 0.1em; color: var(--fgm); text-transform: uppercase; }
  .dl b { font-weight: 500; color: var(--fg); white-space: nowrap; margin-right: 4px; }
  .dl.late, .dl.late b { color: var(--r); }
  .dl a { color: var(--fg2); margin-left: 6px; }
  .sc { color: var(--y); overflow-wrap: anywhere; }
  .scb { all: unset; cursor: pointer; color: var(--y); }
  .scb:focus-visible { outline: 1px solid var(--y); }
  .np { font: 12.5px var(--mono); overflow-wrap: anywhere; }
  .scf { font: 12.5px var(--mono); color: var(--fg2); padding: 2px 0 0 18px; }
  @container (max-width: 600px) { .top { padding: 0 16px 4px; } }
  .empty { padding: 12px 28px; color: var(--fgd); }
  .wrap { flex: 1; display: flex; min-height: 0; position: relative; }
  .main { flex: 1; min-width: 0; overflow-y: auto; padding: 8px 28px 0; display: flex; flex-direction: column; gap: 22px; }
  .start { display: flex; flex-direction: column; align-items: flex-start; gap: 14px; padding: 20px 0; }
  .start h2 { margin: 0; font-size: 22px; font-weight: 500; }
  .big { min-height: 64px; padding: 0 28px; border-radius: 12px; border: 1px solid var(--y); background: var(--y); color: var(--dkr); font: 600 20px var(--sans); display: inline-flex; align-items: center; gap: 14px; cursor: pointer; transition: transform 150ms ease-out; }
  .big .kb { background: var(--dkr); color: var(--y); }
  .big:active { transform: scale(0.98); }
  .hint { margin: 0; color: var(--fg2); font-size: 14px; }
  .hint a { color: var(--ac); }
  .plan { list-style: none; margin: 4px 0 0; padding: 0; display: flex; flex-direction: column; gap: 8px; width: min(520px, 100%); }
  .plan li { display: flex; align-items: center; gap: 12px; padding: 8px 12px; border: 1px solid var(--sel); border-radius: 10px; background: var(--dk); flex-wrap: wrap; }
  .plan .sub { margin-left: auto; }

  .today { display: flex; flex-wrap: wrap; gap: 16px 28px; align-items: center; }
  .count { display: flex; align-items: baseline; gap: 8px; }
  .n { font-size: 44px; font-weight: 600; line-height: 1; }
  .of { font-size: 18px; color: var(--fg2); }
  .squares { display: flex; gap: 5px; flex-wrap: wrap; }
  .sq { width: 16px; height: 16px; border-radius: 5px; border: 2px solid var(--x); background: transparent; transition: background-color 180ms ease-out, border-color 180ms ease-out; }
  .sq.now { background: color-mix(in srgb, var(--x) 25%, transparent); }
  .sq.fill { background: var(--x); }
  .sq.half { background: color-mix(in srgb, var(--x) 45%, transparent); }
    .strip { flex: 1 1 320px; min-width: 0; }
  .lbl { font: 11px var(--mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--fgm); }
  .strip .lbl { margin-bottom: 6px; }
  .bars { display: flex; height: 20px; border-radius: 4px; overflow: hidden; gap: 2px; }
  .bars i { display: grid; place-items: center; color: var(--dkr); font: 700 10px var(--mono); font-style: normal; min-width: 18px; }
  .axis { display: flex; justify-content: space-between; font-size: 10.5px; color: var(--fgm); margin-top: 3px; }
  .none { font-size: 13px; color: var(--fgm); }

  .lanes { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 16px; }
  .lane { background: var(--dk); border: 1px solid var(--sel); border-radius: 14px; padding: 16px; display: flex; flex-direction: column; gap: 12px; min-width: 0; cursor: pointer; outline: 2px solid transparent; outline-offset: 3px; transition: outline-color 150ms ease-out, border-color 160ms ease-out, background-color 160ms ease-out; }
  .lane.me { border-color: color-mix(in srgb, var(--y) 70%, transparent); }
  .lane.par { border-style: dashed; border-color: color-mix(in srgb, var(--x) 60%, transparent); }
  .lane.focus { outline-color: var(--fg); }
  .lt { display: flex; align-items: center; gap: 12px; }
  .tag { width: 38px; height: 38px; border-radius: 10px; display: grid; place-items: center; font: 700 16px var(--mono); color: var(--dkr); background: var(--x); flex: none; transition: background-color 160ms ease-out; }
  .tag.sm { width: 28px; height: 28px; font-size: 13px; border-radius: 8px; }
  .who { min-width: 0; flex: 1; }
  .nm { font-size: 16px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .nm.row { display: flex; gap: 6px; }
  .nm.row span { min-width: 0; overflow: hidden; text-overflow: ellipsis; }
  .nm b { flex: none; font-weight: 600; }
  .clamp { display: -webkit-box; -webkit-line-clamp: 2; line-clamp: 2; -webkit-box-orient: vertical; overflow: hidden; overflow-wrap: anywhere; }
  .plan b { min-width: 0; flex: 1 1 120px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { font: 11.5px var(--mono); color: var(--fg2); }
  .sub.wait { color: var(--y); }
  .sub.room { color: var(--m); overflow-wrap: anywhere; }
  .plan .sub.wait { flex-basis: 100%; margin-left: 0; }
  .done { margin-left: auto; font-size: 13px; color: var(--fg2); white-space: nowrap; }
  .state { display: inline-flex; align-items: center; gap: 8px; font: 600 13px var(--sans); color: var(--s); transition: color 160ms ease-out; min-width: 0; }
  .pulse { width: 10px; height: 10px; border-radius: 50%; background: var(--s); box-shadow: 0 0 0 4px color-mix(in srgb, var(--s) 25%, transparent); transition: background-color 160ms ease-out, box-shadow 160ms ease-out; flex: none; }
  .pulse.live { animation: breathe 2.4s ease-in-out infinite; }
  .body { display: flex; align-items: center; gap: 16px; }
  .ring { position: relative; width: 92px; height: 92px; flex: none; }
  .arc { stroke: var(--s); transition: stroke-dasharray 200ms ease-out, stroke 160ms ease-out; }
  .inner { position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; line-height: 1.1; }
  .big2 { font-size: 19px; font-weight: 600; }
  .rs { font-size: 10px; color: var(--fg2); }
  .cur { min-width: 0; }
  .id { color: var(--fg2); }
  .nx { display: flex; flex-direction: column; gap: 6px; }
  .q { display: flex; align-items: center; gap: 8px; font-size: 12.5px; padding: 6px 10px; border-radius: 8px; background: var(--lt); }
  .q .t { flex: 1; min-width: 0; overflow-wrap: anywhere; }
  .q.none { color: var(--fgm); }
  .chip { font: 11.5px var(--mono); border-radius: 10px; padding: 0 8px; line-height: 20px; white-space: nowrap; color: var(--fg2); background: color-mix(in srgb, var(--fg2) 16%, transparent); }
  .chip.auto { color: var(--g); background: color-mix(in srgb, var(--g) 16%, transparent); }
  .chip.you { color: var(--o); background: color-mix(in srgb, var(--o) 16%, transparent); }
  .acts { margin-top: auto; display: flex; gap: 8px; flex-wrap: wrap; }
  .btn { min-height: 34px; padding: 0 12px; border-radius: 6px; border: 1px solid var(--mu); background: var(--lt); color: var(--fg); font: 500 13px var(--sans); cursor: pointer; display: inline-flex; align-items: center; gap: 8px; transition: background-color 150ms ease-out, border-color 150ms ease-out; }
  .btn.pri { background: var(--y); border-color: var(--y); color: var(--dkr); }
  .btn.pri .kb { background: var(--dkr); color: var(--y); }

  .keys { margin-top: auto; display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 12px; color: var(--fg2); border-top: 1px solid var(--sel); padding: 12px 0 10px; }
  .keys .kb { margin-right: 3px; }
  .msg { margin-left: auto; color: var(--ac); }
  .msg.bad { color: var(--o); }

  .side { width: 340px; flex: none; min-height: 0; border-left: 1px solid var(--sel); background: var(--dk); display: flex; flex-direction: column; gap: 10px; padding: 18px 16px; box-sizing: border-box; }
  .sh { display: flex; align-items: center; gap: 10px; }
  .h { font-size: 16px; font-weight: 600; }
  .cnt { min-width: 22px; height: 22px; border-radius: 11px; background: var(--y); color: var(--dkr); display: grid; place-items: center; font: 700 12px var(--mono); padding: 0 6px; box-sizing: border-box; }
  .hide { margin-left: auto; min-height: 28px; padding: 0 8px; }
  .list { display: flex; flex-direction: column; gap: 10px; overflow-y: auto; min-height: 0; padding: 3px 3px 3px 0; margin: -3px 0; overscroll-behavior: contain; }
  .ni { border: 1px solid var(--sel); border-radius: 10px; padding: 12px; display: flex; flex-direction: column; gap: 8px; cursor: pointer; background: var(--bg); outline: 2px solid transparent; outline-offset: 2px; transition: outline-color 150ms ease-out, border-color 150ms ease-out, background-color 150ms ease-out; }
  .ni.first { border-color: var(--y); background: color-mix(in srgb, var(--y) 10%, var(--bg)); }
  .ni.focus { outline-color: var(--fg); }
  .nt { display: flex; align-items: center; gap: 10px; }
  .ni .nm { font-size: 14px; }
  .ni .nm { white-space: normal; overflow-wrap: anywhere; }
  .why { font-size: 12.5px; color: var(--fg2); overflow-wrap: anywhere; }
  .why.none { font-size: 13px; padding: 12px 0; }
  .tab { width: 44px; flex: none; border: 0; border-left: 1px solid var(--sel); background: var(--dk); display: flex; flex-direction: column; align-items: center; gap: 10px; padding-top: 18px; cursor: pointer; color: var(--fg2); font: inherit; }
  .vt { writing-mode: vertical-rl; font-size: 12.5px; }

  /* Half a screen: the panel lies over the lanes instead of squeezing them; the tab keeps its own strip. */
  @container (max-width: 860px) {
    .main { padding: 8px 16px 0 16px; }
    .wrap:not(.shut) .side { position: absolute; top: 0; right: 0; bottom: 0; width: min(340px, 88%); z-index: 2; box-shadow: -12px 0 24px color-mix(in srgb, var(--dkr) 60%, transparent); }
    .tab { position: absolute; top: 0; right: 0; bottom: 0; z-index: 2; }
    .wrap.shut .main { padding-right: 56px; }
  }
  @keyframes breathe { 50% { opacity: 0.45; } }
  @media (prefers-reduced-motion: reduce) {
    .big, .sq, .lane, .state, .pulse, .arc, .btn, .ni, .tag { transition: none; }
    .pulse.live { animation: none; }
  }
</style>
