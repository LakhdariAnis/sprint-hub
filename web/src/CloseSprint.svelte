<script lang="ts">
  import { tick } from 'svelte'
  import { say } from './keys.svelte'
  import { fmtHours } from './steps'
  import { closeSprint, ownFilled, ownSource, previewClose, type Close } from './sprints'

  // `c` is taken on Project, so this opens from the palette. `status` is the sprint's row in the project's sprint table.
  let { project, sprint, status, done, cancel }: { project: string; sprint: number | null; status: string | undefined; done: () => void; cancel: () => void } = $props()
  const why = $derived(
    sprint === null ? 'These steps are in no sprint: only a sprint with a row in sprint/README.md closes.'
      : status === 'closed' ? `Sprint ${sprint} is already closed.`
      : status !== 'current' ? `Sprint ${sprint} is ${status ?? 'not in the sprint table'}, not current: only the current sprint closes.`
      : null,
  )
  let own = $state('')
  let typed = $state(false)
  let filled = false
  let plan = $state<Close | null>(null)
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
    if (sprint === null || why) return
    if (n === undefined) return void (error = 'Hours is a number, or empty for none.')
    const mine = ++seq
    try {
      const p = await previewClose(project, sprint, n)
      if (mine === seq) (plan = p), (error = ''), fill(p)
    } catch (e) {
      if (mine === seq) (plan = null), (error = (e as Error).message)
    }
  }
  $effect(() => {
    void [own, why] // `why` too: the sprint table may load after the panel opened
    const t = setTimeout(look, 150)
    return () => clearTimeout(t)
  })
  // Read outside the promise, so the field takes the focus when it shows up (the sprint table loads after the panel opens).
  $effect(() => {
    const at = box ?? root
    void tick().then(() => at?.focus())
  })

  async function submit() {
    const n = hours(own)
    if (why || busy || sprint === null) return
    if (n === undefined) return void (error = 'Hours is a number, or empty for none.')
    busy = true
    try {
      const c = await closeSprint(project, sprint, n)
      say(`Sprint ${sprint} closed: ${fmtHours(c.actual)} h of ${c.planned == null ? '–' : fmtHours(c.planned)} h planned`)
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
  <div class="box" role="dialog" aria-modal="true" aria-label={sprint === null ? 'Close sprint' : `Close sprint ${sprint}`} tabindex="-1" bind:this={root} onkeydown={onkey} onclick={(e) => e.stopPropagation()}>
    <h2>{sprint === null ? 'Close sprint' : `Close sprint ${sprint}`}</h2>
    <div class="sum">
      {#if why}
        <p class="why">{why}</p>
      {:else if plan}
        <dl>
          <dt>planned</dt><dd>{h(plan.planned)}</dd>
          <dt>actual</dt><dd>{h(plan.actual)}</dd>
          <dt>factor</dt><dd>{plan.factor} {plan.factor_from === 'none' ? '(no closed sprint with hours yet)' : `(${plan.factor_sprints} closed ${plan.factor_sprints === 1 ? 'sprint' : 'sprints'})`}</dd>
          <dt>no Time:</dt><dd>{plan.no_time.length ? `${plan.no_time.join(', ')}: counted 0` : 'none'}</dd>
          <dt>moves to {plan.next}</dt><dd>{plan.moved.length ? plan.moved.join(', ') : 'nothing'}</dd>
        </dl>
      {:else if !error}
        <p class="dim">…</p>
      {/if}
    </div>
    {#if error}<p class="err" role="alert">{error}</p>{/if}
    {#if !why}
      <label class="f">Your hours not in a run <input inputmode="decimal" placeholder="none" bind:this={box} bind:value={own} oninput={() => (typed = true)} /></label>
    {#if plan}<p class="dim src" data-testid="own-source">{ownSource(plan, typed)}</p>{/if}
    {/if}
    <div class="bt">
      {#if !why}<button class="yes" type="button" disabled={busy} onclick={submit}>Close sprint <span class="kb">↵</span></button>{/if}
      <button class="no" type="button" onclick={cancel}>{why ? 'Back' : 'Cancel'} <span class="kb">Esc</span></button>
    </div>
  </div>
</div>

<style>
  .back { position: fixed; inset: 0; background: color-mix(in srgb, var(--bg) 80%, transparent); display: grid; place-items: center; z-index: 20; padding: 16px; }
  .box { background: var(--dkr); border: 2px solid var(--y); border-radius: 12px; padding: 20px 24px; width: min(520px, 100%); max-height: 100%; display: flex; flex-direction: column; gap: 12px; box-shadow: 0 20px 60px rgb(0 0 0 / 0.5); outline: none; }
  h2 { font-size: 20px; margin: 0; flex: none; }
  .sum { min-height: 0; overflow-y: auto; }
  p { margin: 0; font-size: 14px; line-height: 1.5; color: var(--fg2); overflow-wrap: anywhere; }
  .err { color: var(--r); flex: none; }
  .dim { color: var(--fgd); }
  dl { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 4px 14px; margin: 0; font: 13px var(--mono); }
  dt { color: var(--fg2); }
  dd { margin: 0; overflow-wrap: anywhere; }
  .f { flex: none; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; font-size: 14px; }
  input { height: 34px; width: 96px; padding: 0 8px; background: var(--dk); border: 1px solid var(--mu); border-radius: 6px; outline: none; }
  input:focus { border-color: var(--ac); }
  .bt { flex: none; display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap; }
  button { height: 38px; padding: 0 16px; border-radius: 8px; font-size: 14px; display: inline-flex; align-items: center; gap: 10px; cursor: pointer; border: 1px solid var(--mu); background: var(--dk); color: var(--fg); }
  .yes { background: var(--y); color: var(--bg); border-color: var(--y); font-weight: 600; }
  .yes .kb { background: var(--bg); color: var(--y); }
</style>
