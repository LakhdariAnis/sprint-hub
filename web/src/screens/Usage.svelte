<script lang="ts">
  import { untrack } from 'svelte'
  import Header from '../Header.svelte'
  import { hub } from '../hub.svelte'
  import { LEVEL, shownOf, startsOf, type Limit } from '../usage'

  let now = $state(Date.now())
  // An older hubd has no /resources.
  let missing = $state(false)
  // Asking says "somebody looks" for 30 s: hubd then measures every 2 s and sends `resources` events.
  async function look() {
    now = Date.now()
    if (document.hidden) return
    try {
      const r = await fetch('/resources')
      missing = r.status === 404
      if (r.ok) hub.resources = (await r.json()) ?? hub.resources
    } catch {
      // hubd down: the frame says so
    }
  }
  $effect(() => {
    untrack(look)
    const t = setInterval(look, 10_000)
    return () => clearInterval(t)
  })

  const res = $derived(hub.resources)
  const gb = (n: number | null) => (n === null ? '–' : `${n.toFixed(1)} GB`)
  const pct = (n: number | null) => (n === null ? '–' : `${Math.round(n)} %`)
</script>

{#snippet limit(name: string, l: Limit | null)}
  <span>{name}</span>
  {#if l}
    <span class="um {LEVEL[l.level]}"><i style="width:{Math.min(l.percent, 100)}%"></i></span><b>{l.percent} %</b><span class="new">{l.resets_at ? `new ${startsOf(l, now)}` : ''}</span>
  {:else}
    <span class="nk">not known</span>
  {/if}
{/snippet}

{#snippet stat(name: string, value: string, unit: string, warn = false)}
  <div><span>{name}</span><b class:warn>{value}</b><span>{unit}</span></div>
{/snippet}

<div class="page">
  <Header>
    {#snippet crumb()}This PC and Claude{/snippet}
    Usage
  </Header>

  <div class="body">
    <div class="top">
      <section class="pn" aria-label="Claude accounts">
        <div class="ph">Claude</div>
        <div class="accs">
          {#each hub.usage as a (a.account)}
            {@const s = shownOf(a, now)}
            <div class="acc" class:old={s.old}>
              <b class="an">{a.account}{#if s.old}<em>{s.age} old</em>{/if}</b>
              {@render limit('5 h', s.five)}
              {@render limit('week', s.week)}
              {#if s.why}<span class="why">{s.why}</span>{/if}
            </div>
          {:else}
            <p class="dim">No account read yet.</p>
          {/each}
        </div>
      </section>
      <section class="pn" aria-label="This PC">
        <div class="ph">This PC</div>
        {#if res}
          {@const pc = res.pc}
          <div class="stats">
            {@render stat('cpu', pct(pc.cpu), pc.cores ? `of ${pc.cores} cores` : '')}
            {@render stat('ram', gb(pc.ram), pc.ram_total ? `of ${Math.round(pc.ram_total)}` : '')}
            {#if pc.heat !== null}{@render stat('heat', `${pc.heat}°`, 'cpu')}{/if}
            {#if pc.fan !== null}{@render stat('fan', `${pc.fan}`, 'rpm')}{/if}
            <!-- Under 10 GB hubd starts nothing by itself (1403). -->
            {#if pc.disk !== null}{@render stat('disk', `${Math.round(pc.disk)} GB`, 'free', pc.disk < 10)}{/if}
            {#if pc.battery !== null}{@render stat('battery', `${pc.battery} %`, pc.plugged === null ? '' : pc.plugged ? 'plugged in' : 'on battery')}{/if}
          </div>
        {/if}
      </section>
    </div>
  </div>
</div>

<style>
  /* Fills the window: the list scrolls inside its pane. A low window scrolls the page instead. */
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; overflow: auto; }
  .body { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 16px; padding: 8px 28px 22px; }
  .top { flex: none; display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 420px), 1fr)); gap: 16px; }
  .accs { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); }
  .acc { display: grid; grid-template-columns: auto minmax(40px, 1fr) auto auto; gap: 6px 10px; align-content: start; align-items: center; padding: 12px 16px; font: 12.5px var(--mono); color: var(--fg2); }
  .an { grid-column: 1 / -1; font: 600 14px var(--sans); color: var(--fg); }
  em { font: 12.5px var(--mono); font-style: normal; color: var(--fg2); margin-left: 10px; }
  .acc b:not(.an) { color: var(--fg); text-align: right; }
  .old b:not(.an), .old .um { opacity: .55; }
  .nk { grid-column: 2 / -1; }
  .why { grid-column: 1 / -1; }
  .stats { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px 16px; padding: 12px 16px; font: 12.5px var(--mono); color: var(--fg2); }
  .stats span { display: block; }
  .stats b { display: block; color: var(--fg); font-size: 16px; }
  .stats b.warn { color: var(--y); }
  .um { height: 8px; border-radius: 4px; background: var(--sel); overflow: hidden; display: block; }
  .um i { display: block; height: 100%; background: var(--x, var(--ac)); }
  .dim { color: var(--fgd); }
  .pad, .accs > p { padding: 12px 16px; margin: 0; }
  @container (max-width: 1100px) { .body { padding: 8px 16px 14px; } }
</style>
