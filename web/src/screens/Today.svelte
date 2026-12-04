<script lang="ts">
  import Header from '../Header.svelte'
  import NoProjects from '../NoProjects.svelte'
  import Inline from '../Inline.svelte'
  import BulkLine from '../BulkLine.svelte'
  import { hub } from '../hub.svelte'
  import { openPush, useKeys } from '../keys.svelte'
  import { lists, pushes, steps } from '../store.svelte'
  import { todayLine } from '../push'
  import { loadPush } from '../hub.svelte'
  import { ago, fmtHours } from '../steps'

  const groups = [
    { id: 'running', title: 'RUNNING', mark: '●', state: 'doing', empty: 'Nothing is running.' },
    { id: 'review', title: 'WAITING FOR YOU', mark: '◐', state: 'done', empty: 'Nothing to review.' },
    { id: 'next', title: 'NEXT UP', mark: '○', state: 'todo', empty: 'Nothing ready to start.' },
  ] as const

  // Re-read every 30 s: minutes since a run started, and "today" in the week.
  let now = $state(Date.now())
  $effect(() => {
    const t = setInterval(() => (now = Date.now()), 30_000)
    return () => clearInterval(t)
  })
  const since = (started?: string) => ago(started, now)

  const d = $derived(new Date(now))
  // ISO week number: the week of the Thursday.
  const week = $derived.by(() => {
    const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()))
    t.setUTCDate(t.getUTCDate() + 4 - (t.getUTCDay() || 7))
    return Math.ceil(((+t - Date.UTC(t.getUTCFullYear(), 0, 1)) / 86_400_000 + 1) / 7)
  })
  const hello = $derived(d.getHours() < 12 ? 'morning' : d.getHours() < 18 ? 'afternoon' : 'evening')
  const monday = $derived(new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7)))
  const sunday = $derived(new Date(monday.getFullYear(), monday.getMonth(), monday.getDate() + 6))
  const range = $derived(
    `${monday.toLocaleDateString('en-US', { month: 'short', day: 'numeric' })} – ${monday.getMonth() === sunday.getMonth() ? '' : sunday.toLocaleDateString('en-US', { month: 'short' }) + ' '}${sunday.getDate()}`,
  )

  let showConflicts = $state(false)
  const open = (k: string) => (location.hash = `#/steps/${k}`)

  $effect(() => void loadPush())
  const projects = $derived(lists.projects ?? [])

  // p / o / m / w / q / d focus a pane; j/k walk the rows of the Projects or Now pane.
  let focus = $state<'p' | 'o' | 'm' | 'w' | 'q' | 'd'>('p')
  const keysAll = $derived(groups.flatMap((g) => hub.today[g.id].filter((k) => steps[k])))
  let sel = $state('')
  const at = $derived(keysAll.includes(sel) ? sel : keysAll[0])
  let psel = $state(0)
  const move = (n: number) => {
    if (focus === 'o') sel = keysAll[Math.max(0, Math.min(keysAll.length - 1, keysAll.indexOf(at) + n))] ?? ''
    else if (focus === 'p') psel = Math.max(0, Math.min(projects.length - 1, psel + n))
  }
  const openProject = (id: string) => (location.hash = `#/projects/${encodeURIComponent(id)}`)
  useKeys({
    p: () => (focus = 'p'), o: () => (focus = 'o'), m: () => (focus = 'm'), q: () => (focus = 'q'), w: () => (focus = 'w'), d: () => (focus = 'd'), j: () => move(1), k: () => move(-1),
    Enter: () => (focus === 'q' ? (location.hash = '#/questions') : focus === 'o' ? at && open(at) : focus === 'p' && projects[psel] && openProject(projects[psel].id)),
  })

  // Whole days from today (local) to the deadline: negative = late. UTC math, so a DST change never skews it.
  const late = (iso: string) => {
    const [y, m, dd] = iso.split('-').map(Number)
    return Math.round((Date.UTC(y, m - 1, dd) - Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())) / 86_400_000)
  }
  const when = (n: number) => (n < 0 ? `${-n} d late` : n === 0 ? 'today' : `in ${n} d`)

  const reminders = $derived(
    hub.demo && ([['OVERDUE', hub.demo.reminders.overdue, 'r'], ['TODAY', hub.demo.reminders.today, ''], ['LATER', hub.demo.reminders.later, '']] as const),
  )
</script>

<div class="page">
<Header>
  {#snippet crumb()}{d.toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })} · week {week}{/snippet}
  Good {hello}, Anis
</Header>

<NoProjects />
{#if pushes.rows.length}<button type="button" class="np" onclick={openPush}>{todayLine(pushes.rows)}</button>{/if}
{#each projects.filter((p) => p.reviewMode === 'sprint') as p (p.id)}<BulkLine project={p.id} name />{/each}
{#if hub.conflicts.length}
  <div class="sc">
    <button type="button" class="scb" title={hub.conflicts.join('\n')} onclick={() => (showConflicts = !showConflicts)}>⚠ {hub.conflicts.length} sync {hub.conflicts.length === 1 ? 'conflict' : 'conflicts'} in the vault</button>
    {#if showConflicts}
      {#each hub.conflicts as c}<div class="scf">{c}</div>{/each}
      <div class="scf dim">Syncthing kept both versions. Compare them in Obsidian, then delete the copy by hand.</div>
    {/if}
  </div>
{/if}
<div class="body">
  <section class="pn pj" class:f={focus === 'p'} style="grid-column: span 8">
    <div class="ph">
      <span class="hk">p</span>Projects<span class="n">{projects.length} in the vault</span>
      <span class="r"><span class="kb">↵</span> open</span>
    </div>
    {#each projects as r, i (r.id)}
      <!-- svelte-ignore a11y_click_events_have_key_events -->
      <div class="pr" class:f={focus === 'p' && i === psel} role="link" tabindex="0" onclick={() => openProject(r.id)} onfocus={() => ((psel = i), (focus = 'p'))}>
        <span class="nm">{r.name}</span>
        <span class="pbar"><i style="width: {r.total ? (r.approved / r.total) * 100 : 0}%"></i></span>
        <span class="id">{r.approved}/{r.total}</span>
        <span class="chip" class:s-doing={r.running > 0} title="running">{r.running} running</span>
        <span class="chip" class:s-done={r.review > 0} title="to review">{r.review} review</span>
        <span class="id">{r.todo} todo</span>
      </div>
    {:else}
      <p class="dim pad">No projects yet.</p>
    {/each}
  </section>

  <div class="side" style="grid-column: span 4; grid-row: span 2">
  <section class="pn" class:f={focus === 'o'}>
    <div class="ph">
      <span class="hk">o</span>Now<span class="n">{hub.running} running · {hub.review} to review</span>
    </div>
    {#each groups as g}
      {@const list = hub.today[g.id].map((k) => steps[k]).filter(Boolean)}
      <div class="gr"><span class="s-{g.state}" style="color: var(--x)">{g.mark}</span>{g.title}</div>
      {#each list as s (s.project + '/' + s.step)}
        {@const k = `${s.project}/${s.step}`}
        {@const done = s.tasks.filter((t) => t.state === 'done').length}
        {@const cur = s.tasks.find((t) => t.state === 'doing') ?? s.tasks.find((t) => t.state === 'todo')}
        {@const extra = hub.demo?.steps[k]}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="cols lr" class:f={focus === 'o' && k === at} role="link" tabindex="0" onclick={() => open(k)} onfocus={() => (sel = k)}>
          <span class="dot s-{g.state}"></span>
          <span class="id">{s.step}</span>
          <span>{s.title}{#if g.id === 'running' && cur}<span class="s">now: <Inline text={cur.text} /></span>{/if}</span>
          {#if g.id === 'running'}
            <span class="id">{done}/{s.tasks.length} · {since(s.runs.at(-1)?.started)}</span>
          {:else if g.id === 'review'}
            {#if extra}<span class="chip {extra.check.ok ? 'x-g' : 'x-r'}">{extra.check.ok ? '✓' : '✗'} {extra.check.name}</span>{:else}<span class="id">{since(s.runs.at(-1)?.started)}</span>{/if}
          {:else}
            <span class="id">{s.project} · {s.by === 'me' ? 'me' : (s.model ?? '–')}</span>
          {/if}
        </div>
      {:else}
        <p class="dim pad">{g.empty}</p>
      {/each}
    {/each}
  </section>

  <section class="pn" class:f={focus === 'm'}>
    <div class="ph"><span class="hk">m</span>Reminders</div>
    {#if reminders}
      {#each reminders as [title, list, c]}
        <div class="gr" style={c && `color: var(--${c})`}>{title}</div>
        {#each list as r}
          {@const done = 'done' in r && r.done}
          {@const soon = 'soon' in r && r.soon}
          <div class="rm">
            <span class="ck" style={done ? 'background: var(--g); border-color: var(--g)' : c && `border-color: var(--${c})`}></span>
            <span style={done ? 'color: var(--fgm); text-decoration: line-through' : ''}>{r.text}</span>
            <span class="id" style={c ? `color: var(--${c})` : soon ? 'color: var(--y)' : ''}>{r.when}</span>
          </div>
        {/each}
      {/each}
    {:else}
      <p class="dim pad">No reminders yet.</p>
    {/if}
  </section>

  <section class="pn" class:f={focus === 'q'}>
    <div class="ph">
      <span class="hk">q</span><a class="qa" href="#/questions">Questions</a><span class="n">{hub.questions.length} open</span>
    </div>
    {#each hub.questions.slice(0, 3) as q (q.project + '/' + q.step + q.text)}
      <a class="rm qr" href="#/questions"><span class="id">{q.step}</span><span class="qx">{q.text}</span></a>
    {:else}
      <p class="dim pad">No open questions.</p>
    {/each}
    {#if hub.questions.length > 3}<a class="dim pad more" href="#/questions">+{hub.questions.length - 3} more</a>{/if}
  </section>

  <section class="pn" class:f={focus === 'd'}>
    <div class="ph"><span class="hk">d</span>Deadlines<span class="n">next 7 days</span></div>
    {#each hub.deadlines as dl (dl.date + dl.text)}
      {@const n = late(dl.date)}
      <div class="dl" style={dl.overdue ? 'color: var(--r)' : ''}>
        <span class="id" style={dl.overdue ? 'color: var(--r)' : ''} title={dl.date}>{when(n)}</span>
        <span>{dl.text}{#each dl.tags as t}<span class="chip">{t}</span>{/each}</span>
        {#if dl.link}<a class="id" href="#/steps/{dl.link}">{dl.link}</a>{/if}
      </div>
    {:else}
      <p class="dim pad">Nothing due in the next 7 days.</p>
    {/each}
  </section>


  </div>

  <section class="pn wp" class:f={focus === 'w'} style="grid-column: span 8">
    <div class="ph"><span class="hk">w</span>This week<span class="n">{hub.week?.week ?? ''} · {range}</span></div>
    {#if hub.week}
      {#each hub.week.warnings as w}
        <div class="wn">⚠ {w}</div>
      {/each}
      {#each ['work', 'personal'] as const as track}
        <div class="gr">{track.toUpperCase()}</div>
        {#each hub.week.tracks[track] as s (s.project + s.sprint)}
          {@const over = s.planned != null && s.hours_done > s.planned}
          <a class="sp" href="#/projects/{encodeURIComponent(s.project)}">
            <span class="top">
              <b class="nm">{s.name}</b><span class="id">Sprint {s.sprint}</span>
              <span class="st">
                <span class="id">{s.steps_done}/{s.steps_total} steps</span>
                <span class="id" class:r={over}>{fmtHours(s.hours_done)} / {s.planned == null ? '–' : fmtHours(s.planned)} h</span>
                <span class="id">{hub.week.days_left} d left</span>
              </span>
            </span>
            <span class="goal">{s.goal}</span>
          </a>
        {:else}
          <p class="dim pad">No {track} sprint.</p>
        {/each}
      {/each}
    {:else}
      <p class="dim pad">Reading the sprint tables…</p>
    {/if}
  </section>
</div>
</div>

<style>
  .dim { color: var(--fgd); }
  .np { all: unset; cursor: pointer; flex: none; padding: 0 28px 8px; font: 12.5px var(--mono); color: var(--y); overflow-wrap: anywhere; }
  .np:focus-visible { outline: 1px solid var(--y); }
  .pad { padding: 12px 16px; margin: 0; }
  /* Fills the window: no page scroll, every pane scrolls inside itself (same rules as the Project screen). */
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; }
  .body { flex: 1; min-height: 0; padding: 8px 28px 22px; display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); grid-template-rows: minmax(0, 1fr) minmax(0, 1.6fr); gap: 20px; }
  .pn { overflow-y: auto; }
  /* Rows keep their height: a shrinking flex row would run its text over the next row. */
  .pn > :global(*) { flex-shrink: 0; }
  .ph { position: sticky; top: 0; background: var(--dk); z-index: 1; }
  /* Now keeps the room, the others shrink to what is left. */
  .side > .pn { flex: 1 1 0; min-height: 88px; }
  .side > .pn:first-child { flex: 2.4 1 0; }
  .cols { display: grid; align-items: center; column-gap: 14px; padding: 0 16px; grid-template-columns: 14px 36px minmax(0, 1fr) auto auto; cursor: pointer; font-size: 14px; }
  .cols:hover { background: var(--lt); }
  .cols.f { background: var(--sel); }
  .side { display: flex; flex-direction: column; gap: 20px; min-height: 0; }
  .pr { display: grid; grid-template-columns: minmax(0, 1fr) 120px 48px auto auto 60px; align-items: center; column-gap: 14px; padding: 0 16px; height: 44px; border-bottom: 1px solid var(--sel); cursor: pointer; font-size: 14px; }
  .pr:hover { background: var(--lt); }
  .pr.f { background: var(--sel); box-shadow: inset 3px 0 0 var(--ac); }
  .nm { font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .id { font: 12.5px var(--mono); color: var(--fg2); }
  .rm { display: grid; grid-template-columns: 20px minmax(0, 1fr) auto; align-items: center; gap: 12px; padding: 0 16px; min-height: 44px; border-bottom: 1px solid var(--sel); }
  .qa { color: inherit; text-decoration: none; }
  .qr { grid-template-columns: 36px minmax(0, 1fr); color: inherit; text-decoration: none; }
  .qr:hover { background: var(--lt); }
  .qx { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .more { display: block; font-size: 13px; }
  .dl { display: grid; grid-template-columns: 64px minmax(0, 1fr) auto; align-items: center; gap: 12px; padding: 0 16px; min-height: 44px; border-bottom: 1px solid var(--sel); font-size: 14px; }
  .dl .chip { margin-left: 8px; }
  .sc { padding: 8px 28px 0; color: var(--y); overflow-wrap: anywhere; }
  .scb { all: unset; cursor: pointer; }
  .scb:focus-visible { outline: 1px solid var(--y); }
  .scf { font: 12.5px var(--mono); color: var(--fg2); padding: 2px 0 0 18px; }
  .wn { padding: 8px 16px; color: var(--y); border-bottom: 1px solid var(--sel); overflow-wrap: anywhere; }
  /* A sprint: name, number and numbers on one line that wraps; the goal below it, in full. */
  .sp { display: block; padding: 8px 16px; border-bottom: 1px solid var(--sel); color: inherit; text-decoration: none; }
  .sp:hover { background: var(--lt); }
  .sp .top { display: flex; flex-wrap: wrap; align-items: baseline; gap: 2px 12px; }
  .sp .nm { overflow-wrap: anywhere; }
  .sp .st { margin-left: auto; display: flex; flex-wrap: wrap; gap: 2px 12px; }
  .sp .r { color: var(--r); }
  .goal { display: block; margin-top: 2px; font-size: 13.5px; color: var(--fg2); overflow-wrap: anywhere; }
  .ck { width: 16px; height: 16px; border: 1.5px solid var(--mu); border-radius: 4px; }
  @container (max-width: 1060px) {
    .np { padding: 0 16px 6px; }
    .body { gap: 12px; padding: 8px 16px 14px; }
    .body > .pn { grid-column: span 7 !important; }
    .side { grid-column: span 5 !important; }
    .pbar, .pr .chip + .chip, .pr .id:last-child { display: none; }
    .pr { grid-template-columns: minmax(0, 1fr) 48px auto; }
    .cols { grid-template-columns: 14px 32px minmax(0, 1fr); column-gap: 8px; padding: 0 12px; }
    .cols > :last-child { display: none; }
  }
  /* One column: the body scrolls whole panes, in the order Now, Projects, Reminders, Questions, Deadlines, This week. */
  @container (max-width: 700px) {
    .body { display: flex; flex-direction: column; overflow-y: auto; gap: 10px; padding: 8px 12px 12px; scroll-snap-type: y proximity; }
    .side { display: contents; }
    .ph { position: static; }
    .body > .pn, .side > .pn, .side > .pn:first-child { flex: none; overflow: visible; min-height: 0; scroll-snap-align: start; }
    .side > .pn:nth-child(1) { order: 1; }
    .pj { order: 2; }
    .side > .pn:nth-child(2) { order: 3; }
    .side > .pn:nth-child(3) { order: 4; }
    .side > .pn:nth-child(4) { order: 5; }
    .wp { order: 6; }
    .cols, .rm, .dl { padding-top: 6px; padding-bottom: 6px; }
    .dl { grid-template-columns: 64px minmax(0, 1fr); }
    .dl > :nth-child(3) { grid-column: 2; }
    .dl .chip { display: inline-block; margin: 4px 6px 0 0; }
    .dl .chip:first-of-type { margin-left: 8px; }
  }
  @container (max-height: 640px) {
    .body { gap: 10px; padding-bottom: 10px; }
    .side { gap: 10px; }
    .side > .pn { min-height: 60px; }
    .side > .pn:first-child { flex-grow: 4; min-height: 150px; }
    .ph { height: 36px; }
  }
</style>
