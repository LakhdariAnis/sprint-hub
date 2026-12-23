<script module lang="ts">
  import { going, lines, stopBulk, type Line } from './bulk'
  import { ask, say } from './keys.svelte'
  import { bulks } from './store.svelte'

  const nameOf = (l: Line) => (l.b.sprint === null ? 'the queue' : `sprint ${l.b.sprint}`)

  // A queue that goes is stopped after a yes; one that stopped is forgotten at once.
  function stopLine(project: string, l: Line, asked = false, hint = '') {
    const run = async () => {
      const why = await stopBulk(project, l.parallel ?? undefined)
      say(why ?? (going(l.b) ? 'Queue stopped' : 'Dismissed'), !!why)
    }
    if (!going(l.b) || asked) return void run()
    const next = l.b.queue.length
    ask({
      title: `Stop the queue of ${project}${l.parallel === null ? '' : `, sprint ${l.parallel}`}?`,
      text: `${l.b.running ? `${l.b.running} goes on.` : 'Nothing is running.'} ${next ? `${next} queued ${next === 1 ? 'step' : 'steps'} (${l.b.queue.join(' ')}) will not start.` : 'Nothing else is queued.'}${hint && ` ${hint}`}`,
      yes: 'Stop the queue',
      run,
    })
  }

  // Now's card of a parallel sprint (1205): that sprint's own queue.
  export function stopSprint(project: string, sprint: number) {
    const line = lines(bulks[project]).find((l) => l.parallel === sprint)
    if (line) stopLine(project, line)
    else say(`sprint ${sprint} has no queue`)
  }

  // `x`: the only queue of the project, or a pick between them. `hint`: said under the question (`B`, 1204).
  export function stopQueue(project: string, hint = '') {
    const all = lines(bulks[project])
    if (all.length === 1) stopLine(project, all[0], false, hint)
    if (all.length < 2) return
    const names = all.map(nameOf)
    ask({
      title: `Stop which queue of ${project}?`,
      text: 'A running step goes on; the steps queued after it will not start. The other queue is not touched.' + (hint && ` ${hint}`),
      yes: names[0],
      choices: names,
      run: (choice) => stopLine(project, all[names.indexOf(choice!)], true),
    })
  }
</script>

<script lang="ts">
  // Each queue of a project in one line: what runs and what waits, or why it stopped. `name`: say which project (Today).
  let { project, name = false }: { project: string; name?: boolean } = $props()
  const all = $derived(lines(bulks[project]))
  const many = $derived(all.length > 1)
</script>

{#each all as l (l.parallel)}
  {@const label = (l.parallel !== null || many) && l.b.sprint !== null ? `Bulk sprint ${l.b.sprint}` : 'Bulk'}
  <div class="bulk" class:stopped={!going(l.b)} role="status">
    {#if name}<a href="#/projects/{encodeURIComponent(project)}">{project}</a>{/if}
    {#if going(l.b) && l.b.waiting && !l.b.running}
      {@const rest = l.b.queue.filter((s) => s !== l.b.waiting!.step)}
      <span class="wait"><span aria-hidden="true">◌</span> {label}: {l.b.waiting.step} {l.b.waiting.reason}{rest.length ? ` · then ${rest.join(' ')}` : ''}</span>
      <button type="button" onclick={() => stopLine(project, l)} aria-label="Stop {label}">stop <span class="kb">x</span></button>
    {:else if going(l.b)}
      <span>{label}: {l.b.running ?? '–'} · next {l.b.queue.length ? l.b.queue.join(' ') : 'none'}</span>
      <button type="button" onclick={() => stopLine(project, l)} aria-label="Stop {label}">stop <span class="kb">x</span></button>
    {:else}
      <span>{label} stopped at {l.b.stopped!.step}: {l.b.stopped!.reason}</span>
      <button type="button" onclick={() => stopLine(project, l)} aria-label="Dismiss the stop">dismiss <span class="kb">x</span></button>
    {/if}
  </div>
{/each}

<style>
  .bulk { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 2px 12px; padding: 0 28px 8px; font: 12.5px var(--mono); color: var(--fg); overflow-wrap: anywhere; }
  .bulk.stopped { color: var(--y); }
  .bulk a { color: var(--fg2); }
  .wait { color: var(--m); border: 1px dashed var(--m); border-radius: 6px; padding: 1px 8px; }
  .bulk span { min-width: 0; }
  .bulk button { font: inherit; color: var(--fg2); background: none; border: 1px solid var(--mu); border-radius: 5px; padding: 0 6px; cursor: pointer; }
  @container (max-width: 1060px) { .bulk { padding: 0 16px 6px; } }
</style>
