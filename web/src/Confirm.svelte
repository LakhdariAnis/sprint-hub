<script lang="ts">
  import { answer, keys } from './keys.svelte'
  const shown = (n: HTMLElement, on: boolean) => {
    const look = (on: boolean) => on && n.scrollIntoView({ block: 'nearest' })
    look(on)
    return { update: look }
  }
</script>

{#if keys.confirm}
  <div class="back" role="presentation" onclick={() => answer(false)}>
    <!-- svelte-ignore a11y_click_events_have_key_events -->
    <div class="box" role="alertdialog" aria-modal="true" aria-label={keys.confirm.title} tabindex="-1" onclick={(e) => e.stopPropagation()}>
      <h2>{keys.confirm.title}</h2>
      <p>{keys.confirm.text}</p>
      {#if keys.confirm.hints}
        <div class="list" role="listbox" aria-label={keys.confirm.title}>
          {#each keys.confirm.choices ?? [] as c, i (c)}
            <button class:on={i === keys.confirm.at} role="option" aria-selected={i === keys.confirm.at} type="button" use:shown={i === keys.confirm.at} onclick={() => answer(true, c)}>
              <span class="kb">{i < 9 ? i + 1 : ''}</span><span class="c">{c}</span><span class="h">{keys.confirm.hints[i]}</span>
            </button>
          {/each}
        </div>
      {/if}
      <div class="bt">
        {#if !keys.confirm.hints}{#each keys.confirm.choices ?? [] as c, i (c)}<button class:yes={c === keys.confirm.yes} type="button" onclick={() => answer(true, c)}>{c} <span class="kb">{i + 1}</span></button>{/each}{/if}
        {#if !keys.confirm.choices}<button class="yes" type="button" onclick={() => answer(true)}>{keys.confirm.yes} <span class="kb">y</span></button>{/if}
        <button class="no" type="button" onclick={() => answer(false)}>Cancel <span class="kb">n</span></button>
      </div>
    </div>
  </div>
{/if}

<style>
  .back { position: fixed; inset: 0; background: color-mix(in srgb, var(--bg) 80%, transparent); display: grid; place-items: center; z-index: 20; padding: 16px; }
  .box { background: var(--dkr); border: 2px solid var(--y); border-radius: 12px; padding: 28px 32px; width: min(520px, 100%); box-shadow: 0 20px 60px rgb(0 0 0 / 0.5); }
  h2 { font-size: 22px; margin: 0 0 12px; }
  p { margin: 0 0 24px; font-size: 15px; line-height: 1.5; color: var(--fg2); overflow-wrap: anywhere; }
  .bt { display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap; }
  button { height: 42px; padding: 0 18px; border-radius: 8px; font-size: 15px; display: inline-flex; align-items: center; gap: 10px; cursor: pointer; border: 1px solid var(--mu); background: var(--dk); color: var(--fg); }
  .list { display: flex; flex-direction: column; gap: 4px; max-height: 45vh; overflow: auto; margin: 0 0 18px; }
  .list button { flex: none; height: auto; min-height: 38px; padding: 6px 12px; background: none; border-color: transparent; text-align: left; }
  .list .on { background: var(--sel); border-color: var(--ac); }
  .c { overflow-wrap: anywhere; }
  .h { margin-left: auto; font: 12px var(--mono); color: var(--fg2); text-align: right; }
  .yes { background: var(--y); color: var(--bg); border-color: var(--y); font-weight: 600; }
  .yes .kb { background: var(--bg); color: var(--y); }
</style>
