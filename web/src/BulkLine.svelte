<script lang="ts">
  import { going, stopBulk } from './bulk'
  import { say } from './keys.svelte'
  import { bulks } from './store.svelte'

  // The queue of a project in one line: what runs and what waits, or why it stopped. `name`: say which project (Today).
  let { project, name = false }: { project: string; name?: boolean } = $props()
  const b = $derived(bulks[project])
  const dismiss = async () => say((await stopBulk(project)) ?? 'Dismissed', false)
</script>

{#if b && going(b)}
  <div class="bulk" role="status">{#if name}<a href="#/projects/{encodeURIComponent(project)}">{project}</a>{/if}Bulk: {b.running ?? '–'} · next {b.queue.length ? b.queue.join(' ') : 'none'}</div>
{:else if b?.stopped}
  <div class="bulk stopped" role="status">
    {#if name}<a href="#/projects/{encodeURIComponent(project)}">{project}</a>{/if}<span>Bulk stopped at {b.stopped.step}: {b.stopped.reason}</span>
    <button type="button" onclick={dismiss} aria-label="Dismiss the stop">dismiss <span class="kb">x</span></button>
  </div>
{/if}

<style>
  .bulk { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; padding: 0 28px 8px; font: 12.5px var(--mono); color: var(--fg); overflow-wrap: anywhere; }
  .bulk.stopped { color: var(--y); }
  .bulk a { color: var(--fg2); }
  .bulk button { font: inherit; color: var(--fg2); background: none; border: 1px solid var(--mu); border-radius: 5px; padding: 0 6px; cursor: pointer; }
  @container (max-width: 1060px) { .bulk { padding: 0 16px 6px; } }
</style>
