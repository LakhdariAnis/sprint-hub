<script lang="ts">
  // The files Claude made for Anis, under a report and at the end of a chat (1608). A click opens one in a new tab, or downloads it.
  import { filesOf, sizeText, type Made } from './files'

  // `base`: the step's or the chat's address. `n`: another number reads the list again.
  let { base, n = 0 }: { base: string; n?: number } = $props()
  let files = $state<Made[]>([])
  let shown = ''
  $effect(() => {
    const b = base
    void n
    if (b !== shown) ((shown = b), (files = [])) // another step: not the last one's files
    filesOf(b).then((f) => b === shown && (files = f))
  })
</script>

{#if files.length}
  <section aria-label="Files to send">
    <h3>Files to send</h3>
    <ul>
      {#each files as f (f.name)}
        <li>
          <a href="{base}/files/{encodeURIComponent(f.name)}" target="_blank" rel="noopener">{f.name}</a>
          <span>{sizeText(f.size)}{#if f.why}<b>, {f.why}</b>{/if}</span>
        </li>
      {/each}
    </ul>
  </section>
{/if}

<style>
  section { margin: 14px 0; max-width: 760px; }
  h3 { margin: 0 0 6px; font-size: 14px; color: var(--fg2); }
  ul { margin: 0; padding: 0 12px; list-style: none; border: 1px solid var(--sel); border-radius: 8px; }
  li { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 2px 14px; padding: 8px 0; }
  li + li { border-top: 1px solid var(--sel); }
  a { overflow-wrap: anywhere; color: var(--ac); }
  a:focus-visible { outline: 2px solid var(--ac); outline-offset: 2px; }
  span { font-size: 13px; color: var(--fg2); }
  b { font-weight: 400; color: var(--y); }
</style>
