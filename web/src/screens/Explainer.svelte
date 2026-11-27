<script lang="ts">
  // The Explainer tab of the Project page (661): `explainer.md` as a handout, a contents column beside it, or an empty state that writes it (660).
  import { tick, untrack } from 'svelte'
  import Markdown from '../Markdown.svelte'
  import { say } from '../keys.svelte'
  import { KINDS, split } from '../explainer'
  import { explainingOf, graphOf, setExplaining } from '../store.svelte'

  let { project }: { project: string } = $props()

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

  const doc = $derived(page?.exists ? split(page.text) : null)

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
</script>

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
            {#if doc.note}<div class="note">{doc.note}</div>{/if}
          </div>
        {/if}
      </nav>

      <article class="art">
        {#each doc.sections as s, i}
          <section id="s{s.n}" class:one={i === 0}>
            <span class="eyebrow">{s.n} · {s.title}</span>
            <Markdown text={s.body} />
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


  /* Half screen: no contents column, the text keeps its width. */
  @container (max-width: 980px) {
    .wrap { grid-template-columns: minmax(0, 1fr); gap: 0; padding: 28px 16px 80px; }
    .toc { display: none; }
    .one :global(.md > p:first-child) { font-size: 24px; }
  }
</style>
