<script lang="ts">
  import AccountTag from './AccountTag.svelte'
  import { flash } from './motion'
  import { hub, tintOf } from './hub.svelte'
  import { keys, toggleRail } from './keys.svelte'
  import { saved } from './chat.svelte'
  import { nav } from './nav.svelte'
  import { now } from './now.svelte'
  import { hashOf, rows } from './open.svelte'
  import { toReview } from './review'
  import { folderName } from './slash'
  import { router } from './route.svelte'
  import ProjectIcon from './ProjectIcon.svelte'
  import { steps, workspaceOf } from './store.svelte'
  import Workspace from './Workspace.svelte'

  // Icons from the canvas. The Chats screen comes in a later sprint. `key`: the digit that opens the tab.
  const toCheck = $derived(toReview(Object.values(steps), hub.archived).reduce((n, g) => n + g.steps.length, 0))
  const tabs = [
    { id: 'chat', key: 1, label: 'Chat', icon: '<path d="M3 4h14v10H8.5L5 17v-3H3z"/>' },
    { id: 'now', key: 2, label: 'Now', icon: '<circle cx="10" cy="10" r="7.5"/><path d="M10 5.5V10l3 2"/>' },
    { id: 'tomorrow', key: 3, label: 'Tomorrow', icon: '<rect x="3" y="4" width="14" height="13" rx="2"/><path d="M3 8h14M7 2.5v3M13 2.5v3M7.5 12h5M10.5 10l2 2-2 2"/>' },
    { id: 'projects', key: 4, label: 'Projects', icon: '<path d="M2 5.5h6l1.8 2H18v9H2z"/>' },
    { id: 'questions', key: 5, label: 'Questions', icon: '<circle cx="10" cy="10" r="7.5"/><path d="M7.8 8a2.3 2.3 0 114 1.5c-.8.7-1.8 1-1.8 2.2M10 14.2v.1"/>' },
    { id: 'settings', key: 6, label: 'Settings', icon: '<path d="M3 6h8M15 6h2M3 14h2M9 14h8"/><circle cx="13" cy="6" r="2"/><circle cx="7" cy="14" r="2"/>' },
    { id: 'usage', key: 'U', label: 'Usage', icon: '<path d="M3 17V9M8 17V4M13 17v-6M18 17V7"/>' },
    { id: 'review', key: 0, label: 'Review', icon: '<rect x="3" y="3" width="14" height="14" rx="2"/><path d="M6.5 10l2.5 2.5 4.5-5"/>' },
  ]
  const CHAT = tabs[0].icon
  const PLUS = '<path d="M10 4v12M4 10h12"/>'
  // The screen on show, not the URL: the frame swaps with the screen.
  const r = $derived(nav.route ?? router.route)
  // A project screen belongs to the Projects tab; a step screen to its OPEN entry.
  const active = $derived(r.name === 'project' || r.name === 'archived' ? 'projects' : r.name)
  const here = $derived(r.name === 'step' ? `${r.project}/${r.id}` : r.name === 'chat' ? (r.id ?? '') : '')
  const open = $derived(rows())
  // A step's sprint, named only while its project has two running (1205).
  const sprintOf = (project: string, key: string) => (now.view?.two?.includes(project) ? steps[key]?.sprint : null)
  // The chat on show has no vault entry yet (not sent): its row says `new`.
  const unsaved = $derived(r.name === 'chat' && (!r.id || (saved.list !== null && !saved.list.some((c) => c.id === r.id))))

  // The rail's tooltip: the full name of the row under the pointer or the keyboard focus. Fixed, so the scrolling list does not clip it.
  let tip = $state<{ text: string; top: number } | null>(null)
  function show(e: Event, text: string) {
    const el = e.currentTarget as HTMLElement
    if (!keys.rail || (e.type === 'focus' && !el.matches(':focus-visible'))) return
    const box = el.getBoundingClientRect()
    tip = { text, top: box.top + box.height / 2 }
  }
  const hide = () => (tip = null)
  // A row that opens, closes or moves leaves no pointerleave behind.
  $effect(() => {
    void [open, unsaved, keys.rail]
    hide()
  })
  const tipped = (text: string) => ({ onmouseenter: (e: Event) => show(e, text), onfocus: (e: Event) => show(e, text), onmouseleave: hide, onblur: hide })
</script>

{#snippet icon(path: string)}<svg viewBox="0 0 20 20" aria-hidden="true">{@html path}</svg>{/snippet}

<nav class="sb" class:rail={keys.rail} aria-label="Tabs">
  <div class="brand"><span class="wm">{#if !keys.rail}sprint{/if}<i>hub</i></span><span class="lbl ver">{hub.version}</span></div>
  <div class="sl" onscroll={hide}>
  <div class="sg">TABS</div>
  {#each tabs as t}
    <a class="tb" class:on={active === t.id} href="#/{t.id}" aria-label={t.label}>
      <svg viewBox="0 0 20 20" aria-hidden="true">{@html t.icon}</svg><span class="lbl">{t.label}</span>
      {#if t.id === 'now' && (now.view?.needs.length ?? 0) > 0}<span class="bd">{now.view?.needs.length}</span>{/if}
      {#if t.id === 'questions' && hub.questions.length > 0}<span class="bd">{hub.questions.length}</span>{/if}
      {#if t.id === 'review' && toCheck > 0}<span class="bd">{toCheck}</span>{/if}
      <span class="k">{t.key}</span>
    </a>
  {/each}
  {#if open.length || unsaved}
    <div class="sg">OPEN</div>
    {#each open as row, i}
      {#if row.kind === 'step'}
        {@const n = sprintOf(row.project, row.key)}
        <a class="tb step flash s-{steps[row.key]?.state}" use:flash={[row.key, steps[row.key]?.state]} class:on={here === row.key} href={hashOf(row)} aria-label="{row.project}{n ? ` sprint ${n}` : ''} {row.id}" {...tipped([hub.names[row.project] ?? row.project, n && `sprint ${n}`, row.id, steps[row.key]?.title].filter(Boolean).join(' · '))}>
          <span class="dot s-{steps[row.key]?.state}"></span><span class="pj mono" style="color: {tintOf(row.project)}"><ProjectIcon project={row.project} /></span>{#if n}<span class="spr mono">s{n}</span>{/if}<b class="mono">{row.id}</b><span class="lbl">{steps[row.key]?.title ?? row.project}</span>
          <AccountTag account={steps[row.key]?.account} project={row.project} />
          <Workspace n={workspaceOf(row.project)} />
          {#if i < 3}<span class="k">{i + 7}</span>{/if}
        </a>
      {:else}
        <a class="tb chat" class:on={here === row.id} href={hashOf(row)} aria-label="Chat: {row.title}" title={keys.rail ? undefined : row.title} {...tipped(row.folder ? `${row.title} · ${row.folder}` : row.title)}>
          <span class="dot x-m"></span>{#if keys.rail}{@render icon(CHAT)}<span class="ini mono">{[...row.title].slice(0, 4).join('')}</span>{/if}<span class="lbl">{row.title}</span><AccountTag account={saved.list?.find((c) => c.id === row.id)?.account} project={saved.list?.find((c) => c.id === row.id)?.project} />{#if row.folder}<span class="fo lbl mono" title={row.folder}>{folderName(row.folder)}</span>{/if}
          {#if i < 3}<span class="k">{i + 7}</span>{/if}
        </a>
      {/if}
    {/each}
    {#if unsaved}
      <a class="tb chat on" href="#/chat" aria-label="New chat, unsaved" aria-current="page" {...tipped('New chat, unsaved')}><span class="dot x-ac"></span>{#if keys.rail}{@render icon(PLUS)}{/if}<span class="lbl">New chat</span><span class="k">new</span></a>
    {/if}
  {/if}
  </div>
  {#if tip}<div class="tip" role="tooltip" style="top: {tip.top}px">{tip.text}</div>{/if}
  <div class="sbf">
    <span class="lbl"><span class="dot" class:x-g={hub.live} class:x-r={hub.live === false}></span> hubd {hub.live === false ? 'down' : 'live'}</span>
    <button class="hide" type="button" onclick={toggleRail} title={keys.rail ? 'Expand sidebar (b)' : 'Hide sidebar (b)'} aria-label={keys.rail ? 'Expand sidebar' : 'Hide sidebar'}>
      {#if keys.rail}<svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 4v12M8 6l5 4-5 4"/></svg>{:else}<span class="kb">b</span><span class="lbl"> hide</span>{/if}
    </button>
  </div>
</nav>

<style>
  .sb {
    width: 236px; flex: none; background: var(--dk); border-right: 1px solid var(--sel);
    display: flex; flex-direction: column; padding: 14px 10px 10px; gap: 2px; overflow: hidden;
  }
  /* Tabs and OPEN scroll here; the footer below stays on screen. The side margin keeps the .on bar from being clipped. */
  .sl { flex: 1; min-height: 0; overflow: hidden auto; margin: 0 -10px; padding: 0 10px; display: flex; flex-direction: column; gap: 2px; scrollbar-width: none; }
  .brand { display: flex; align-items: center; gap: 10px; padding: 0 6px 14px; }
  .wm { font-weight: 700; font-size: 18px; letter-spacing: -0.02em; display: flex; align-items: center; gap: 3px; }
  .wm i { font-style: normal; background: var(--ac); color: var(--bg); border-radius: 5px; padding: 0 6px; line-height: 26px; }
  .ver { font: 11px var(--mono); color: var(--fgm); margin-left: auto; }
  .sg { font: 11px var(--mono); letter-spacing: 0.1em; color: var(--fgm); padding: 12px 8px 6px; }
  .tb {
    height: 36px; flex: none; display: flex; align-items: center; gap: 10px; padding: 0 8px; border-radius: 6px;
    color: var(--fg2); text-decoration: none; position: relative;
  }
  .tb:hover { background: var(--lt); }
  .tb.on { background: var(--sel); color: var(--fg); }
  .tb.on::before { content: ''; position: absolute; left: -10px; top: 8px; bottom: 8px; width: 3px; border-radius: 2px; background: var(--ac); }
  .tb svg { width: 17px; height: 17px; flex: none; stroke: currentColor; fill: none; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
  .tb b { font-size: 12px; font-weight: 400; }
  .tb .lbl { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .tip {
    position: fixed; left: 62px; translate: 0 -50%; z-index: 40; max-width: min(360px, calc(100vw - 80px));
    background: var(--lt); color: var(--fg); border: 1px solid var(--mu); border-radius: 6px; padding: 5px 9px;
    font-size: 12.5px; white-space: normal; overflow-wrap: anywhere; pointer-events: none;
  }
  .pj { font-size: 12px; font-weight: 700; flex: none; }
  .tb .fo { flex: 0 1 auto; max-width: 40%; font-size: 11px; color: var(--fgm); }
  .spr { font-size: 11px; color: var(--fgm); flex: none; }
  .k { margin-left: auto; font: 11px var(--mono); color: var(--fgm); }
  .bd { background: var(--y); color: var(--bg); border-radius: 8px; padding: 0 6px; font: 700 10.5px/16px var(--mono); }
  .bd + .k { margin-left: 8px; }
  .sbf { flex: none; display: flex; align-items: center; gap: 8px; padding: 10px 6px 0; font: 11.5px var(--mono); color: var(--fg2); }
  .sbf .lbl { display: flex; align-items: center; gap: 8px; }
  .hide { margin-left: auto; display: flex; align-items: center; gap: 4px; background: none; border: 0; padding: 0; cursor: pointer; color: inherit; }

  /* ^B: the icon rail. Rows keep their height and icons their place, the text goes, and fades back in. */
  .sb { white-space: nowrap; }
  .sb:not(.rail) .lbl { animation: fade var(--t-move) var(--ease); }
  .rail { width: 56px; }
  .rail :global(.acct), .rail .lbl, .rail .k, .rail .spr, .rail :global(.ws) { display: none; }
  .rail .sl { margin: 0 -10px; }
  .rail .sg { font-size: 0; height: 1px; padding: 0; margin: 10px 8px; background: var(--sel); }
  .rail .brand { padding-left: 0; padding-right: 0; justify-content: center; }
  .rail .wm i { padding: 0 5px; }
  .rail .tb .bd { position: absolute; top: 3px; left: 20px; padding: 0 4px; font-size: 9.5px; line-height: 13px; }
  .rail .tb b { font-weight: 700; color: var(--fg); }
  .rail .tb > .dot { display: none; }
  /* A step: project icon over id, its state dot in the corner. A chat: icon over its first letters. */
  .rail .tb.step, .rail .tb.chat { flex-direction: column; justify-content: center; gap: 1px; padding: 0; line-height: 13px; }
  .rail .tb.step > .dot { display: block; position: absolute; top: 3px; right: 2px; width: 6px; height: 6px; margin: 0; }
  .rail .pj { font-size: 10.5px; line-height: 12px; }
  .rail .tb.step b { font-size: 11.5px; }
  .rail .tb.chat svg { width: 15px; height: 15px; }
  .ini { font-size: 10.5px; max-width: 100%; overflow: hidden; white-space: pre; }
  .rail .sbf { justify-content: center; padding: 10px 0 0; }
  .rail .hide { margin: 0; }
  .hide svg { width: 17px; height: 17px; stroke: currentColor; fill: none; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
</style>
