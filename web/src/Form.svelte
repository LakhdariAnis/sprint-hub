<script lang="ts">
  import { keys } from './keys.svelte'

  let values = $state<Record<string, string>>({})
  $effect.pre(() => {
    if (keys.form) values = Object.fromEntries(keys.form.fields.map((f) => [f.name, f.value]))
  })
  const close = () => (keys.form = null)
  function submit(e: Event) {
    e.preventDefault()
    const f = keys.form
    close()
    f?.run($state.snapshot(values))
  }
  const focus = (n: HTMLElement) => n.focus()
</script>

{#if keys.form}
  <div class="back" role="presentation" onclick={close}>
    <!-- svelte-ignore a11y_click_events_have_key_events -->
    <div role="dialog" aria-modal="true" aria-label={keys.form.title} tabindex="-1" onclick={(e) => e.stopPropagation()} onkeydown={(e) => e.key === 'Escape' && close()}>
    <form onsubmit={submit}>
      <h2>{keys.form.title}</h2>
      <p>{keys.form.text}</p>
      {#each keys.form.fields as f, i (f.name)}
        <label>{f.label}
          {#if f.options}
            <select bind:value={values[f.name]} onkeydown={(e) => e.key === 'Enter' && (e.preventDefault(), e.currentTarget.form?.requestSubmit())}>{#each f.options as [v, t] (v)}<option value={v}>{t}</option>{/each}</select>
          {:else if i === 0}
            <input use:focus bind:value={values[f.name]} />
          {:else}
            <input bind:value={values[f.name]} />
          {/if}
        </label>
      {/each}
      <div class="bt">
        <button class="yes" type="submit">{keys.form.yes} <span class="kb">↵</span></button>
        <button type="button" onclick={close}>Cancel <span class="kb">Esc</span></button>
      </div>
    </form>
    </div>
  </div>
{/if}

<style>
  .back { position: fixed; inset: 0; background: color-mix(in srgb, var(--bg) 80%, transparent); display: grid; place-items: center; z-index: 20; padding: 16px; }
  [role='dialog'] { width: min(520px, 100%); }
  form { background: var(--dkr); border: 2px solid var(--y); border-radius: 12px; padding: 28px 32px; box-shadow: 0 20px 60px rgb(0 0 0 / 0.5); display: flex; flex-direction: column; gap: 14px; }
  h2 { font-size: 22px; margin: 0; }
  p { margin: 0; font-size: 15px; line-height: 1.5; color: var(--fg2); overflow-wrap: anywhere; }
  label { display: flex; flex-direction: column; gap: 4px; font-size: 13px; color: var(--fg2); }
  input, select { font: inherit; font-size: 15px; color: var(--fg); background: var(--dk); border: 1px solid var(--mu); border-radius: 8px; padding: 8px 10px; }
  input:focus, select:focus { outline: 2px solid var(--ac); }
  .bt { display: flex; gap: 12px; justify-content: flex-end; flex-wrap: wrap; margin-top: 6px; }
  button { height: 42px; padding: 0 18px; border-radius: 8px; font-size: 15px; display: inline-flex; align-items: center; gap: 10px; cursor: pointer; border: 1px solid var(--mu); background: var(--dk); color: var(--fg); }
  .yes { background: var(--y); color: var(--bg); border-color: var(--y); font-weight: 600; }
  .yes .kb { background: var(--bg); color: var(--y); }
</style>
