<script lang="ts">
  import { tintOf } from '../hub.svelte'
  import { inView } from '../scroll'
  import { tick } from 'svelte'
  import Header from '../Header.svelte'
  import { dateOf, dayData } from '../day.svelte'
  import { ask, plainKey, say, useKeys } from '../keys.svelte'
  import { build, DEFAULT_SHIFTS, fit, flip, lanes, minutes, move, ownText, payload, pillOf, PILLS, setGoal, stopOf, sum, toEnd, toggle, total, warning, noShiftLeft, opensOn, type Card, type Day, type Strip } from '../tomorrow'

  const date = dayData.date
  const today = dateOf(0)
  const tomorrow = dateOf(1)
  const after = dateOf(2)
  const dateLabel = (iso: string) => new Date(`${iso}T12:00`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' }).replace(',', '')
  const dayName = (d: string) => (d === today ? 'Today' : d === tomorrow ? 'Tomorrow' : dateLabel(d))
  const days = [...new Set([today, tomorrow, after, date])].sort()
  // `t` walks Today, Tomorrow, the day after, round; from any other day it goes to Today.
  const next = [today, tomorrow, after][([today, tomorrow, after].indexOf(date) + 1) % 3]
  const word = date === today ? 'today' : date === tomorrow ? 'tomorrow' : date === after ? 'the day after' : dateLabel(date)

  let day = $state<Day>(build(dayData.cands, dayData.saved))
  // A shift left out of the saved plan is off; a day with neither is a day off.
  let shifts = $state<Record<'day' | 'night', boolean>>({ day: 'day' in dayData.saved.shifts, night: 'night' in dayData.saved.shifts })
  const spans = { day: dayData.saved.shifts.day ?? DEFAULT_SHIFTS.day, night: dayData.saved.shifts.night ?? DEFAULT_SHIFTS.night }
  const shiftsOut = () => Object.fromEntries((['day', 'night'] as const).filter((k) => shifts[k]).map((k) => [k, spans[k]]))
  const body = () => JSON.stringify(payload(day, shiftsOut(), dayData.saved.own_time))
  let baseline = $state(body())
  const dirty = $derived(body() !== baseline)

  let at = $state(0)
  let msg = $state('')
  let bad = $state(false)
  const say_ = (text: string, isBad = false) => ((msg = text), (bad = isBad))
  const cur = $derived(day.cards[at])
  const off = $derived(!shifts.day && !shifts.night)
  const sums = $derived(total(day))
  const noneLeft = $derived(date === today && noShiftLeft(shiftsOut(), new Date()))
  const warn = $derived(warning(day))
  const letters = $derived(Object.fromEntries(lanes(day).map((l) => [l.card.project, l.letter])))
  const goalOf = (c: Card) => (c.goal ? c.steps[c.goal - 1] : null)
  const line = (c: Card) => {
    const stop = stopOf(c)
    return `goal ${goalOf(c)?.step} (${c.goal} of ${c.steps.length} steps)${stop ? ` · stops at ${stop.step}: ${stop.blocked}` : ''}`
  }

  // The strip of today's own time (905): Tab moves between it and the cards. A pick is saved at once, no Save.
  let zone = $state<'plan' | 'strip'>('plan')
  let strip = $state<Strip[]>(dayData.strip)
  let sat = $state(0)
  const pick = (by: number) => ((sat = (sat + by + strip.length) % strip.length), say_(`${strip[sat].name}: ${strip[sat].own == null ? 'time not set' : ownText(strip[sat].own!)}`))
  function swap() {
    if (zone === 'strip') return ((zone = 'plan'), say_(`${word}: ${cur.name}`))
    if (!strip.length) return say_('nothing planned or run today: no time to set', true)
    zone = 'strip'
    say_(`today: ${strip[sat].name}, set your time`)
  }
  async function setOwn(key: string) {
    if (zone !== 'strip') return plainKey(key)
    const pill = pillOf(key)
    const row = strip[sat]
    if (!pill || !row) return
    const before = row.own
    row.own = pill.v
    const r = await fetch(`/days/${today}/own-time`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: JSON.stringify({ project: row.project, hours: pill.v }) }).catch(() => null)
    if (!r?.ok) {
      row.own = before
      const why = r && (await r.json().catch(() => null))?.detail
      return say_(`not saved: ${typeof why === 'string' ? why : r ? r.status : 'hubd did not answer'}`, true)
    }
    say_(`${row.name}: ${ownText(pill.v)} today, saved`)
  }

  const card = (project: string) => day.cards.find((c) => c.project === project)!
  function focusOn(i: number) {
    at = (i + day.cards.length) % day.cards.length
    say_(day.cards[at].name)
    tick().then(() => {
      // The sticky footer covers the bottom of the page: a card stops above it.
      const under = document.querySelector<HTMLElement>('.foot')?.offsetHeight ?? 0
      for (const c of document.querySelectorAll<HTMLElement>('.card')) c.style.scrollMarginBottom = `${under}px`
      inView('.card', '.focus', matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth')
    })
  }
  function goal(project: string, f: (d: Day) => Day) {
    const before = card(project)
    day = f(day)
    const c = card(project)
    if (!before.steps.length) return say_(`${c.name}: no steps yet, plan its sprint first`, true)
    if (!before.goal && !c.goal) return say_(`${c.name} is off: Space turns it on`, true)
    if (c.goal === before.goal) return say_(`${c.name}: ${line(c)}, the ${c.goal === c.steps.length ? 'last' : 'first'} step`)
    say_(`${c.name}: ${line(c)}`)
  }
  function flipOn(project: string) {
    const was = card(project).goal
    day = toggle(day, project)
    const c = card(project)
    if (!c.steps.length) return say_(`${c.name}: no steps yet, plan its sprint first`, true)
    say_(was ? `${c.name} off` : `${c.name} on: ${line(c)}`)
  }
  function mode(project: string) {
    day = flip(day, project)
    say_(`${card(project).name}: ${card(project).mode === 'alone' ? 'alone, runs to its goal' : 'with me, each step checked'}`)
  }
  function shift(k: 'day' | 'night') {
    shifts[k] = !shifts[k]
    say_(`${k} shift ${shifts[k] ? 'on' : 'off'}`)
  }
  // `#/tomorrow` is the day the page opens on; if the hash is that already, the date is named so the page reloads.
  const goTo = (d: string) => (location.hash = d === dateOf(opensOn(new Date())) && location.hash !== '#/tomorrow' ? '#/tomorrow' : `#/tomorrow/${d}`)
  const other = () => goTo(next)

  async function save() {
    const r = await fetch(`/days/${date}`, { method: 'PUT', headers: { 'content-type': 'application/json' }, body: body() }).catch(() => null)
    if (!r?.ok) {
      const why = r && (await r.json().catch(() => null))?.detail
      return say_(`not saved: ${typeof why === 'string' ? why : r ? r.status : 'hubd did not answer'}`, true)
    }
    baseline = body()
    say_(`saved ~/Hub/days/${date}.md`)
    say(`Saved ${dateLabel(date)}`)
    // Today's plan is also the strip's: a lane just added or dropped shows there.
    if (date === today) {
      const s = await fetch(`/days/${today}/strip`).catch(() => null)
      if (s?.ok) ((strip = await s.json()), (sat = 0), strip.length || (zone = 'plan'))
    }
  }

  useKeys({
    Tab: swap,
    ArrowLeft: () => (zone === 'strip' ? pick(-1) : focusOn(at - 1)), h: () => (zone === 'strip' ? pick(-1) : focusOn(at - 1)),
    ArrowRight: () => (zone === 'strip' ? pick(1) : focusOn(at + 1)), l: () => (zone === 'strip' ? pick(1) : focusOn(at + 1)),
    ArrowDown: () => zone === 'plan' && goal(cur.project, (d) => move(d, cur.project, 1)), j: () => zone === 'plan' && goal(cur.project, (d) => move(d, cur.project, 1)),
    ArrowUp: () => zone === 'plan' && goal(cur.project, (d) => move(d, cur.project, -1)), k: () => zone === 'plan' && goal(cur.project, (d) => move(d, cur.project, -1)),
    e: () => zone === 'plan' && goal(cur.project, (d) => toEnd(d, cur.project)),
    ' ': () => zone === 'plan' && flipOn(cur.project),
    m: () => zone === 'plan' && mode(cur.project),
    0: () => setOwn('0'), 1: () => setOwn('1'), 2: () => setOwn('2'), 3: () => setOwn('3'), '.': () => setOwn('.'), ',': () => setOwn('.'),
    t: other, d: () => shift('day'), n: () => shift('night'),
    Enter: save,
  })

  // Leaving with changes not saved asks first (the Navigation API; a reload or a closed window is `beforeunload`, main.ts).
  type Nav = { addEventListener: (t: 'navigate', f: (e: { cancelable: boolean; destination: { url: string }; preventDefault: () => void }) => void) => void; removeEventListener: Nav['addEventListener'] }
  $effect(() => {
    const navigation = (window as unknown as { navigation?: Nav }).navigation
    if (!navigation) return
    const guard: Parameters<Nav['addEventListener']>[1] = (e) => {
      if (!dirty || !e.cancelable) return
      e.preventDefault()
      const to = e.destination.url
      ask({ title: 'Leave without saving?', text: `The plan for ${word} has changes that are not saved.`, yes: 'Leave', run: () => ((baseline = body()), (location.href = to)) })
    }
    navigation.addEventListener('navigate', guard)
    return () => navigation.removeEventListener('navigate', guard)
  })

  const click = (f: () => void) => (e: MouseEvent) => ((e.currentTarget as HTMLElement).blur(), f())
</script>

<div class="page">
<Header>
  {#snippet crumb()}Day plan{/snippet}
  {dayName(date)}
</Header>

<div class="body">
  {#if strip.length}
    <section class="strip" class:on={zone === 'strip'} aria-label="Your time today">
      <div class="shead"><h2>Your time today</h2><span class="sub">{dateLabel(today)} · one tap per project, saved at once</span>{#if zone === 'strip'}<span class="kb">Tab</span>{/if}</div>
      <div class="srows">
        {#each strip as r, i (r.project)}
          <div class="srow" class:focus={zone === 'strip' && sat === i} style="--x: {tintOf(r.project)}" role="group" aria-label="Your time on {r.name}">
            <span class="tag">{r.letter ?? '–'}</span>
            <div class="who"><div class="nm" title={r.name}>{r.name}</div><div class="sub mono">{r.letter ? `${r.done} of ${r.planned} steps` : `${r.done} step${r.done === 1 ? '' : 's'} by hand`}</div></div>
            <div class="sq" aria-hidden="true">{#each { length: r.planned } as _, j}<span class:fill={j < r.done}></span>{/each}</div>
            <div class="pills">
              {#each PILLS as p (p.v)}<button type="button" class="pill" aria-pressed={r.own === p.v} aria-label="{r.name} {ownText(p.v)}" onclick={click(() => ((sat = i), (zone = 'strip'), setOwn(p.key)))}>{p.label}</button>{/each}
            </div>
          </div>
        {/each}
      </div>
    </section>
  {/if}

  <section class="days" aria-label="Which day">
    <div class="seg" role="group" aria-label="Which day">
      {#each days as d (d)}<button type="button" aria-pressed={d === date} onclick={click(() => d !== date && goTo(d))}>{d === today || d === tomorrow ? `${dayName(d)} · ` : ''}{dateLabel(d)}{#if d === next} <span class="kb">t</span>{/if}</button>{/each}
    </div>
    {#each ['day', 'night'] as const as k}
      <button type="button" class="sw" aria-pressed={shifts[k]} onclick={click(() => shift(k))}><span class="knob"></span>{k === 'day' ? 'Day' : 'Night'} {spans[k].replace('-', '–')} <span class="kb">{k[0]}</span></button>
    {/each}
    {#if off}<span class="dayoff">Day off. Nothing planned.</span>{/if}
    {#if noneLeft}<span class="dayoff" role="status">No shift is left today. You can still save.</span>{/if}
    {#if dayData.saved.error}<span class="dayoff">The day file is broken: {dayData.saved.error}</span>{/if}
  </section>

  {#if !off}
    <section aria-label="Projects {word}" class="projects">
      <p class="hint">Pick the <strong>goal</strong> of each project: the last step you want done {word}. Everything before it runs in sprint order.</p>
      <div class="grid">
        {#each day.cards as c, i (c.project)}
          {@const s = sum(c)}
          {@const x = tintOf(c.project)}
          {@const stop = stopOf(c)}
          <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
          <article class="card" class:in={c.goal > 0} class:out={!c.goal} class:focus={zone === 'plan' && at === i} style="--x: {x}" aria-label={c.name} onclick={() => (at = i)}>
            <div class="top">
              <span class="tag">{letters[c.project] ?? '–'}</span>
              <div class="who"><div class="nm" title={c.name}>{c.name}</div><div class="sub">{c.sprint ? `Sprint ${c.sprint}` : 'no sprint'}</div></div>
              <button type="button" class="sw" aria-pressed={c.goal > 0} aria-label="{c.name} {word}" disabled={!c.steps.length} onclick={click(() => ((at = i), flipOn(c.project)))}><span class="knob"></span></button>
            </div>
            <div class="seg small" role="group" aria-label="How you work on {c.name}">
              <button type="button" aria-pressed={c.mode === 'with-me'} onclick={click(() => { at = i; if (c.mode !== 'with-me') mode(c.project) })}>with me</button>
              <button type="button" aria-pressed={c.mode === 'alone'} onclick={click(() => { at = i; if (c.mode !== 'alone') mode(c.project) })}>alone</button>
              {#if at === i}<span class="kb">m</span>{/if}
            </div>
            <div class="rows">
              {#each c.steps as st, j (st.step)}
                <button type="button" class="st" title={st.blocked} class:take={j < c.goal} class:stop={st === stop} class:goal={j === c.goal - 1} aria-label="{c.name} goal {st.step}" aria-pressed={j === c.goal - 1} onclick={click(() => ((at = i), goal(c.project, (d) => setGoal(d, c.project, j + 1))))}>
                  <span class="mono id">{st.step}</span><span class="t" title={st.title}>{st.title}</span>{#if st === stop}<span class="flag halt">stops here</span>{:else if j === c.goal - 1}<span class="flag">goal</span>{/if}
                </button>
              {/each}
              {#if !c.steps.length}<div class="none">no steps yet: plan its sprint first</div>{/if}
            </div>
            {#if stop}<div class="halted">The run stops at {stop.step}: {stop.blocked}</div>{/if}
            <div class="mono sumline">{c.goal ? `${s.steps} step${s.steps > 1 ? 's' : ''} · ~${minutes(s.minutes)} of Claude${s.end ? ' · sprint done' : ''}` : `off ${word}`}</div>
          </article>
        {/each}
      </div>
      {#if warn}<div class="warn" role="status">{warn}</div>{/if}
    </section>
  {/if}

  <div class="foot">
    <section class="save" aria-label="Save">
      <div class="tot"><span class="n">{off ? 0 : sums.steps}</span><span class="u">steps {word} · Claude ~{minutes(off ? 0 : sums.minutes)}</span>{#if !off}<span class="fit" class:over={sums.steps > 18}>{fit(sums.steps)}</span>{/if}</div>
      <span class="where">{dirty ? 'Not saved' : `Saves ~/Hub/days/${date}.md`}</span>
      <button type="button" class="btn pri" onclick={click(save)}><span class="kb">Enter</span> Save</button>
    </section>
    <footer class="keys mono">
      <span><span class="kb">Tab</span> today's time / goals</span>
      <span><span class="kb">0</span><span class="kb">.</span><span class="kb">1</span><span class="kb">2</span><span class="kb">3</span> your time</span>
      <span><span class="kb">←</span><span class="kb">→</span> project</span>
      <span><span class="kb">↑</span><span class="kb">↓</span> move the goal</span>
      <span><span class="kb">e</span> goal = end of sprint</span>
      <span><span class="kb">Space</span> on / off</span>
      <span><span class="kb">m</span> with me / alone</span>
      <span><span class="kb">t</span> day · <span class="kb">d</span><span class="kb">n</span> shifts</span>
      <span><span class="kb">Enter</span> save</span>
      <span class="msg" class:bad role="status" aria-live="polite">{msg}</span>
    </footer>
  </div>
</div>
</div>

<style>
  .page { min-height: 100%; display: flex; flex-direction: column; container-type: inline-size; }
  .body { flex: 1; width: 100%; max-width: 1440px; margin: 0 auto; padding: 8px 28px 0; display: flex; flex-direction: column; gap: 20px; }
  @container (max-width: 600px) { .body { padding: 8px 16px 0; } }
  .strip { border: 1px solid var(--sel); border-radius: 14px; padding: 12px 14px; background: var(--dk); display: flex; flex-direction: column; gap: 10px; }
  .shead { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 12px; }
  .shead h2 { margin: 0; font-size: 15px; font-weight: 600; }
  .shead .sub { font-size: 12.5px; }
  .srows { display: grid; grid-template-columns: repeat(auto-fill, minmax(340px, 1fr)); gap: 8px 14px; }
  .srow { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; grid-template-areas: 'tag who pills' 'sq sq sq'; align-items: center; gap: 6px 10px; padding: 8px 10px; border-radius: 10px; border: 1px solid transparent; outline: 2px solid transparent; outline-offset: 2px; transition: outline-color 150ms ease-out, background-color 150ms ease-out; }
  .srow.focus { outline-color: var(--fg); background: color-mix(in srgb, var(--x) 8%, transparent); }
  .srow .tag { grid-area: tag; background: var(--x); color: var(--dkr); }
  .srow .who { grid-area: who; }
  .sq { grid-area: sq; display: flex; flex-wrap: wrap; gap: 3px; }
  .sq span { width: 12px; height: 12px; border-radius: 3px; border: 1px solid var(--x); transition: background-color 150ms ease-out; }
  .sq span.fill { background: var(--x); }
  .pills { grid-area: pills; display: inline-flex; gap: 4px; }
  .pill { min-height: 30px; min-width: 34px; padding: 0 8px; border-radius: 15px; border: 1px solid var(--mu); background: transparent; color: var(--fg2); font: 13px var(--mono); cursor: pointer; transition: background-color 150ms ease-out, border-color 150ms ease-out, color 150ms ease-out; }
  .pill[aria-pressed='true'] { background: var(--x); border-color: var(--x); color: var(--dkr); font-weight: 700; }
  .days { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 14px; }
  .dayoff { color: var(--y); font-weight: 600; }
  .hint { margin: 0 0 12px; font-size: 13px; color: var(--fg2); }
  .hint strong { color: var(--fg); }
  .grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 14px; }
  .warn { margin-top: 12px; font-size: 13.5px; color: var(--o); }

  .seg { display: inline-flex; border: 1px solid var(--mu); border-radius: 8px; overflow: hidden; align-items: center; }
  .seg button { border: 0; background: transparent; color: var(--fg2); padding: 0 14px; min-height: 36px; cursor: pointer; display: inline-flex; align-items: center; gap: 8px; transition: background-color 150ms ease-out, color 150ms ease-out; }
  .seg button[aria-pressed='true'] { background: var(--sel); color: var(--fg); }
  .seg.small { align-self: flex-start; }
  .seg.small button { min-height: 28px; padding: 0 12px; font-size: 12.5px; }
  .seg.small .kb { margin: 0 6px; }
  .sw { display: inline-flex; align-items: center; gap: 10px; min-height: 38px; padding: 0 14px 0 12px; border-radius: 20px; border: 1px solid var(--mu); background: var(--dk); color: var(--fg2); cursor: pointer; transition: border-color 150ms ease-out, color 150ms ease-out; }
  .sw[aria-pressed='true'] { border-color: var(--ac); color: var(--fg); }
  .sw:disabled { opacity: 0.45; cursor: not-allowed; }
  .knob { width: 34px; height: 20px; border-radius: 10px; background: var(--mu); position: relative; flex: none; transition: background-color 150ms ease-out; }
  .knob::after { content: ''; position: absolute; top: 3px; left: 3px; width: 14px; height: 14px; border-radius: 50%; background: var(--fg2); transition: left 150ms ease-out, background-color 150ms ease-out; }
  .sw[aria-pressed='true'] .knob { background: var(--ac); }
  .sw[aria-pressed='true'] .knob::after { left: 17px; background: var(--dkr); }

  .card { border-radius: 14px; padding: 14px; display: flex; flex-direction: column; gap: 10px; border: 1px solid var(--sel); background: var(--dk); min-width: 0; outline: 2px solid transparent; outline-offset: 3px; transition: outline-color 150ms ease-out, background-color 150ms ease-out, border-color 150ms ease-out; }
  .card.in { border-color: color-mix(in srgb, var(--x) 70%, transparent); background: color-mix(in srgb, var(--x) 7%, var(--dk)); }
  .card.out { background: transparent; border-style: dashed; }
  .card.focus { outline-color: var(--fg); }
  .top { display: flex; align-items: center; gap: 12px; }
  .tag { width: 34px; height: 34px; border-radius: 9px; display: grid; place-items: center; font: 700 15px var(--mono); flex: none; background: var(--lt); color: var(--fg2); transition: background-color 150ms ease-out; }
  .card.in .tag { background: var(--x); color: var(--dkr); }
  .who { min-width: 0; flex: 1; }
  .nm { font-size: 15.5px; font-weight: 600; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .sub { font: 11.5px var(--mono); color: var(--fg2); }
  .rows { display: flex; flex-direction: column; gap: 3px; }
  .st { display: flex; align-items: center; gap: 8px; padding: 4px 8px; border-radius: 6px; font-size: 12.5px; line-height: 1.3; color: var(--fgm); cursor: pointer; border: 1px solid transparent; background: transparent; text-align: left; transition: background-color 150ms ease-out, border-color 150ms ease-out, color 150ms ease-out; }
  .st .id { color: var(--fg2); min-width: 36px; flex: none; }
  .st .t { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .st.take { background: color-mix(in srgb, var(--x) 16%, transparent); color: var(--fg); }
  .st.goal { border-color: var(--x); background: color-mix(in srgb, var(--x) 26%, transparent); }
  .flag { margin-left: auto; font: 700 10.5px var(--mono); letter-spacing: 0.06em; text-transform: uppercase; color: var(--dkr); background: var(--x); border-radius: 4px; padding: 0 6px; }
  .flag.halt { background: var(--y); white-space: nowrap; }
  .st.take.stop { border-color: var(--y); }
  .halted { font-size: 12.5px; color: var(--y); overflow-wrap: anywhere; }
  .none { font-size: 13px; color: var(--fgm); padding: 4px 8px; }
  .sumline { font-size: 12px; color: var(--fg2); margin-top: auto; }

  .foot { position: sticky; bottom: 0; margin-top: auto; background: var(--bg); display: flex; flex-direction: column; gap: 12px; padding: 14px 0 10px; border-top: 1px solid var(--sel); }
  @container (max-width: 600px) { .foot { position: static; } }
  .save { display: flex; flex-wrap: wrap; align-items: center; gap: 10px 16px; }
  .tot { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 10px; }
  .n { font-size: 36px; font-weight: 600; line-height: 1; }
  .u { font-size: 15px; color: var(--fg2); }
  .fit { font-size: 14px; color: var(--g); }
  .fit.over { color: var(--o); }
  .where { margin-left: auto; font-size: 12.5px; color: var(--fgm); }
  .btn { min-height: 38px; padding: 0 16px; border-radius: 8px; border: 1px solid var(--mu); background: var(--lt); color: var(--fg); display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
  .btn.pri { background: var(--ac); border-color: var(--ac); color: var(--dkr); }
  .btn.pri .kb { background: var(--dkr); color: var(--ac); }
  .keys { display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 12px; color: var(--fg2); }
  .keys .kb { margin-right: 3px; }
  .msg { margin-left: auto; color: var(--ac); }
  .msg.bad { color: var(--o); }

  @media (prefers-reduced-motion: reduce) {
    .seg button, .sw, .knob, .knob::after, .card, .tag, .st, .srow, .sq span, .pill { transition: none; }
  }
</style>
