<script lang="ts">
  import type { Step } from './steps'

  // The approve confirm with the own-hours field (Review, Step). Empty hours = not recorded; it never stops the merge.
  let { step, base, busy, own = $bindable(''), onyes, oncancel }: { step: Step; base: string; busy: boolean; own: string; onyes: () => void; oncancel: () => void } = $props()
  let box = $state<HTMLInputElement>()
  $effect(() => box?.focus())
</script>

<span>{#if step.branch}Merge <span class="mono">{step.branch}</span> into <span class="mono">{base}</span>?{:else}Approve? Nothing to merge.{/if}</span>
<label class="own">Your hours, not overlapping a run
  <input bind:this={box} bind:value={own} inputmode="decimal" placeholder="empty = not recorded" onkeydown={(e) => {
    if (e.key === 'Escape') oncancel()
    // No number has these letters: `a` then `a` or `y` still merges with the cursor here.
    else if (['Enter', 'a', 'y'].includes(e.key) && !busy) (e.preventDefault(), onyes())
  }} />
</label>
<button class="btn" type="button" disabled={busy} onclick={onyes}>Yes, approve <span class="kb">y</span></button>
<button class="btn ghost" type="button" disabled={busy} onclick={oncancel}>Cancel <span class="kb">Esc</span></button>

<style>
  .own { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; font-size: 13px; color: var(--fg2); }
  .own input { flex: none; width: 170px; height: 34px; padding: 0 10px; border: 1px solid var(--mu); border-radius: 7px; background: var(--bg); }
  .btn { height: 34px; padding: 0 14px; display: inline-flex; align-items: center; gap: 8px; border-radius: 7px; border: 1px solid var(--g); background: var(--g); color: var(--bg); font-weight: 600; cursor: pointer; }
  .btn .kb { background: color-mix(in srgb, var(--bg) 25%, transparent); color: var(--bg); }
  .btn.ghost { background: transparent; color: var(--fg); border-color: var(--mu); font-weight: 400; }
  .btn:disabled { opacity: 0.6; cursor: default; }
</style>
