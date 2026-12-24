<script lang="ts">
  // The pictures Anis sent from the phone with a message (1513). A click or Enter shows one large, as in a report. hubd keeps them for 30 days: after that a line says so.
  let { urls = [], small = false }: { urls?: string[]; small?: boolean } = $props()
  const gone = $state<Record<string, boolean>>({})
  let large = $state<number | null>(null)
  const modal = (d: HTMLDialogElement) => d.showModal()
  const own = (e: KeyboardEvent) => (e.key === 'Enter' || e.key === ' ') && e.stopPropagation() // not the page's keys
</script>

{#if urls.length}
  <span class="pics" class:small>
    {#each urls as url, i (url)}
      {#if gone[url]}<span class="gone">Picture {i + 1} is not kept any more</span>
      {:else}<button type="button" title="Open large" onkeydown={own} onclick={() => (large = i)}><img src={url} alt="Picture {i + 1} from the phone" onerror={() => (gone[url] = true)} /></button>{/if}
    {/each}
  </span>
{/if}{#if large !== null}<!-- On one line: the message keeps its white space. -->
  <!-- Modal: Esc closes it by itself, and no key reaches the page behind. -->
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
  <dialog use:modal aria-label="Picture {large + 1}" onclose={() => (large = null)} onclick={(e) => e.currentTarget.close()} onkeydown={(e) => e.stopPropagation()}>
    <img src={urls[large]} alt="Picture {large + 1} from the phone" />
    <p>Picture {large + 1} of {urls.length} · <span class="kb">Esc</span> close</p>
  </dialog>
{/if}

<style>
  .pics { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; white-space: normal; }
  button { padding: 0; border: 0; border-radius: 8px; background: none; line-height: 0; cursor: zoom-in; }
  button:focus-visible { outline: 2px solid var(--ac); outline-offset: 2px; }
  /* The height is fixed before the picture is there, so the chat does not jump. */
  .pics img { height: 200px; max-width: 100%; object-fit: contain; border-radius: 8px; }
  .small { flex: none; align-self: center; margin: 0; }
  .small img { height: 36px; border-radius: 4px; }
  dialog { max-width: 96vw; max-height: 96vh; padding: 10px; border: 1px solid var(--mu); border-radius: 10px; background: var(--dkr); color: var(--fg); cursor: zoom-out; }
  dialog::backdrop { background: color-mix(in srgb, var(--bg) 85%, transparent); }
  dialog img { max-width: calc(96vw - 22px); max-height: calc(96vh - 60px); }
  dialog p { margin: 8px 0 0; font-size: 13px; color: var(--fg2); text-align: center; }
  .gone { color: var(--fg2); font-size: 13px; }
</style>
