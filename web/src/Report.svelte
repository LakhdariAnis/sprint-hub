<script lang="ts">
  // The report of a step or a chat: its markdown with its pictures and videos (1106; the Review page, 1107, and a chat, 1705, use it too).
  import Files from './Files.svelte'
  import Markdown from './Markdown.svelte'
  import { splitNeeds } from './review'
  import { reportOf, reportsSeen, type StepReport } from './report.svelte'

  // `chat`: the page has no title of its own for it, and shows the files itself.
  let { base, chat = false }: { base: string; chat?: boolean } = $props()

  let report = $state<StepReport | string | null>(null) // a string: why there is none
  let shown = ''
  $effect(() => {
    const k = base
    void reportsSeen.n
    // Another one: never show the last one's report while this one loads.
    if (k !== shown) ((shown = k), (report = null), (large = null), (broken = {}))
    reportOf(k).then((r) => k === shown && (report = r))
  })

  // `at` in the address: a rerun writes the same names again.
  const url = (name: string) => `${base}/media/${encodeURIComponent(name)}?at=${encodeURIComponent((typeof report === 'object' && report?.at) || '')}`
  let broken = $state<Record<string, boolean>>({})
  // Why a file is not shown; only a file hubd listed is ever asked for.
  const whyNot = (name: string) => {
    const m = typeof report === 'object' ? report?.media.find((x) => x.name === name) : undefined
    return !m ? 'missing from the report folder' : m.note ?? (broken[url(name)] ? 'cannot be loaded' : null)
  }

  let large = $state<{ src: string; cap: string } | null>(null)
  const modal = (d: HTMLDialogElement) => d.showModal()
  // The video's own keys (seek, play) are not the app's: ← is Esc there.
  const own = (e: KeyboardEvent) => (e.key === ' ' || e.key === 'Enter' || e.key.startsWith('Arrow')) && e.stopPropagation()
</script>

{#snippet media(b: { name: string; cap: string; video: boolean })}
  {@const why = whyNot(b.name)}
  {#if why}
    <p class="gone">{b.name}: {why}.</p>
  {:else}
    <figure>
      {#if b.video}
        <!-- svelte-ignore a11y_media_has_caption, a11y_no_noninteractive_element_interactions -->
        <video class="box" src={url(b.name)} controls preload="metadata" playsinline aria-label={b.cap || b.name} onkeydown={own} onerror={() => (broken[url(b.name)] = true)}></video>
      {:else}
        <button class="box" type="button" title="Open large" onclick={() => (large = { src: url(b.name), cap: b.cap || b.name })}><img src={url(b.name)} alt={b.cap || b.name} onerror={() => (broken[url(b.name)] = true)} /></button>
      {/if}
      {#if b.cap}<figcaption>{b.cap}</figcaption>{/if}
    </figure>
  {/if}
{/snippet}

{#if report === null}
  <p class="gone">Loading the report…</p>
{:else if typeof report === 'string'}
  <p class="gone">{report}</p>
{:else}
  {#if report.source !== 'report'}<p class="gone">No report in the vault: this is from {report.source === 'PROGRESS' ? 'sprint/PROGRESS.md' : 'sprint/reports'}.</p>{/if}
  {@const part = splitNeeds(report.text)}
  <Markdown text={part.before} skipTitle={!chat} {media} />
  {#if part.needs}
    <div class:asks={part.has}><Markdown text={part.needs} {media} /></div>
    <Markdown text={part.after} {media} />
  {/if}
{/if}
{#if !chat}<Files {base} n={reportsSeen.n} />{/if}

{#if large}
  <!-- Modal: Esc closes it by itself, and no key reaches the page behind. -->
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
  <dialog use:modal aria-label={large.cap} onclose={() => (large = null)} onclick={(e) => e.currentTarget.close()} onkeydown={(e) => e.stopPropagation()}>
    <img src={large.src} alt={large.cap} />
    <p>{large.cap} · <span class="kb">Esc</span> close</p>
  </dialog>
{/if}

<style>
  /* `Needs from you` with something in it: a yellow bar, the sidebar badge's colour. */
  .asks { margin: 10px 0 14px; padding: 2px 14px; border-left: 3px solid var(--y); border-radius: 0 6px 6px 0; background: color-mix(in srgb, var(--y) 10%, transparent); }
  .gone { margin: 0 0 10px; color: var(--fgd); }
  figure { margin: 6px 0 14px; max-width: 760px; }
  /* A fixed shape: the space is there before the file is, so the text does not jump. */
  .box { display: block; width: 100%; aspect-ratio: 16 / 10; background: var(--dkr); border: 1px solid var(--sel); border-radius: 8px; padding: 0; overflow: hidden; }
  button.box { cursor: zoom-in; }
  .box:focus-visible { outline: 2px solid var(--ac); outline-offset: 2px; }
  img { display: block; width: 100%; height: 100%; object-fit: contain; }
  figcaption { margin-top: 5px; font-size: 13px; color: var(--fg2); }
  dialog { max-width: 96vw; max-height: 96vh; padding: 10px; border: 1px solid var(--mu); border-radius: 10px; background: var(--dkr); color: var(--fg); cursor: zoom-out; }
  dialog::backdrop { background: color-mix(in srgb, var(--bg) 85%, transparent); }
  dialog img { width: auto; height: auto; max-width: calc(96vw - 22px); max-height: calc(96vh - 60px); }
  dialog p { margin: 8px 0 0; font-size: 13px; color: var(--fg2); text-align: center; }
</style>
