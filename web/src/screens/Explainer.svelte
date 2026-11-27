<script lang="ts">
  // The Explainer tab of the Project page (661): `explainer.md` as a handout, a contents column beside it, or an empty state that writes it (660).
  import { setContext, tick, untrack } from 'svelte'
  import Markdown from '../Markdown.svelte'
  import Inline from '../Inline.svelte'
  import { ask, say } from '../keys.svelte'
  import { setType } from '../steps'
  import { KINDS, bars, split, stages, rows, wrap } from '../explainer'
  import { matcher, type Chips } from '../links'
  import { explainingOf, graphOf, graphStatusOf, lists, setExplaining, typeOf } from '../store.svelte'

  // `onshow`: a chip was clicked: the nodes to light and the banner that says why.
  let { project, onshow }: { project: string; onshow: (ids: string[], note: string) => void } = $props()

  type Page = { exists: false } | { exists: true; text: string; written: string | null; commit: string | null; model: string | null; type: string | null; cost: number | null; guessed: boolean | null; stale: boolean }
  let page = $state.raw<Page | null>(null)
  let failed = $state<string | null>(null)
  const run = $derived(explainingOf(project))

  // Read when the tab opens and after each finished write (`run.done`); a write that is going on shows as such.
  $effect(() => {
    void run.done
    let live = true
    fetch(`/projects/${encodeURIComponent(project)}/explainer`)
      .then((r) => (r.ok ? r.json() : Promise.reject(r.status)))
      .then(
        (p) => {
          if (!live) return
          page = p
          failed = null
          untrack(() => p.writing !== explainingOf(project).writing && setExplaining(project, { writing: p.writing }))
        },
        () => live && ((page = null), (failed = 'Cannot load the explainer. Is hubd running?')),
      )
    return () => (live = false)
  })

  async function write() {
    setExplaining(project, { writing: true, failed: null })
    const r = await fetch(`/projects/${encodeURIComponent(project)}/explainer`, { method: 'POST' }).catch(() => null)
    if (r?.ok) return
    setExplaining(project, { writing: false })
    const why = r ? await r.json().then((b) => b.detail as string).catch(() => `HTTP ${r.status}`) : 'hubd is not running'
    say(why, true)
  }

  // Refresh (the button, `R`) asks first: it spends tokens. The old text stays on screen until the new one is written.
  export function refresh() {
    if (!page?.exists || run.writing || !graphOf(project)) return
    const last = page.cost ? ` The last write cost $${page.cost.toFixed(2)}.` : ''
    ask({ title: `Refresh the explainer of ${project}?`, text: `Claude reads the README, the code and the graph again and writes the page anew: about $0.10–0.30.${last} The text you see stays until it is done.`, yes: 'Refresh', run: write })
  }

  // The project's type, saved to its project.md. A page already written for another type may be written again.
  const kind = $derived(typeOf(project) ?? (page?.exists ? page.type : null) ?? '')
  async function pick(next: string) {
    const row = lists.projects?.find((p) => p.id === project)
    const was = row?.type ?? null
    if (row) row.type = next
    const why = await setType(project, next)
    if (why) return void (row && (row.type = was), say(why, true))
    say(`Type of ${project}: ${KINDS[next]}`)
    if (page?.exists)
      ask({ title: `Refresh the explainer for ${KINDS[next]}?`, text: `The stages of the page follow the type. Claude writes it again: about $0.10–0.30. Cancel keeps the page as it is.`, yes: 'Refresh', run: write })
  }

  const doc = $derived(page?.exists ? split(page.text) : null)

  // The project's nodes make the chips of the page: a code span that is exactly a label or a file (as in the chat, 659).
  let found = $state.raw<ReturnType<typeof matcher> | null>(null)
  $effect(() => {
    void graphStatusOf(project)?.at // a rebuild reads it again
    if (!graphOf(project) || !doc) return void (found = null)
    let live = true
    fetch(`/projects/${encodeURIComponent(project)}/graph`).then((r) => (r.ok ? r.json() : Promise.reject())).then(
      (g) => live && (found = matcher(g.nodes, g.links)),
      () => live && (found = null),
    )
    return () => (live = false)
  })
  setContext<Chips>('chips', {
    ids: (code) => found?.ids(code) ?? [],
    show: (ids, code) => {
      const around = found!.around(ids)
      onshow([...around], `${code} and its links · ${around.size} nodes`)
    },
  })

  // The contents column: the section on screen is the last one whose top has passed the top of the page. A jump says which it lands on.
  let scroller = $state<HTMLElement>()
  let active = $state(0)
  let jumping: ReturnType<typeof setTimeout> | undefined
  function seen() {
    if (jumping || !scroller) return
    const top = scroller.getBoundingClientRect().top + 96
    const at = [...scroller.querySelectorAll('section')].findLastIndex((s) => s.getBoundingClientRect().top <= top)
    active = Math.max(at, 0)
  }
  // The wheel, a touch or a key means Anis scrolls himself: the column follows again.
  const free = () => (clearTimeout(jumping), (jumping = undefined))
  function jump(i: number) {
    active = i
    clearTimeout(jumping)
    jumping = setTimeout(() => (jumping = undefined), 800)
    scroller?.querySelectorAll('section')[i]?.scrollIntoView({ block: 'start' })
  }
  // A page you can scroll with the keys at once.
  $effect(() => {
    if (doc) tick().then(() => scroller?.focus({ preventScroll: true }))
  })

  const when = (iso: string | null) => (iso ? new Date(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '')
  const TOKENS = ['--b', '--g', '--y', '--m', '--o', '--c', '--r']
  // The stage diagram: one box per stage, left to right, scrolls sideways when it is wider than the page.
  const BOX = { w: 116, h: 54, gap: 30 }
</script>

{#snippet fence(lang: string, body: string)}
  {#if lang === 'stages'}
    {@const st = stages(body)}
    {@const W = st.length * BOX.w + (st.length - 1) * BOX.gap}
    <div class="fig">
      <svg viewBox="0 0 {W} {BOX.h}" style="min-width: {W}px" role="img" aria-label="Stages: {st.map((s) => s.name).join(', then ')}">
        {#each st as s, i}
          {@const x = i * (BOX.w + BOX.gap)}
          {@const lines = wrap(s.name)}
          <g data-stage={i + 1} style="--x: var({TOKENS[i % TOKENS.length]})">
            <rect {x} y="0" width={BOX.w} height={BOX.h} rx="9" />
            <text x={x + BOX.w / 2} y={BOX.h / 2 - (lines.length - 1) * 8 + 4.5} text-anchor="middle">
              {#each lines as l, j}<tspan x={x + BOX.w / 2} dy={j ? 16 : 0}>{l}</tspan>{/each}
            </text>
            {#if i < st.length - 1}<path class="arrow" d="M{x + BOX.w + 6} {BOX.h / 2} h{BOX.gap - 12} m-5 -4 l5 4 l-5 4" />{/if}
          </g>
        {/each}
      </svg>
    </div>
    <div class="stages">
      {#each st as s, i}
        <div class="stage" style="--x: var({TOKENS[i % TOKENS.length]})">
          <span class="num">{i + 1}</span>
          <div>
            <h3>{s.name}</h3>
            <dl class="io">
              {#if s.input}<dt>in</dt><dd><Inline text={s.input} /></dd>{/if}
              {#if s.output}<dt>out</dt><dd><Inline text={s.output} /></dd>{/if}
              {#if s.numbers}<dt>numbers</dt><dd><Inline text={s.numbers} /></dd>{/if}
              {#if s.files}<dt>files</dt><dd><Inline text={s.files} /></dd>{/if}
            </dl>
          </div>
        </div>
      {/each}
    </div>
  {:else if lang === 'kpis'}
    <div class="kpis">
      {#each rows(body) as [value, label]}<div class="kpi"><b>{value}</b><span>{label}</span></div>{/each}
    </div>
  {:else if lang === 'weakspots-graph'}
    <aside class="gw" aria-label="Weak spots from the code graph">
      <span class="eyebrow">From the code graph · hubd, no Claude call</span>
      <Markdown text={body} />
    </aside>
  {:else}
    <div class="chart" role="img" aria-label="Bars: {bars(body).map((b) => `${b.label} ${b.value}`).join(', ')}">
      <div class="bars">
        {#each bars(body) as b}
          <span class="l" class:best={b.best}>{b.label}</span>
          <span class="t"><i style="width: {b.pct}%"></i></span>
          <span class="v" class:best={b.best}>{b.value}</span>
        {/each}
      </div>
    </div>
  {/if}
{/snippet}

{#if page && !failed}
  <div class="bar">
    <label>Type
      <select value={kind} onchange={(e) => pick(e.currentTarget.value)} aria-label="Project type">
        {#if !kind}<option value="" disabled>pick a type</option>{/if}
        {#each Object.entries(KINDS) as [k, name]}<option value={k}>{name}</option>{/each}
      </select>
    </label>
    {#if run.writing && page.exists}<span class="busy" role="status">Writing… {run.line}</span>
    {:else if run.failed && page.exists}<span class="bad" role="alert">It failed: {run.failed}</span>{:else}<span class="gap"></span>{/if}
    {#if page.exists}<button class="rf" type="button" onclick={refresh} disabled={run.writing || !graphOf(project)}>Refresh <span class="kb">R</span></button>{/if}
  </div>
{/if}
{#if failed}
  <p class="dim pad">{failed}</p>
{:else if !page}
  <p class="dim pad">…</p>
{:else if !doc}
  <div class="empty">
    <h2>No explainer yet</h2>
    <p>A page Claude writes once from the README, the code and the code graph: what this project is and how it works, like a course handout. It only reads: nothing in the repo changes.</p>
    {#if run.writing}
      <p class="busy" role="status">Writing it… {run.line}</p>
    {:else}
      {#if run.failed}<p class="bad" role="alert">It failed: {run.failed}</p>{/if}
      {#if !graphOf(project)}<p class="dim">It reads the code graph: press <span class="kb">G</span> to turn it on first.</p>{/if}
      <button class="go" type="button" onclick={write} disabled={!graphOf(project)}>Write it <span>(about $0.10–0.30)</span></button>
    {/if}
  </div>
{:else}
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div class="scroll" bind:this={scroller} onscroll={seen} onwheel={free} ontouchstart={free} onkeydown={free} tabindex="0" role="region" aria-label="Explainer">
    <div class="wrap">
      <nav class="toc" aria-label="Contents">
        {#if page.exists && page.type}<div class="tt">{(KINDS[page.type] ?? page.type).toUpperCase()}</div>{/if}
        {#each doc.sections as s, i}
          <button type="button" class:on={i === active} aria-current={i === active ? 'location' : undefined} onclick={() => jump(i)}><span>{s.n}</span>{s.title}</button>
        {/each}
        {#if page.exists}
          <div class="src">
            Written by Claude{page.written ? ` · ${when(page.written)}` : ''}{page.commit ? ' · commit ' : ''}{#if page.commit}<code>{page.commit.slice(0, 7)}</code>{/if}
            {#if page.stale}<span class="stale" title="The repo has commits after the one this was written from">stale</span>{/if}
            <button class="rf" type="button" onclick={refresh} disabled={run.writing || !graphOf(project)}>{run.writing ? 'Writing…' : 'Refresh'} <span class="kb">R</span></button>
            {#if doc.note}<div class="note">{doc.note}</div>{/if}
          </div>
        {/if}
      </nav>

      <article class="art">
        {#each doc.sections as s, i}
          <section id="s{s.n}" class:one={i === 0}>
            <span class="eyebrow">{s.n} · {s.title}</span>
            <Markdown text={s.body} {fence} fences={['stages', 'kpis', 'bars', 'weakspots-graph']} />
          </section>
        {/each}
      </article>
    </div>
  </div>
{/if}

<style>
  .dim { color: var(--fgd); }
  .pad { padding: 12px 28px; margin: 0; }
  .empty { max-width: 56ch; margin: 64px auto; padding: 0 28px; font: 17.5px/1.7 var(--read); }
  .empty h2 { font: 600 24px/1.3 var(--read); margin: 0 0 10px; }
  .empty p { margin: 0 0 14px; }
  .empty .dim { font: 14px var(--sans); }
  .busy { color: var(--ac); font: 14px var(--mono); overflow-wrap: anywhere; }
  .bad { color: var(--r); font: 14px var(--sans); overflow-wrap: anywhere; }
  .kb { font: 700 11px var(--mono); background: var(--fg2); color: var(--bg); border-radius: 3px; padding: 0 5px; }
  .go { font: 500 14px var(--sans); background: var(--ac); color: var(--bg); border: 0; border-radius: 7px; height: 36px; padding: 0 16px; cursor: pointer; }
  .go span { font-weight: 400; opacity: 0.8; }
  .go:disabled { background: var(--mu); color: var(--fg2); cursor: not-allowed; }

  .bar { flex: none; display: flex; align-items: center; gap: 12px; padding: 8px 28px; border-bottom: 1px solid var(--sel); font: 13px var(--sans); color: var(--fg2); }
  .bar label { display: flex; align-items: center; gap: 8px; }
  .bar select { font: inherit; color: var(--fg); background: var(--dk); border: 1px solid var(--mu); border-radius: 6px; height: 28px; padding: 0 8px; cursor: pointer; }
  .bar .gap { flex: 1; }
  .bar .busy, .bar .bad { flex: 1; min-width: 0; margin: 0; font: 12.5px var(--mono); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .rf { font: 500 13px var(--sans); background: var(--lt); color: var(--fg); border: 1px solid var(--mu); border-radius: 6px; height: 28px; padding: 0 10px; display: inline-flex; align-items: center; gap: 8px; cursor: pointer; flex: none; }
  .rf:disabled { color: var(--fgm); cursor: not-allowed; }
  .rf .kb { font: 700 10.5px var(--mono); background: var(--fg2); color: var(--bg); border-radius: 3px; padding: 0 4px; }
  .src .rf { margin-top: 10px; }
  .bar .rf { display: none; }

  .scroll { flex: 1; min-height: 0; overflow-y: auto; scroll-behavior: smooth; outline: none; }
  @media (prefers-reduced-motion: reduce) { .scroll { scroll-behavior: auto; } }
  .wrap { display: grid; grid-template-columns: 200px minmax(0, 760px); gap: 56px; justify-content: center; padding: 40px 28px 120px; }
  .toc { position: sticky; top: 24px; align-self: start; display: flex; flex-direction: column; gap: 2px; font-size: 13.5px; }
  .toc .tt { font: 11px var(--mono); letter-spacing: 0.1em; color: var(--fgm); padding: 0 10px 8px; }
  .toc button { font: inherit; text-align: left; border: 0; background: none; color: var(--fg2); padding: 5px 10px; border-radius: 6px; display: flex; gap: 10px; cursor: pointer; }
  .toc button span { font: 11.5px var(--mono); color: var(--fgm); width: 14px; flex: none; }
  .toc button:hover { background: var(--lt); color: var(--fg); }
  .toc button.on { background: var(--sel); color: var(--fg); }
  .src { margin-top: 18px; padding: 10px; font-size: 12px; color: var(--fgm); line-height: 1.5; border-top: 1px solid var(--sel); overflow-wrap: anywhere; }
  .src code { font: 11.5px var(--mono); }
  .stale { margin-left: 6px; color: var(--y); font: 600 11px var(--mono); border: 1px solid var(--y); border-radius: 9px; padding: 0 7px; }
  .note { margin-top: 8px; }

  .art { min-width: 0; font: 400 17.5px/1.72 var(--read); }
  section { scroll-margin-top: 24px; padding-bottom: 28px; }
  section + section { padding-top: 28px; border-top: 1px solid var(--sel); }
  .eyebrow { font: 600 11.5px var(--mono); letter-spacing: 0.12em; text-transform: uppercase; color: var(--ac); margin: 0 0 10px; display: block; }
  .art :global(.md) { line-height: inherit; }
  .art :global(.md p) { max-width: 66ch; margin: 0 0 0.9em; }
  .art :global(.md code) { font-size: 0.78em; background: var(--lt); padding: 2px 6px; border-radius: 5px; }
  .art :global(.md .h) { font-family: var(--read); }
  .art :global(.md .h3) { font-size: 19px; }
  .one :global(.md > p:first-child) { font-size: 28px; line-height: 1.35; max-width: 28ch; text-wrap: balance; }

  .fig { margin: 18px 0 8px; background: var(--dk); border-radius: 14px; padding: 18px; overflow-x: auto; }
  .fig svg { display: block; width: 100%; height: auto; }
  .fig rect { fill: var(--lt); stroke: var(--x); stroke-width: 1.5; }
  .fig text { font: 500 12.5px var(--sans); fill: var(--fg); }
  .fig .arrow { fill: none; stroke: var(--fgm); stroke-width: 1.5; stroke-linecap: round; stroke-linejoin: round; }
  .stages { display: flex; flex-direction: column; gap: 14px; margin: 16px 0; }
  .stage { display: grid; grid-template-columns: 36px minmax(0, 1fr); gap: 14px; }
  .num { width: 36px; height: 36px; border-radius: 50%; background: var(--lt); display: grid; place-items: center; font: 600 14px var(--sans); color: var(--x); border: 1.5px solid var(--x); }
  .stage h3 { font: 600 19px/1.35 var(--read); margin: 4px 0 8px; }
  .io { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 3px 12px; margin: 0; font: 13.5px/1.5 var(--sans); background: var(--dk); border-radius: 10px; padding: 10px 14px; }
  .io dt { color: var(--fgm); }
  .io dd { margin: 0; color: var(--fg); overflow-wrap: anywhere; }

  .gw { background: var(--dk); border-radius: 12px; padding: 12px 16px 2px; margin: 14px 0; border-left: 3px solid var(--y); }
  .gw .eyebrow { color: var(--fgm); }
  .gw :global(.md ul) { margin: 0 0 0.6em; padding-left: 1.2em; }
  .gw :global(.md li) { margin-bottom: 4px; font-size: 16px; }

  .kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; margin: 14px 0; }
  .kpi { background: var(--dk); border-radius: 12px; padding: 12px 14px; font-family: var(--sans); }
  .kpi b { display: block; font: 600 24px/1.2 var(--sans); font-variant-numeric: tabular-nums; overflow-wrap: anywhere; }
  .kpi span { font-size: 12.5px; color: var(--fg2); }
  .chart { background: var(--dk); border-radius: 14px; padding: 16px 18px; margin: 14px 0 8px; font: 13px var(--sans); }
  .bars { display: grid; grid-template-columns: minmax(100px, 210px) 1fr minmax(40px, auto); gap: 7px 12px; align-items: center; }
  .bars .l { color: var(--fg2); overflow-wrap: anywhere; }
  .bars .t { height: 14px; background: var(--lt); border-radius: 4px; position: relative; overflow: hidden; }
  .bars .t i { position: absolute; inset: 0 auto 0 0; border-radius: 4px; background: var(--b); }
  .bars .v { text-align: right; font: 600 13px var(--mono); font-variant-numeric: tabular-nums; }
  .bars .best { color: var(--fg); }

  /* Half screen: no contents column, the text keeps its width. */
  @container (max-width: 980px) {
    .wrap { grid-template-columns: minmax(0, 1fr); gap: 0; padding: 28px 16px 80px; }
    .toc { display: none; }
    .bar { padding: 8px 16px; }
    .bar .rf { display: inline-flex; }
    .one :global(.md > p:first-child) { font-size: 24px; }
  }
</style>
