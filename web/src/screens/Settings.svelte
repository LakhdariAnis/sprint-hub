<script lang="ts">
  import { inView } from '../scroll'
  import { onMount, tick } from 'svelte'
  import Copy from '../Copy.svelte'
  import Header from '../Header.svelte'
  import ProjectIcon from '../ProjectIcon.svelte'
  import { tintOf } from '../hub.svelte'
  import { useKeys } from '../keys.svelte'
  import { loadProjects, type Row } from '../projects'
  import { loadSettings, saveSettings, sx, type Check } from '../settings.svelte'
  import { lists } from '../store.svelte'

  type Name = 'terminal' | 'reminder_hour' | 'notify_waiting' | 'runs_ram_gb' | 'laptop_ram_gb' | 'free_ram_gb' | 'free_disk_gb'
  type R =
    | { group: string; kind: 'check'; c: Check }
    | { group: string; kind: 'info'; label: string; value: string }
    | { group: string; kind: 'set'; name: Name }
    | { group: string; kind: 'project'; p: Row }

  // Loaded before the screen shows (nav.svelte.ts); the doctor is read again when the window gets focus back, e.g. after a fix was run in a terminal.
  const doctor = $derived(sx.doctor!)
  const settings = $derived(sx.settings!)
  const rows = $derived<R[]>([
    ...doctor.checks.map((c): R => ({ group: 'Health', kind: 'check', c })),
    { group: 'Health', kind: 'info', label: 'vault', value: doctor.vault },
    { group: 'Health', kind: 'info', label: 'version', value: doctor.version },
    { group: 'Health', kind: 'info', label: 'service', value: doctor.service },
    { group: 'Settings', kind: 'set', name: 'terminal' },
    { group: 'Settings', kind: 'set', name: 'reminder_hour' },
    { group: 'Settings', kind: 'set', name: 'notify_waiting' },
    // A hubd before 0.9.1 does not send these.
    ...(['runs_ram_gb', 'laptop_ram_gb', 'free_ram_gb', 'free_disk_gb'] as const).filter((n) => settings[n] !== undefined).map((name): R => ({ group: 'Settings', kind: 'set', name })),
    ...(lists.projects ?? []).map((p): R => ({ group: 'Projects', kind: 'project', p })),
  ])
  const hint: Record<Name, string> = {
    terminal: 'argv split on spaces, must contain {cwd}',
    reminder_hour: '0–23, local time',
    notify_waiting: 'Notify when Claude waits: its turn ended or it needs a permission',
    runs_ram_gb: 'Away: GB of RAM for all runs together, a bulk step waits until it fits',
    laptop_ram_gb: 'Laptop: the same while you are at the PC, so your browser keeps room',
    free_ram_gb: 'GB of RAM that stay free on the PC when a bulk step starts',
    free_disk_gb: 'GB of free disk: with less, no step starts by itself',
  }
  const shown = (n: Name) => (n === 'terminal' ? settings.terminal.join(' ') : String(settings[n]))

  let sel = $state(0)
  const at = $derived(Math.min(sel, rows.length - 1))
  const move = (d: number) => {
    sel = Math.max(0, Math.min(rows.length - 1, at + d))
    tick().then(() => inView('.pn .row'))
  }

  let editing = $state<Name | null>(null)
  let text = $state('')
  let busy = $state(false)
  let note = $state<{ name: string; ok: boolean; text: string } | null>(null)

  function edit(name: Name) {
    editing = name
    text = shown(name)
    note = null
  }
  const focus = (el: HTMLInputElement) => {
    el.focus()
    el.select()
  }
  async function save(name: Name) {
    if (busy) return
    busy = true
    try {
      const value = name === 'terminal' ? { terminal: text.split(/\s+/).filter(Boolean) } : { [name]: text.trim() }
      const why = await saveSettings(value)
      if (why) note = { name, ok: false, text: why }
      else {
        editing = null
        note = { name, ok: true, text: 'saved to hub.toml, applies at once' }
      }
    } catch {
      note = { name, ok: false, text: 'cannot reach hubd' }
    }
    busy = false
  }
  // The toggle saves on ↵ or a click, no text box.
  async function toggle() {
    if (busy) return
    busy = true
    note = null
    try {
      const why = await saveSettings({ notify_waiting: !settings.notify_waiting })
      note = why ? { name: 'notify_waiting', ok: false, text: why } : { name: 'notify_waiting', ok: true, text: 'saved to hub.toml, applies at once' }
    } catch {
      note = { name: 'notify_waiting', ok: false, text: 'cannot reach hubd' }
    }
    busy = false
  }
  // A project's colour and short name (project.md). null = the default. A hubd that does not send `color_set` cannot save them: no controls.
  const colors = [null, 'ac', 'y', 'o', 'g', 'm', 'r']
  const hue: Record<string, string> = { ac: 'accent', y: 'yellow', o: 'orange', g: 'green', m: 'magenta', r: 'red' }
  let shorting = $state<string | null>(null)
  async function setLook(p: Row, change: { color?: string | null; short?: string | null }) {
    if (busy) return
    busy = true
    const name = `p:${p.id}`
    note = null
    try {
      const r = await fetch(`/projects/${encodeURIComponent(p.id)}`, { method: 'PATCH', headers: { 'content-type': 'application/json' }, body: JSON.stringify(change) })
      if (r.ok) {
        shorting = null
        lists.projects = await loadProjects()
        note = { name, ok: true, text: 'saved to project.md' }
      } else note = { name, ok: false, text: 'short' in change ? 'refused: 1 or 2 letters' : 'refused' }
    } catch {
      note = { name, ok: false, text: 'cannot reach hubd' }
    }
    busy = false
  }
  function editShort(p: Row) {
    shorting = p.id
    text = p.shortSet ?? ''
    note = null
  }
  const project = () => {
    const r = rows[at]
    return r?.kind === 'project' && r.p.colorSet !== undefined ? r.p : null
  }
  function cycle() {
    const p = project()
    if (p) setLook(p, { color: colors[(colors.indexOf(p.colorSet ?? null) + 1) % colors.length] })
  }
  function activate() {
    if (project()) return editShort(project()!)
    const r = rows[at]
    if (r?.kind === 'set' && r.name === 'notify_waiting') toggle()
    else if (r?.kind === 'set') edit(r.name)
    else if (r?.kind === 'check') (document.querySelector('.row.f .cp') as HTMLElement | null)?.click()
  }
  useKeys({ j: () => move(1), k: () => move(-1), Enter: activate, c: cycle, s: () => project() && editShort(project()!) })

  onMount(() => {
    const again = () => loadSettings().catch(() => {})
    addEventListener('focus', again)
    return () => removeEventListener('focus', again)
  })
</script>

<div class="page">
  <Header>
    {#snippet crumb()}{settings.path}{/snippet}
    Settings
  </Header>

  <div class="body">
    <section class="pn f">
      <div class="ph">Health and settings<span class="n">{doctor.checks.filter((c) => !c.ok).length} to fix</span><span class="r"><span class="kb">↵</span> edit / copy</span></div>
      <div class="scroll">
      {#each rows as r, i}
        {#if i === 0 || rows[i - 1].group !== r.group}
          <div class="gr">{r.group.toUpperCase()}</div>
          {#if r.group === 'Settings'}
            {#if settings.error}<div class="warn" role="alert">hub.toml is not read, so these are the defaults: {settings.error}</div>{/if}
            {#if settings.comments}<div class="dim pad">Saving rewrites hub.toml from these settings: comments and other lines in it are lost.</div>{/if}
          {/if}
        {/if}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="row {r.kind}" class:f={i === at} class:bad={r.kind === 'check' && !r.c.ok} role="button" tabindex="0" onclick={() => (sel = i)} onfocus={() => (sel = i)}>
          {#if r.kind === 'check'}
            <span class="mk" class:ok={r.c.ok}>{r.c.ok ? '✔' : '✘'}</span>
            <span class="tx">{r.c.text}{#if r.c.fix} <code>{r.c.fix}</code> <Copy text={r.c.fix} label="command" />{/if}</span>
          {:else if r.kind === 'info'}
            <span class="mk">ℹ</span>
            <span class="tx"><span class="dim">{r.label}</span> <span class="mono">{r.value}</span></span>
          {:else if r.kind === 'set'}
            <span class="nm mono">{r.name}</span>
            {#if r.name === 'notify_waiting'}
              <button class="val mono tg" role="switch" aria-checked={settings.notify_waiting} aria-label="Notify when Claude waits" disabled={busy}
                onclick={(e) => { e.stopPropagation(); sel = i; toggle() }}>{settings.notify_waiting ? 'on' : 'off'}</button>
            {:else if editing === r.name}
              <input class="in mono" aria-label={r.name} bind:value={text} use:focus disabled={busy}
                onkeydown={(e) => { if (e.key === 'Enter') save(r.name); else if (e.key === 'Escape') { editing = null; note = null } }} />
            {:else}
              <span class="val mono">{shown(r.name)}</span>
            {/if}
            <span class="hint">{editing === r.name ? 'Enter saves · Esc leaves' : hint[r.name]}{r.name === 'notify_waiting' ? ' · ↵ toggles' : ''}{settings.restart.includes(r.name) ? ' · needs a restart' : ' · applies at once'}</span>
            {#if note?.name === r.name}<span class="note" class:err={!note.ok} role={note.ok ? 'status' : 'alert'}>{note.text}</span>{/if}
          {:else}
            <b class="pname"><span class="ic" style="background: {tintOf(r.p.id)}"><ProjectIcon project={r.p.id} /></span>{r.p.name}</b>
            <span class="mono repo">{r.p.path || 'vault only'}</span>
            <span class="mono base">base {r.p.base}</span>
            <span class="ex" class:no={r.p.repoMissing}>{r.p.path ? (r.p.repoMissing ? 'repo missing' : 'repo found') : ''}</span>
            {#if r.p.colorSet !== undefined}
              <span class="look">
                <span class="dim">colour</span>
                {#each colors as c (c)}
                  <button class="sw" class:auto={!c} style={c ? `--x: var(--${c})` : ''} aria-label={c ? `${hue[c]} for ${r.p.name}` : `default colour for ${r.p.name}`} title={c ? hue[c] : 'default'} aria-pressed={(r.p.colorSet ?? null) === c} disabled={busy}
                    onclick={(e) => { e.stopPropagation(); sel = i; setLook(r.p, { color: c }) }}>{c ? '' : 'auto'}</button>
                {/each}
                <span class="dim">short</span>
                {#if shorting === r.p.id}
                  <input class="in mono letters" aria-label="short name of {r.p.name}" maxlength="2" bind:value={text} use:focus disabled={busy}
                    onkeydown={(e) => { if (e.key === 'Enter') { e.preventDefault(); setLook(r.p, { short: text.trim() || null }) } else if (e.key === 'Escape') { shorting = null; note = null } }} />
                  <span class="hint">Enter saves · empty is the default · Esc leaves</span>
                {:else}
                  <button class="val mono tg" aria-label="change the short name of {r.p.name}" onclick={(e) => { e.stopPropagation(); sel = i; editShort(r.p) }}>{r.p.shortSet ?? 'auto'}</button>
                  {#if i === at}<span class="hint"><span class="kb">c</span> next colour · <span class="kb">s</span> short name</span>{/if}
                {/if}
                {#if note?.name === `p:${r.p.id}`}<span class="said" class:err={!note.ok} role={note.ok ? 'status' : 'alert'}>{note.text}</span>{/if}
              </span>
            {/if}
          {/if}
        </div>
      {/each}
      </div>
    </section>
  </div>
</div>

<style>
  /* Fills the window: no page scroll, the list scrolls inside its pane. */
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; }
  .body { flex: 1; min-height: 0; display: flex; flex-direction: column; padding: 8px 28px 22px; }
  .dim { color: var(--fgd); }
  .pad { padding: 8px 16px; }
  .warn { padding: 10px 16px; color: var(--y); background: color-mix(in srgb, var(--y) 10%, var(--dk)); border-bottom: 1px solid var(--sel); overflow-wrap: anywhere; }
  .mono, code { font: 12.5px var(--mono); }
  code { color: var(--fg); background: var(--bg); padding: 2px 8px; border-radius: 4px; }
  .row { display: grid; align-items: center; column-gap: 14px; row-gap: 2px; padding: 6px 16px; min-height: 40px; border-bottom: 1px solid var(--sel); cursor: pointer; overflow-wrap: anywhere; }
  .row:hover { background: var(--lt); }
  .row.f, .row.f:hover { background: var(--sel); box-shadow: inset 3px 0 0 var(--ac); }
  .check, .info { grid-template-columns: 20px minmax(0, 1fr); }
  .mk { color: var(--g); text-align: center; }
  .mk:not(.ok) { color: var(--fgm); }
  .bad .mk { color: var(--r); }
  .check .tx { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
  .set { grid-template-columns: 130px minmax(0, 1fr) minmax(0, 0.8fr); }
  .nm { color: var(--fg2); }
  .val { color: var(--fg); }
  .tg { justify-self: start; min-width: 44px; height: 26px; padding: 0 10px; border: 1px solid var(--sel); border-radius: 4px; background: var(--bg); cursor: pointer; }
  .tg[aria-checked='true'] { color: var(--g); border-color: var(--g); }
  .in { width: 100%; min-width: 0; height: 28px; padding: 0 8px; border: 1px solid var(--ac); border-radius: 4px; background: var(--bg); }
  .hint { color: var(--fgd); font-size: 12.5px; }
  .note { grid-column: 2 / -1; color: var(--g); }
  .note.err { color: var(--r); }
  .project { grid-template-columns: 150px minmax(0, 1fr) 90px 90px; }
  .pname { font-weight: 500; display: flex; align-items: center; gap: 8px; min-width: 0; }
  .ic { flex: none; text-transform: uppercase; width: 26px; height: 26px; border-radius: 6px; display: flex; align-items: center; justify-content: center; font: 700 11px var(--mono); color: var(--bg); }
  .look { grid-column: 1 / -1; display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding-left: 34px; font-size: 12.5px; }
  .look .dim:not(:first-child) { margin-left: 10px; }
  .sw { width: 22px; height: 22px; padding: 0; border: 2px solid var(--dk); border-radius: 50%; background: var(--x); cursor: pointer; }
  .sw.auto { width: auto; padding: 0 8px; border-radius: 11px; border-color: var(--mu); background: var(--bg); font-size: 11.5px; line-height: 18px; }
  .sw[aria-pressed='true'] { outline: 2px solid var(--fg); outline-offset: 1px; }
  .letters { width: 52px; text-transform: none; }
  .said { color: var(--g); }
  .said.err { color: var(--r); }
  .repo, .base { color: var(--fg2); }
  .ex { color: var(--g); font-size: 12.5px; }
  .ex.no { color: var(--r); }
  @container (max-width: 1060px) { .body { padding: 8px 16px 14px; } }
  /* One column: the label, then its value and hint under it. */
  @container (max-width: 700px) {
    .body { padding: 8px 12px 12px; }
    .row { padding: 6px 12px; column-gap: 10px; }
    .set { grid-template-columns: minmax(0, 1fr); }
    .note { grid-column: 1; }
    .project { grid-template-columns: minmax(0, 1fr) auto; }
    .project .repo { grid-column: 1 / -1; grid-row: 2; }
    .project .base { grid-row: 3; }
    .project .ex { grid-row: 3; text-align: right; }
    .look { padding-left: 0; }
  }
  @container (max-height: 640px) { .body { padding-bottom: 10px; } }
</style>
