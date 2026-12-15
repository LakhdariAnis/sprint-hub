<script lang="ts">
  import { hub } from './hub.svelte'
  import { keys, toggleRail } from './keys.svelte'
  import { saved } from './chat.svelte'
  import { nav } from './nav.svelte'
  import { hashOf, rows } from './open.svelte'
  import { router } from './route.svelte'
  import { steps, workspaceOf } from './store.svelte'
  import Workspace from './Workspace.svelte'

  // Icons from the canvas. The Chats screen comes in a later sprint. `key`: the digit that opens the tab.
  const tabs = [
    { id: 'projects', key: 1, label: 'Projects', icon: '<path d="M2 5.5h6l1.8 2H18v9H2z"/>' },
    { id: 'now', label: 'Now', icon: '<circle cx="10" cy="10" r="7.5"/><path d="M10 5.5V10l3 2"/>' },
    { id: 'today', key: 2, label: 'Today', icon: '<rect x="3" y="4" width="14" height="13" rx="2"/><path d="M3 8h14M7 2.5v3M13 2.5v3"/>' },
    { id: 'tomorrow', label: 'Tomorrow', icon: '<rect x="3" y="4" width="14" height="13" rx="2"/><path d="M3 8h14M7 2.5v3M13 2.5v3M7.5 12h5M10.5 10l2 2-2 2"/>' },
    { id: 'review', key: 3, label: 'Review', icon: '<circle cx="10" cy="10" r="7.5"/><path d="M6.5 10l2.5 2.5 4.5-5"/>' },
    { id: 'questions', key: 4, label: 'Questions', icon: '<circle cx="10" cy="10" r="7.5"/><path d="M7.8 8a2.3 2.3 0 114 1.5c-.8.7-1.8 1-1.8 2.2M10 14.2v.1"/>' },
    { id: 'chats', label: 'Chats', icon: '<path d="M3 4h14v10H8.5L5 17v-3H3z"/>', off: true },
    { id: 'settings', key: 5, label: 'Settings', icon: '<path d="M3 6h8M15 6h2M3 14h2M9 14h8"/><circle cx="13" cy="6" r="2"/><circle cx="7" cy="14" r="2"/>' },
  ]
  // The screen on show, not the URL: the frame swaps with the screen.
  const r = $derived(nav.route ?? router.route)
  // A project screen belongs to the Projects tab; a step screen to its OPEN entry.
  const active = $derived(r.name === 'project' || r.name === 'archived' ? 'projects' : r.name)
  const here = $derived(r.name === 'step' ? `${r.project}/${r.id}` : r.name === 'chat' ? (r.id ?? '') : '')
  const open = $derived(rows())
  // The chat on show has no vault entry yet (not sent): its row says `new`.
  const unsaved = $derived(r.name === 'chat' && (!r.id || (saved.list !== null && !saved.list.some((c) => c.id === r.id))))
</script>

<nav class="sb" class:rail={keys.rail} aria-label="Tabs">
  <div class="brand"><span class="wm">{#if !keys.rail}sprint{/if}<i>hub</i></span><span class="lbl ver">{hub.version}</span></div>
  <a class="newc" class:on={r.name === 'chat'} href="#/chat" aria-label="New chat" title="New chat (n)"><b>+</b><span class="lbl">New chat</span><span class="k">n</span></a>
  <div class="sl">
  <div class="sg">TABS</div>
  {#each tabs as t}
    {#if t.off}
      <span class="tb off" aria-disabled="true" title="{t.label} comes in a later sprint">
        <svg viewBox="0 0 20 20" aria-hidden="true">{@html t.icon}</svg><span class="lbl">{t.label}</span>
      </span>
    {:else}
      <a class="tb" class:on={active === t.id} href="#/{t.id}" aria-label={t.label}>
        <svg viewBox="0 0 20 20" aria-hidden="true">{@html t.icon}</svg><span class="lbl">{t.label}</span>
        {#if t.id === 'review' && hub.review > 0}<span class="bd">{hub.review}</span>{/if}
        {#if t.id === 'questions' && hub.questions.length > 0}<span class="bd">{hub.questions.length}</span>{/if}
        {#if t.key}<span class="k">{t.key}</span>{:else}<span class="k">{t.id === 'now' ? 'g n' : 'g m'}</span>{/if}
      </a>
    {/if}
  {/each}
  {#if open.length || unsaved}
    <div class="sg">OPEN</div>
    {#each open as row, i}
      {#if row.kind === 'step'}
        <a class="tb" class:on={here === row.key} href={hashOf(row)} aria-label="{row.project} {row.id}">
          <span class="dot s-{steps[row.key]?.state}"></span><b class="mono">{row.id}</b><span class="lbl">{steps[row.key]?.title ?? row.project}</span>
          <Workspace n={workspaceOf(row.project)} />
          {#if i < 4}<span class="k">{i + 6}</span>{/if}
        </a>
      {:else}
        <a class="tb" class:on={here === row.id} href={hashOf(row)} aria-label="Chat: {row.title}" title={row.title}>
          <span class="dot x-m"></span><span class="lbl">{row.title}</span>
          {#if i < 4}<span class="k">{i + 6}</span>{/if}
        </a>
      {/if}
    {/each}
    {#if unsaved}
      <a class="tb on" href="#/chat" aria-label="New chat, unsaved" aria-current="page"><span class="dot x-ac"></span><span class="lbl">New chat</span><span class="k">new</span></a>
    {/if}
  {/if}
  </div>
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
  .newc {
    height: 36px; flex: none; display: flex; align-items: center; gap: 10px; padding: 0 10px; border-radius: 7px;
    background: var(--ac); color: var(--bg); margin: 0 0 4px; text-decoration: none; font-weight: 500;
  }
  .newc b, .newc .k { color: inherit; }
  .newc.on { box-shadow: 0 0 0 2px color-mix(in srgb, var(--ac) 40%, transparent); }
  .sg { font: 11px var(--mono); letter-spacing: 0.1em; color: var(--fgm); padding: 12px 8px 6px; }
  .tb {
    height: 36px; flex: none; display: flex; align-items: center; gap: 10px; padding: 0 8px; border-radius: 6px;
    color: var(--fg2); text-decoration: none; position: relative;
  }
  .tb:hover { background: var(--lt); }
  .tb.on { background: var(--sel); color: var(--fg); }
  .tb.on::before { content: ''; position: absolute; left: -10px; top: 8px; bottom: 8px; width: 3px; border-radius: 2px; background: var(--ac); }
  .tb.off { opacity: 0.45; }
  .tb.off:hover { background: none; }
  .tb svg { width: 17px; height: 17px; flex: none; stroke: currentColor; fill: none; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
  .tb b { font-size: 12px; font-weight: 400; }
  .tb .lbl { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .k { margin-left: auto; font: 11px var(--mono); color: var(--fgm); }
  .bd { background: var(--y); color: var(--bg); border-radius: 8px; padding: 0 6px; font: 700 10.5px/16px var(--mono); }
  .bd + .k { margin-left: 8px; }
  .sbf { flex: none; display: flex; align-items: center; gap: 8px; padding: 10px 6px 0; font: 11.5px var(--mono); color: var(--fg2); }
  .sbf .lbl { display: flex; align-items: center; gap: 8px; }
  .hide { margin-left: auto; display: flex; align-items: center; gap: 4px; background: none; border: 0; padding: 0; cursor: pointer; color: inherit; }

  /* ^B: the icon rail. Rows keep their height and icons their place, only the width slides and the text goes. */
  .sb { transition: width 0.16s ease; white-space: nowrap; }
  @media (prefers-reduced-motion: reduce) { .sb { transition: none; } }
  .rail { width: 56px; }
  .rail .lbl, .rail .k, .rail :global(.ws) { display: none; }
  .rail .sl { margin: 0 -10px; }
  .rail .sg { font-size: 0; height: 1px; padding: 0; margin: 10px 8px; background: var(--sel); }
  .rail .brand { padding-left: 0; padding-right: 0; justify-content: center; }
  .rail .wm i { padding: 0 5px; }
  .rail .newc { padding: 0 0 0 10px; }
  .rail .tb .bd { position: absolute; top: 3px; left: 20px; padding: 0 4px; font-size: 9.5px; line-height: 13px; }
  .rail .tb b { font-weight: 700; color: var(--fg); }
  .rail .tb .dot { display: none; }
  .rail .sbf { justify-content: center; padding: 10px 0 0; }
  .rail .hide { margin: 0; }
  .hide svg { width: 17px; height: 17px; stroke: currentColor; fill: none; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
</style>
