<script lang="ts">
  import { tick } from 'svelte'
  import { say } from './keys.svelte'
  import { fmtHours } from './steps'
  import { approveSprint, ownFilled, ownSource, previewApprove, type ApprovePlan, type Close } from './sprints'

  // `a` on a ready sprint review (the screen checks it is ready). Same keys as the close panel: Enter approves, Esc cancels.
  // `report`: the client report's state on a `client:` project (811b), null on the others. Not written asks once more before Enter approves.
  let { project, sprint, report = null, done, cancel }: { project: string; sprint: number; report?: string | null; done: () => void; cancel: () => void } = $props()
  let sure = $state(false)
  let own = $state('')
  let typed = $state(false)
  let filled = false
  let plan = $state<ApprovePlan | null>(null)
  let error = $state('')
  let busy = $state(false)
  let root = $state<HTMLElement>()
  let box = $state<HTMLInputElement>()

  // Empty = none (null), a comma is a decimal point, undefined = not a number.
  const hours = (t: string) => {
    const x = t.trim().replace(',', '.')
    if (x === '') return null
    const n = Number(x)
    return Number.isFinite(n) && n >= 0 ? n : undefined
  }
  // The first answer fills the empty box with the own time of the day files; after that the box is Anis's.
  function fill(c: Close) {
    if (filled) return
    filled = true
    if (!typed) own = ownFilled(c)
  }
  // Each key typed asks again, so the numbers follow the field; an old answer never overwrites a newer one.
  let seq = 0
  async function look() {
    const n = hours(own)
    if (n === undefined) return void (error = 'Hours is a number, or empty for none.')
    const mine = ++seq
    try {
      const p = await previewApprove(project, sprint, n)
      if (mine === seq) (plan = p), (error = p.ready ? '' : `Sprint ${sprint} is not ready: ${p.why}`), fill(p.close)
    } catch (e) {
      if (mine === seq) (plan = null), (error = (e as Error).message)
    }
  }
  $effect(() => {
    void own
    const t = setTimeout(look, 150)
    return () => clearTimeout(t)
  })
  $effect(() => void tick().then(() => (box ?? root)?.focus()))

  async function submit() {
    const n = hours(own)
    if (busy) return
    if (report === 'not written' && !sure) return void (sure = true)
    if (n === undefined) return void (error = 'Hours is a number, or empty for none.')
    busy = true
    try {
      await approveSprint(project, sprint, n)
      say(`Sprint ${sprint} merged, not pushed`)
      done()
    } catch (e) {
      error = (e as Error).message
    } finally {
      busy = false
    }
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
  const h = (n: number | null) => (n == null ? '–' : `${fmtHours(n)} h`)
</script>

<div class="back" role="presentation" onclick={cancel}>
  <!-- svelte-ignore a11y_click_events_have_key_events -->
  <div class="box" role="dialog" aria-modal="true" aria-label="Approve sprint {sprint}" tabindex="-1" bind:this={root} onkeydown={onkey} onclick={(e) => e.stopPropagation()}>
    <h2>Approve sprint {sprint}</h2>
    <div class="sum">
      {#if plan}
        {@const c = plan.close}
        <dl>
          <dt>merges</dt><dd>{plan.branch} into {plan.base}: {plan.commits.length} {plan.commits.length === 1 ? 'commit' : 'commits'}</dd>
          <dt>planned</dt><dd>{h(c.planned)}</dd>
          <dt>actual</dt><dd>{h(c.actual)}</dd>
          <dt>factor</dt><dd>{c.factor} {c.factor_from === 'none' ? '(no closed sprint with hours yet)' : `(${c.factor_sprints} closed ${c.factor_sprints === 1 ? 'sprint' : 'sprints'})`}</dd>
          <dt>no Time:</dt><dd>{c.no_time.length ? `${c.no_time.join(', ')}: counted 0` : 'none'}</dd>
          <dt>moves to {c.next}</dt><dd>{c.moved.length ? c.moved.join(', ') : 'nothing'}</dd>
        </dl>
        {#if plan.commits.length}<pre class="log">{plan.commits.join('\n')}</pre>{/if}
      {:else if !error}
        <p class="dim">…</p>
      {/if}
    </div>
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    {#if report}<p class={sure ? 'err' : 'dim'} role={sure ? 'alert' : undefined}>Client report: {report}{#if sure}. Approve without a report? Enter = yes, Esc = cancel{/if}</p>{/if}
    <p class="dim">Not pushed: push tonight from Push (<span class="mono">P</span>)</p>
    <label class="f">Your hours not in a run <input inputmode="decimal" placeholder="none" bind:this={box} bind:value={own} oninput={() => (typed = true)} /></label>
    {#if plan}<p class="dim src" data-testid="own-source">{ownSource(plan.close, typed)}</p>{/if}
    <div class="bt">
      <button class="yes" type="button" disabled={busy || plan?.ready === false} onclick={submit}>Approve sprint <span class="kb">↵</span></button>
      <button class="no" type="button" onclick={cancel}>Cancel <span class="kb">Esc</span></button>
    </div>
  </div>
</div>

<style>
  .back { position: fixed; inset: 0; background: color-mix(in srgb, var(--bg) 80%, transparent); display: grid; place-items: center; z-index: 20; padding: 16px; }
  .box { background: var(--dkr); border: 2px solid var(--y); border-radius: 12px; padding: 20px 24px; width: min(560px, 100%); max-height: 100%; display: flex; flex-direction: column; gap: 12px; box-shadow: 0 20px 60px rgb(0 0 0 / 0.5); outline: none; }
  h2 { font-size: 20px; margin: 0; flex: none; }
  .sum { min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 10px; }
  p { margin: 0; font-size: 14px; line-height: 1.5; color: var(--fg2); overflow-wrap: anywhere; }
  .err { color: var(--r); flex: none; }
  .dim { color: var(--fgd); }
  .mono { font-family: var(--mono); }
  .log { margin: 0; font: 12px var(--mono); white-space: pre-wrap; overflow-wrap: anywhere; color: var(--fg2); }
  dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 4px 14px; margin: 0; font: 13px var(--mono); }
  dt { color: var(--fg2); }
  dd { margin: 0; overflow-wrap: anywhere; }
  .f { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; font-size: 14px; }
  input { height: 34px; width: 96px; padding: 0 8px; background: var(--dk); border: 1px solid var(--mu); border-radius: 6px; outline: none; }
  input:focus { border-color: var(--ac); }
  .bt { flex: none; display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap; }
  button { height: 38px; padding: 0 16px; border-radius: 8px; font-size: 14px; display: inline-flex; align-items: center; gap: 10px; cursor: pointer; border: 1px solid var(--mu); background: var(--dk); color: var(--fg); }
  button:disabled { opacity: 0.5; cursor: default; }
  .yes { background: var(--y); color: var(--bg); border-color: var(--y); font-weight: 600; }
  .yes .kb { background: var(--bg); color: var(--y); }
</style>
