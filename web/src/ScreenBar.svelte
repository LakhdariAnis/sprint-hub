<script lang="ts">
  import { hub } from './hub.svelte'
  import { screenOff } from './screen'

  const s = $derived(hub.screen)
</script>

{#if s}
  <div class="on" role="alert">
    <span class="dot"></span>
    <span>{s.show === 'whole' ? 'Your phone sees and uses this screen' : 'Your phone uses this PC, on a screen of its own'}{s.step ? `: ${s.project} ${s.step}` : ''}, until {s.until.slice(11, 16)}</span>
    <button type="button" onclick={screenOff}><kbd>S</kbd> turn off</button>
  </div>
{/if}

<style>
  .on { flex: none; display: flex; align-items: center; gap: 10px; padding: 8px 28px; background: color-mix(in srgb, var(--o) 18%, var(--dk)); border-bottom: 1px solid var(--o); color: var(--fg); overflow-wrap: anywhere; }
  .dot { flex: none; width: 9px; height: 9px; border-radius: 50%; background: var(--o); }
  button { margin-left: auto; flex: none; padding: 3px 10px; border: 1px solid var(--o); border-radius: 4px; background: none; color: var(--fg); font: inherit; cursor: pointer; }
  button:hover { background: var(--lt); }
  kbd { font: 700 12.5px var(--mono); color: var(--o); }
</style>
