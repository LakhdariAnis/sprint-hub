<script lang="ts">
  // The Report tab of a work project's sprint review (811b): write it (811a), read it, edit it, save it as a PDF.
  import { tick } from 'svelte'
  import Markdown from './Markdown.svelte'
  import { ask, say } from './keys.svelte'
  import { reportSeen } from './hub.svelte'
  import type { Rep } from './report'
  import { saveReport, writeReport } from './report'

  let { project, sprint, rep, reload }: { project: string; sprint: number; rep: Rep; reload: () => void } = $props()

  let editing = $state(false)
  let draft = $state('')
  let busy = $state(false)
  let box = $state<HTMLTextAreaElement>()
  let shown = $state<HTMLElement>()
  const writing = $derived(rep.writing)

  // Writing asks first: it spends tokens (as the explainer's refresh, 661). A report edited by hand asks twice: the rewrite loses the edits.
  export function write() {
    if (writing) return
    const last = rep.exists && rep.cost ? ` The last write cost $${rep.cost.toFixed(2)}.` : ''
    const lost = rep.exists && rep.edited ? ' Your edits to the text are lost.' : ''
    ask({
      title: rep.exists ? `Write the report of sprint ${sprint} again?` : `Write the client report of sprint ${sprint}?`,
      text: `Claude reads the sprint review and writes a short report for ${rep.client}: about $0.02–0.10.${last}${lost}`,
      yes: 'Write report',
      run: () => writeReport(project, sprint, rep.exists && rep.edited).then((why) => (why ? say(why, true) : reload())),
    })
  }

  export async function edit() {
    if (!rep.exists || editing || writing) return
    draft = rep.text
    editing = true
    await tick()
    box?.focus()
  }
  async function save() {
    if (busy) return
    busy = true
    const why = await saveReport(project, sprint, draft)
    busy = false
    if (why) return void say(why, true)
    editing = false
    say('Report saved')
    reload()
  }
  const cancel = () => (editing = false)
  function onkey(e: KeyboardEvent) {
    if (e.isComposing) return
    if (e.key === 'Escape') (e.preventDefault(), e.stopPropagation(), cancel())
    else if (e.ctrlKey && e.key.toLowerCase() === 's') (e.preventDefault(), save())
  }

  // The print view (Chromium's own Save as PDF): a copy of the report as the only child of <body> that shows in print (theme.css).
  export function pdf() {
    if (!rep.exists || !shown) return
    const view = document.createElement('div')
    view.className = 'print-view'
    view.innerHTML = shown.innerHTML
    document.body.append(view)
    document.body.classList.add('printing')
    const end = () => (view.remove(), document.body.classList.remove('printing'), removeEventListener('afterprint', end))
    addEventListener('afterprint', end)
    print()
  }
  const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : '')
  $effect(() => void (void project, void sprint, (editing = false)))
</script>

<section class="pn">
  <div class="ph">
    Client report <span class="n">{rep.client}</span>
    <span class="sp"></span>
    {#if rep.exists && !editing}
      <button class="btn ghost" type="button" disabled={writing} onclick={edit}>Edit <span class="kb">E</span></button>
      <button class="btn ghost" type="button" onclick={pdf}>Save as PDF</button>
      <button class="btn ghost" type="button" disabled={writing} onclick={write}>Write again</button>
    {/if}
  </div>
  {#if reportSeen.failed && !writing}<p class="err in" role="alert">{reportSeen.failed}</p>{/if}
  {#if editing}
    <div class="pad">
      <textarea bind:this={box} bind:value={draft} onkeydown={onkey} aria-label="Report text" spellcheck="true"></textarea>
      <div class="row">
        <button class="btn" type="button" disabled={busy || !draft.trim()} onclick={save}>Save <span class="kb">Ctrl+S</span></button>
        <button class="btn ghost" type="button" onclick={cancel}>Cancel <span class="kb">Esc</span></button>
      </div>
    </div>
  {:else if rep.exists}
    <div class="pad read" bind:this={shown}><Markdown text={rep.text} /></div>
    <p class="dim pad meta">written {when(rep.written_at)}{rep.edited ? ' · edited by hand' : ''}{rep.cost ? ` · $${rep.cost.toFixed(2)}` : ''}</p>
  {:else}
    <div class="pad empty">
      <p class="dim">{writing ? 'Claude is writing the report…' : `No report for sprint ${sprint} yet.`}</p>
      <button class="btn" type="button" disabled={writing} onclick={write}>Write report</button>
      {#if !writing}<span class="dim">about $0.02–0.10</span>{/if}
    </div>
  {/if}
</section>

<style>
  .dim { color: var(--fgd); }
  .pad { padding: 12px 16px; margin: 0; }
  .read { font-family: var(--read); max-width: 78ch; }
  .meta { font-size: 12.5px; padding-top: 0; }
  .sp { flex: 1; }
  .ph { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .empty { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
  .empty p { flex-basis: 100%; margin: 0; }
  textarea { width: 100%; min-height: 55vh; box-sizing: border-box; padding: 10px 12px; font: 14px/1.6 var(--mono); background: var(--bg); color: var(--fg); border: 1px solid var(--mu); border-radius: 7px; resize: vertical; }
  textarea:focus { outline: none; border-color: var(--ac); }
  .row { display: flex; gap: 8px; margin-top: 10px; flex-wrap: wrap; }
  .kb { font: 11px var(--mono); padding: 1px 5px; border-radius: 4px; background: var(--sel); color: var(--fg2); }
  .err { margin: 8px 16px; padding: 8px 12px; border: 1px solid var(--r); border-radius: 6px; color: var(--r); }
  .btn { height: 34px; padding: 0 14px; border-radius: 7px; border: 1px solid var(--g); background: var(--g); color: var(--bg); font-weight: 600; cursor: pointer; white-space: nowrap; }
  .btn.ghost { background: transparent; color: var(--fg); border-color: var(--mu); font-weight: 400; }
  .btn:disabled { opacity: 0.5; cursor: default; }
</style>
