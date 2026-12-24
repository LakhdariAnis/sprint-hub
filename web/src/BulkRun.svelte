<script lang="ts">
  import { tick, untrack } from 'svelte'
  import { say } from './keys.svelte'
  import { going, lines, loadSizes, plan, queueBulk, sprintsWithTodo, startable, type Size } from './bulk'
  import { bulks } from './store.svelte'
  import type { Step } from './steps'

  // `B` on a `review: sprint` project: how many of the next steps to run with nobody there.
  let { project, steps, parallel, done, cancel }: { project: string; steps: Step[]; parallel: number[]; done: () => void; cancel: () => void } = $props()
  // With a queue going only the sprints that can run beside it are offered. The queues as they were when the panel
  // opened: our own start must not change it under the eyes (hubd refuses what is out of date).
  const at = untrack(() => bulks[project])
  const running = lines(at).filter((l) => going(l.b))
  const sprints = $derived(running.length ? startable(at, steps, parallel) : sprintsWithTodo(steps))
  const oldest = $derived(sprintsWithTodo(steps).find((n) => !parallel.includes(n)))
  let picked = $state<number | null>(null) // null = the oldest sprint that is not parallel, else the lowest offered
  const sprint = $derived(picked ?? sprints.find((n) => !parallel.includes(n)) ?? sprints[0])
  const p = $derived(plan(steps, sprint))
  const max = $derived(p.run.length)
  let text = $state<string | null>(null) // null = not typed yet: every step up to the end
  const count = $derived.by(() => {
    const n = text === null ? max : Number(text.trim())
    return Number.isInteger(n) && n >= 1 && n <= max ? n : null
  })
  let sizes = $state<Record<string, Size>>({})
  void untrack(() => loadSizes(project)).then((s) => (sizes = s))
  let error = $state('')
  let busy = $state(false)
  let root = $state<HTMLElement>()
  let box = $state<HTMLInputElement>()
  // Read outside the promise, so the field takes the focus when it shows up (the steps load after the panel opens).
  $effect(() => {
    const at = box ?? root
    void tick().then(() => at?.focus())
  })

  async function submit() {
    if (busy || count === null) return void (max && (error = `A number from 1 to ${max}.`))
    busy = true
    const why = await queueBulk(project, count, sprint)
    busy = false
    if (why) return void (error = why)
    say(`Bulk run: ${count} ${count === 1 ? 'step' : 'steps'} of ${project} queued`)
    done()
  }
  // Every key stays in the panel (j, k, ? would act on the screen behind it), except Ctrl+K.
  function onkey(e: KeyboardEvent) {
    if (e.isComposing) return
    if (e.key === 'Escape') cancel()
    else if (e.key === 'Enter') submit()
    else if (e.ctrlKey && e.key.toLowerCase() === 'k') return
    e.stopPropagation()
    if (e.key === 'Escape' || e.key === 'Enter') e.preventDefault()
  }
</script>

<div class="back" role="presentation" onclick={cancel}>
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <div class="box" role="dialog" aria-modal="true" aria-label="Bulk run" tabindex="-1" bind:this={root} onkeydown={onkey} onclick={(e) => e.stopPropagation()}>
    <h2>Bulk run</h2>
    <div class="sum">
      {#if running.length}<p>{running.map((l) => `Sprint ${l.b.sprint}`).join(' and ')} {running.length === 1 ? 'has a queue' : 'have queues'} going: this starts another beside it, in sprint {sprint}'s own folder. <span class="kb">x</span> on the page stops one.</p>{/if}
      {#if max === 0}
        <p class="why">{p.ender ? `Nothing to queue: ${p.ender.step.step} ${p.ender.blocked ? p.ender.reason : `needs you first (${p.ender.reason})`}.` : 'No todo step in a sprint.'}</p>
      {:else}
        <p class="dim">Runs with nobody there, one after the other; each merges into its sprint branch.</p>
        <ol aria-label="Steps it will run">
          {#each p.run.slice(0, count ?? max) as s (s.step)}{@const z = sizes[s.step]}<li><span class="id">{s.step}</span> {s.title}{#if z} <span class="size">{z.size} · {z.gb} GB</span>{#if z.note} <span class="note">{z.note}</span>{/if}{/if}</li>{/each}
        </ol>
        {#if p.ender && (count ?? max) === max}
          <p class="end"><span class="id">{p.ender.step.step}</span> ends the list: {#if !p.ender.blocked}<span class="need">needs you</span> {/if}{p.ender.reason}</p>
        {:else if (count ?? max) < max}
          <p class="dim">{max - (count ?? max)} more could run before the list ends.</p>
        {:else}
          <p class="dim">The sprint has no other step: that is the whole list.</p>
        {/if}
      {/if}
    </div>
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    {#if sprints.length > 1}
      <label class="f">Sprint <select aria-label="Which sprint" value={sprint} onchange={(e) => ((picked = Number(e.currentTarget.value)), (text = null), (error = ''))}>{#each sprints as n}<option value={n}>{n}{n === oldest ? ' (oldest open)' : parallel.includes(n) ? ' (parallel)' : ''}</option>{/each}</select></label>
    {:else if running.length || parallel.includes(sprint)}
      <p class="f">Sprint {sprint}{parallel.includes(sprint) ? ' (parallel)' : ''}</p>
    {/if}
    {#if parallel.includes(sprint)}
      <p class="dim">Parallel: it starts from the base branch and does not hold the other sprints' work.</p>
    {:else if oldest !== undefined && sprint !== oldest}
      <p class="dim">Sprint {oldest} is not done: sprint {sprint} starts on top of its work, so approving them in order does not conflict.</p>
    {/if}
    {#if max}
      <label class="f">Steps <input inputmode="numeric" aria-label="How many steps" bind:this={box} value={text ?? String(max)} oninput={(e) => ((text = e.currentTarget.value), (error = ''))} /> <span class="dim">of {max}</span></label>
    {/if}
    <div class="bt">
      {#if max}<button class="yes" type="button" disabled={busy || count === null} onclick={submit}>Queue {count ?? '…'} {count === 1 ? 'step' : 'steps'} <span class="kb">↵</span></button>{/if}
      <button class="no" type="button" onclick={cancel}>{max ? 'Cancel' : 'Back'} <span class="kb">Esc</span></button>
    </div>
  </div>
</div>

<style>
  .back { position: fixed; inset: 0; background: color-mix(in srgb, var(--bg) 80%, transparent); display: grid; place-items: center; z-index: 20; padding: 16px; }
  .box { background: var(--dkr); border: 2px solid var(--y); border-radius: 12px; padding: 20px 24px; width: min(520px, 100%); max-height: 100%; display: flex; flex-direction: column; gap: 12px; box-shadow: 0 20px 60px rgb(0 0 0 / 0.5); outline: none; }
  h2 { font-size: 20px; margin: 0; flex: none; }
  .sum { min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; }
  p { margin: 0; font-size: 14px; line-height: 1.5; color: var(--fg2); overflow-wrap: anywhere; }
  .err { color: var(--r); flex: none; }
  .dim { color: var(--fgd); }
  .end { color: var(--fg); }
  .id { font: 12.5px var(--mono); color: var(--fg2); }
  .size { font: 11.5px var(--mono); color: var(--fg2); white-space: nowrap; margin-left: 6px; }
  .note { font: 11.5px var(--mono); color: var(--m); border: 1px dashed var(--m); border-radius: 4px; padding: 0 6px; white-space: nowrap; }
  .need { font: 11.5px var(--mono); color: var(--y); border: 1px solid var(--y); border-radius: 4px; padding: 0 6px; margin: 0 4px; white-space: nowrap; }
  ol { margin: 0; padding: 0; list-style: none; display: flex; flex-direction: column; gap: 4px; font-size: 14px; overflow-wrap: anywhere; }
  .f { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; font-size: 14px; }
  input { height: 34px; width: 72px; padding: 0 8px; background: var(--dk); border: 1px solid var(--mu); border-radius: 6px; outline: none; }
  select { height: 34px; padding: 0 8px; background: var(--dk); border: 1px solid var(--mu); border-radius: 6px; color: var(--fg); }
  input:focus { border-color: var(--ac); }
  .bt { flex: none; display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap; }
  button { height: 38px; padding: 0 16px; border-radius: 8px; font-size: 14px; display: inline-flex; align-items: center; gap: 10px; cursor: pointer; border: 1px solid var(--mu); background: var(--dk); color: var(--fg); }
  button:disabled { opacity: 0.5; cursor: default; }
  .yes { background: var(--y); color: var(--bg); border-color: var(--y); font-weight: 600; }
  .yes .kb { background: var(--bg); color: var(--y); }
</style>
