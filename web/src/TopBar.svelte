<script lang="ts">
  import { hub } from './hub.svelte'
  import { LEVEL, shownOf, startsOf, wordsOf, type Limit } from './usage'

  let now = $state(Date.now())
  $effect(() => {
    const t = setInterval(() => (now = Date.now()), 30_000)
    return () => clearInterval(t)
  })
</script>

{#snippet limit(name: string, l: Limit | null)}
  <span class="lim">{name}</span>
  {#if l}
    <span class="um {LEVEL[l.level]}"><i style="width:{Math.min(l.percent, 100)}%"></i></span><b class={LEVEL[l.level]}>{l.percent}%</b>
    {#if l.resets_at}<span class="new">new {startsOf(l, now)}</span>{/if}
  {:else}
    <span>not known</span>
  {/if}
{/snippet}

<header class="ub">
  <span class="dot" class:x-g={hub.live} class:x-r={hub.live === false}></span>
  <span class:up={hub.live}>{hub.live === null ? 'checking hubd…' : hub.live ? 'hubd live' : 'hubd down'}{hub.demo ? ' · demo' : ''}</span>
  <!-- One group per account and per thing: a group that does not fit wraps to the hidden second line, so the last groups drop whole. -->
  <span class="slot">
    <!-- Only those in use: more do not fit. The Usage page has them all. -->
    {#each hub.usage.filter((a) => a.used !== false) as a (a.account)}
      {@const s = shownOf(a, now)}
      <span class="g acc" class:old={s.old} title={wordsOf(a, now)}>
        <span class="cap">{a.account}</span>
        {#if s.five || s.week}
          {@render limit('5h', s.five)}
          {@render limit('week', s.week)}
          {#if s.old}<span class="age">{s.age} old</span>{:else if !(s.five && s.week)}<span class="why part">({s.why})</span>{/if}
        {:else}
          <span>not known<span class="why">: {s.why}</span></span>
        {/if}
      </span>
    {/each}
  </span>
</header>

<style>
  .ub {
    height: 30px; flex: none; display: flex; align-items: center; gap: 8px; padding: 0 20px;
    background: var(--dk); border-bottom: 1px solid var(--sel); font: 11.5px var(--mono);
    color: var(--fg2); white-space: nowrap; container-type: inline-size;
  }
  /* Narrow windows drop the last groups whole instead of cutting a number at the edge. */
  .slot { margin-left: auto; display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 0 8px; min-width: 0; height: 29px; overflow: hidden; }
  .g { height: 29px; display: flex; align-items: center; gap: 8px; }
  .g + .g::before { content: "|"; color: var(--mu); }
  .cap { letter-spacing: .08em; }
  b { color: var(--fg); font-weight: 700; }
  .um { width: 64px; height: 6px; border-radius: 3px; background: var(--sel); overflow: hidden; }
  .um i { display: block; height: 100%; border-radius: 3px; background: var(--x); }
  b.x-y, b.x-r { color: var(--x); }
  .old b, .old .um { opacity: .55; }
  .acc .cap { color: var(--fg); }
  .lim ~ .lim { margin-left: 4px; }
  /* No account may wrap to the hidden line: what matters least goes first, the percentages stay. All of it is in the tooltip. */
  @container (max-width: 1270px) { .um { display: none; } }
  @container (max-width: 1620px) { .slot:has(.acc:nth-child(3)) .um { display: none; } }
  @container (max-width: 1240px) { .slot:has(.acc:nth-child(3)) :is(.new, .why, .age) { display: none; } }
  @container (max-width: 1000px) { .new, .part, .acc:has(.why) ~ .acc .why { display: none; } }
  @container (max-width: 690px) { .up, .why, .age { display: none; } }
  @container (max-width: 560px) { .slot:has(.acc:nth-child(3)) .lim { display: none; } }
  @container (max-width: 480px) { .lim { display: none; } }
</style>
