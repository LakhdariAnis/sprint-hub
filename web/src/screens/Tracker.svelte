<script lang="ts">
  // The Applications and Leads tabs of the Internship project (1006): rows of tracker.csv. Applications: forms and portals by deadline. Leads: every open row on a fit × chance grid. Both edit through PATCH /internship/tracker/<row>.
  import { tick } from 'svelte'
  import { inView } from '../scroll'
  import { say } from '../keys.svelte'
  import { CHANCES, applications, chanceOf, chanceStep, daysTo, edit, fitOf, leads, loadTracker, statuses, type Entry, type Tracker } from '../internship'
  import { internship } from '../store.svelte'

  let { kind }: { kind: 'apps' | 'leads' } = $props()
  let tracker = $state.raw<Tracker | null>(null)
  let failed = $state<string | null>(null)
  let all = $state(false) // `h`: dropped, rejected and closed rows too
  let at = $state<number | null>(null) // the selected row, by its place in tracker.csv: it stays selected when a new chance moves it in the list
  let cell = $state<{ fit: number; chance: string } | null>(null) // Leads: the grid cell the list is filtered to
  let detail = $state(false) // Applications: `enter` shows the row
  let menu = $state<number | null>(null) // `s`: the highlighted status
  let date = $state('')
  let box = $state<HTMLInputElement>()

  // Reads can overtake each other: an older one never replaces a newer one.
  let asked = 0
  let got = 0
  const load = () => {
    const n = ++asked
    return loadTracker().then((t) => n > got && ((got = n), (tracker = t), (failed = null)), (e: Error) => n > got && (failed = e.message))
  }
  $effect(() => {
    void internship.version
    load()
  })

  // `enter` on a reply (1009) leaves the row to select; its status may close it, so the closed rows show then.
  $effect(() => {
    const row = internship.row
    if (row === null || !tracker) return
    internship.row = null
    at = row
    all = true
    cell = null
  })

  const every = $derived(kind === 'apps' ? applications(tracker, all) : leads(tracker, all))
  const same = (e: Entry, c: { fit: number; chance: string }) => fitOf(e) === c.fit && chanceOf(e) === c.chance
  const list = $derived(cell ? every.filter((e) => same(e, cell!)) : every)
  const idx = $derived(Math.max(0, list.findIndex((e) => e.i === at)))
  const sel = $derived<Entry | undefined>(list[idx])
  const known = $derived(statuses(tracker))
  const today = new Date()

  // The date box shows the selected row's follow-up date, unless Anis is typing in it.
  $effect(() => {
    const s = sel
    if (document.activeElement !== box) date = s?.cells.follow_up_date ?? ''
  })

  export function move(d: number) {
    if (menu !== null) return void (menu = Math.max(0, Math.min(menu + d, known.length - 1)))
    const e = list[Math.max(0, Math.min(idx + d, list.length - 1))]
    if (e) at = e.i
  }
  const name = (e: Entry) => e.cells.company

  async function save(e: Entry, changes: Parameters<typeof edit>[1], said: string) {
    const why = await edit(e, changes)
    if (why) return say(`${name(e)}: ${why}`, true)
    await load() // first the row, then the word: the next key works from the new value
    say(`${name(e)}: ${said} (tracker.csv)`)
  }
  // ← better chance, → worse; the filter follows the row to its new cell.
  export async function chance(d: number) {
    if (kind !== 'leads' || menu !== null || !sel) return
    const to = chanceStep(chanceOf(sel), d)
    if (to === null) return say(`${name(sel)}: chance stays ${chanceOf(sel)}`)
    at = sel.i
    if (cell) cell = { fit: cell.fit, chance: to }
    await save(sel, { chance: to }, `chance → ${to}`)
  }
  // `s` opens the menu of the statuses the file uses; Enter sets one.
  export function status() {
    if (menu !== null) return void (menu = null)
    if (!sel) return say('Nothing selected', true)
    menu = Math.max(0, known.indexOf(sel.cells.status ?? ''))
  }
  const setStatus = (v: string) => {
    menu = null
    if (sel && v !== sel.cells.status) save(sel, { status: v }, `status → ${v}`)
  }
  export function follow() {
    if (!sel) return say('Nothing selected', true)
    detail = true
    menu = null
    setTimeout(() => (box?.focus(), box?.select()))
  }
  async function saveDate() {
    if (!sel) return
    if (!/^(\d{4}-\d{2}-\d{2})?$/.test(date)) return say('Follow-up date: write YYYY-MM-DD, empty clears it', true)
    box?.blur()
    if (date !== (sel.cells.follow_up_date ?? '')) await save(sel, { follow_up_date: date }, date ? `follow-up ${date}` : 'follow-up cleared')
  }
  export function open() {
    const link = sel?.cells.link ?? ''
    if (!/^https?:\/\//.test(link)) return say(sel ? `${name(sel)}: no link in the tracker` : 'Nothing selected', true)
    window.open(link, '_blank', 'noopener')
    say(`opened ${link.replace(/^https?:\/\//, '')}`)
  }
  export function enter() {
    if (menu !== null) return setStatus(known[menu])
    if (!sel) return
    if (kind === 'apps') detail = !detail
    else cell = cell ? null : { fit: fitOf(sel), chance: chanceOf(sel) }
  }
  // What Esc closes first: the menu, the row, the filter. False = nothing here, Esc goes back.
  export function escape() {
    if (menu !== null) return !(menu = null)
    if (detail && kind === 'apps') return !(detail = false)
    if (cell) return !(cell = null)
    return false
  }
  export function toggleAll() {
    all = !all
    say(all ? 'showing dropped, rejected and closed rows too' : 'hiding dropped, rejected and closed rows')
  }

  // The selected rows stay in view.
  $effect(() => {
    void [idx, list.length]
    inView('.trk .lr')
  })

  $effect(() => {
    if (menu !== null) tick().then(() => inView('.menu .opt'))
  })

  const STATUS: Record<string, string> = { new: 'var(--fg2)', drafted: 'var(--y)', planned: 'var(--b)', sent: 'var(--c)', processing: 'var(--g)', rejected: 'var(--r)', dropped: 'var(--fgm)', closed: 'var(--fgm)' }
  const CHANCE: Record<string, string> = { good: 'var(--g)', medium: 'var(--y)', 'low-med': 'var(--o)', low: 'var(--r)', '': 'var(--fgm)' }
  const colour = (s: string) => STATUS[s] ?? (s.startsWith('hold') ? 'var(--o)' : 'var(--fg2)')
  const FITS = $derived([5, 4, 3, 2, 1, ...(every.some((e) => fitOf(e) === 0) ? [0] : [])])
  const shown = (c: string) => c || '?'
  const hostOf = (l: string) => l.replace(/^https?:\/\//, '').replace(/\/$/, '')
  const days = (e: Entry) => daysTo(e.cells.deadline ?? '', today)
  const empty = $derived(failed ?? (!tracker ? '…' : all ? 'No rows.' : kind === 'apps' ? 'No open forms or portals. h shows the closed ones.' : 'No open leads. h shows the closed ones.'))
</script>

{#snippet pill(s: string)}<span class="chip" style="--x:{colour(s)}">{s || 'no status'}</span>{/snippet}
{#snippet chancePill(c: string)}<span class="chip" style="--x:{CHANCE[c]}">{shown(c)}</span>{/snippet}

{#snippet row(e: Entry)}
  <div class="hdrs">
    <span class="kv lo"><b>Role</b><span>{e.cells.role || '—'}{#if e.cells.country}{' '}({e.cells.country}){/if}</span></span>
    {#if e.cells.link}<span class="kv lo"><b>Link</b><span class="mono">{hostOf(e.cells.link)} <span class="kb">o</span></span></span>{/if}
    <span class="kv lo"><b>Deadline</b><span>{e.cells.deadline || 'none'}</span></span>
    <span class="kv lo"><b>Contact</b><span>{e.cells.contact || '—'}</span></span>
    <span class="kv lo"><b>Applied</b><span>{e.cells.date_applied || 'not yet'}</span></span>
    <span class="kv"><b>Follow-up</b><span class="fu"><input bind:this={box} bind:value={date} class="mono" placeholder="YYYY-MM-DD" aria-label="Follow-up date" onkeydown={(ev) => (ev.key === 'Enter' ? saveDate() : ev.key === 'Escape' && (box?.blur(), (date = e.cells.follow_up_date ?? '')))} /><span class="kb">f</span></span></span>
    <span class="kv"><b>Notes</b><span>{e.cells.notes || '—'}</span></span>
  </div>
{/snippet}

<div class="trk {kind}">
  {#if kind === 'apps'}
    <section class="pn f lst" aria-label="Forms and portals">
      <div class="ph">Forms and portals<span class="r">{list.length} {all ? 'rows' : 'open'}<span class="kb">h</span> all</span></div>
      <div class="th row"><span>Deadline</span><span>Company</span><span class="cc">Country</span><span>Status</span><span class="lk">Form</span></div>
      <div class="scroll">
        {#each list as e, i (e.i)}
          {@const d = days(e)}
          <!-- svelte-ignore a11y_click_events_have_key_events -->
          <div class="lr row tr" class:f={i === idx} role="button" tabindex="0" aria-label="{name(e)}, {e.cells.status}" onclick={() => ((at = e.i), (detail = true))}>
            <span class="dl">
              {#if e.cells.deadline}<b class:soon={d !== null && d < 40} class:past={d !== null && d < 0}>{e.cells.deadline}</b>{#if d !== null}<span class="mono dim">{d < 0 ? 'passed' : `${d} d`}</span>{/if}{:else}<span class="mono dim">no deadline</span>{/if}
            </span>
            <span class="co"><b>{name(e)}</b><span class="s">{e.cells.role}</span></span>
            <span class="cc mono">{e.cells.country}</span>
            <span>{@render pill(e.cells.status ?? '')}</span>
            <span class="lk mono">{#if e.cells.link}{hostOf(e.cells.link)} ↗{/if}</span>
          </div>
        {:else}
          <p class="dim pad">{empty}</p>
        {/each}
      </div>
    </section>
    {#if detail && sel}
      <section class="pn rd" aria-label="Row">
        <div class="ph">{name(sel)}<span class="r"><span class="kb">↵</span> close</span></div>
        <div class="body scroll">
          <div class="top">{@render pill(sel.cells.status ?? '')}{@render chancePill(chanceOf(sel))}<span class="mono dim">fit {fitOf(sel)}</span></div>
          {@render row(sel)}
          <p class="note"><span class="kb">s</span> status <span class="kb">f</span> follow-up date <span class="kb">o</span> open the form</p>
        </div>
      </section>
    {/if}
  {:else}
    <div class="lcol">
      <section class="pn gridp" aria-label="Fit × chance">
        <div class="ph">Fit × chance<span class="r"><span class="g">top left</span> = write first<span class="kb">↵</span> filter</span></div>
        <div class="grid">
          <span></span>
          {#each CHANCES as c (c)}<span class="h" style="color:{CHANCE[c]}">{shown(c)}</span>{/each}
          {#each FITS as f (f)}
            <span class="fit">fit {f || '?'}</span>
            {#each CHANCES as c (c)}
              {@const here = every.filter((e) => same(e, { fit: f, chance: c }))}
              <!-- svelte-ignore a11y_click_events_have_key_events -->
              <div class="cell" class:best={f >= 4 && (c === 'good' || c === 'medium')} class:f={cell ? cell.fit === f && cell.chance === c : !!sel && same(sel, { fit: f, chance: c })} role="button" tabindex="0" aria-label="fit {f || '?'}, chance {shown(c)}, {here.length}"
                onclick={() => ((cell = cell && cell.fit === f && cell.chance === c ? null : { fit: f, chance: c }), (at = here[0]?.i ?? at))}>
                {#each here as e (e.i)}<span class="pt" class:sel={e.i === sel?.i} style="--x:{CHANCE[c]}" title={name(e)}></span>{/each}
              </div>
            {/each}
          {/each}
        </div>
      </section>
      <section class="pn f lst" aria-label="Leads">
        <div class="ph">{cell ? `fit ${cell.fit || '?'} × chance ${shown(cell.chance)}` : 'Leads, best first'}<span class="r">{list.length} {all ? 'rows' : 'open'}<span class="kb">h</span> all</span></div>
        <div class="scroll">
          {#each list as e, i (e.i)}
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <div class="lr row tr" class:f={i === idx} role="button" tabindex="0" aria-label="{name(e)}, {e.cells.status}" onclick={() => (at = e.i)}>
              <span class="co"><b>{name(e)}</b><span class="s">{e.cells.role}</span></span>
              <span class="mono fit">{'●'.repeat(fitOf(e))}<span class="off">{'●'.repeat(5 - fitOf(e))}</span></span>
              <span>{@render chancePill(chanceOf(e))}</span>
              <span>{@render pill(e.cells.status ?? '')}</span>
            </div>
          {:else}
            <p class="dim pad">{cell ? 'No lead in this cell. ↵ shows all.' : empty}</p>
          {/each}
        </div>
      </section>
    </div>
    <section class="pn rd" aria-label="Lead">
      <div class="ph">Lead</div>
      {#if sel}
        <div class="body scroll">
          <h2>{name(sel)}</h2>
          <div class="top">{@render pill(sel.cells.status ?? '')}{@render chancePill(chanceOf(sel))}<span class="mono dim">fit {fitOf(sel)}</span></div>
          {@render row(sel)}
          <p class="note"><span class="kb">←</span><span class="kb">→</span> chance <span class="kb">s</span> status <span class="kb">f</span> follow-up <span class="kb">o</span> open link</p>
        </div>
      {:else}<p class="dim pad">Select a lead.</p>{/if}
    </section>
  {/if}
</div>

{#if menu !== null}
  <div class="back" role="presentation" onclick={() => (menu = null)}>
    <div class="menu" role="listbox" aria-label="Status of {sel ? name(sel) : ''}" tabindex="-1" onclick={(ev) => ev.stopPropagation()} onkeydown={() => {}}>
      <div class="mh">Status of <b>{sel ? name(sel) : ''}</b><span class="kb">↵</span></div>
      {#each known as s, i (s)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="opt" class:f={i === menu} role="option" aria-selected={i === menu} tabindex="-1" onclick={() => setStatus(s)}>{@render pill(s)}{#if s === sel?.cells.status}<span class="dim">now</span>{/if}</div>
      {/each}
    </div>
  </div>
{/if}

<style>
  .trk { flex: 1; min-height: 0; padding: 8px 28px 22px; display: grid; gap: 20px; align-items: stretch; }
  .trk.apps { grid-template-columns: minmax(0, 1fr); }
  .trk.apps:has(.rd) { grid-template-columns: minmax(0, 1fr) 380px; }
  .trk.leads { grid-template-columns: minmax(0, 1fr) 380px; }
  .dim { color: var(--fgm); }
  .pad { padding: 12px 16px; margin: 0; }
  .scroll { overflow-y: auto; min-height: 0; flex: 1; }
  .lst { min-height: 0; }
  .lcol { display: flex; flex-direction: column; gap: 14px; min-height: 0; min-width: 0; }
  .lcol .lst { flex: 1; }
  .row { padding: 8px 14px; display: grid; align-items: center; gap: 12px; cursor: pointer; min-width: 0; }
  .row:hover { background: var(--lt); }
  .row.f:hover { background: var(--sel); }
  .apps .row { grid-template-columns: 150px minmax(0, 1fr) 70px 110px minmax(0, 190px); }
  .leads .row { grid-template-columns: minmax(0, 1fr) 70px 80px 100px; }
  .th { cursor: default; min-height: 32px; padding-top: 0; padding-bottom: 0; font: 11px var(--mono); letter-spacing: 0.08em; text-transform: uppercase; color: var(--fgm); background: var(--bg); border-bottom: 1px solid var(--sel); flex: none; }
  .th:hover { background: var(--bg); }
  .th span { font: inherit; color: inherit; }
  .dl { display: flex; flex-direction: column; font-size: 13px; }
  .dl b { font: 700 12.5px var(--mono); }
  .dl b.soon { color: var(--o); }
  .dl b.past { color: var(--r); }
  .dl .dim { font-size: 11px; }
  .co { display: flex; flex-direction: column; min-width: 0; }
  .co b, .co .s { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .co b { font-weight: 600; }
  .cc, .lk { font-size: 12px; color: var(--fg2); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .lk { color: var(--ac); }
  .fit { font-size: 11px; white-space: nowrap; }
  .off { color: var(--mu); }
  .g { color: var(--g); }
  .ph .r .kb { margin-left: 6px; }
  .body { padding: 14px 18px; display: flex; flex-direction: column; gap: 12px; }
  h2 { margin: 0; font-size: 17px; font-weight: 600; overflow-wrap: anywhere; }
  .top { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
  .hdrs { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 4px 12px; font-size: 13px; color: var(--fg); overflow-wrap: anywhere; }
  .kv { display: contents; }
  .hdrs b { color: var(--fgm); font: 12.5px var(--mono); font-weight: 400; }
  .fu { display: flex; align-items: center; gap: 8px; }
  .fu input { width: 120px; font-size: 12.5px; background: var(--dkr); color: var(--fg); border: 1px solid var(--sel); border-radius: 5px; padding: 2px 6px; }
  .fu input:focus { outline: none; border-color: var(--ac); }
  .note { margin: 0; font-size: 12.5px; color: var(--fg2); }
  /* grid */
  .grid { display: grid; grid-template-columns: auto repeat(5, minmax(0, 1fr)); gap: 6px; padding: 12px 14px; align-items: stretch; }
  .grid .h { font: 11px var(--mono); letter-spacing: 0.08em; text-transform: uppercase; text-align: center; align-self: end; }
  .grid .fit { font: 12px var(--mono); color: var(--fg2); display: flex; align-items: center; }
  .cell { min-height: 34px; border: 1px solid var(--sel); border-radius: 8px; background: var(--bg); display: flex; flex-wrap: wrap; gap: 5px; align-content: center; justify-content: center; padding: 4px; cursor: pointer; }
  .cell.best { background: color-mix(in srgb, var(--g) 9%, var(--bg)); }
  .cell.f { outline: 2px solid var(--fg); outline-offset: 1px; }
  .pt { width: 12px; height: 12px; border-radius: 50%; background: var(--x, var(--fg2)); border: 2px solid transparent; }
  .pt.sel { border-color: var(--fg); box-shadow: 0 0 0 2px var(--dkr); }
  /* status menu */
  .back { position: fixed; inset: 0; background: color-mix(in srgb, var(--bg) 70%, transparent); display: grid; place-items: center; z-index: 20; padding: 16px; }
  .menu { background: var(--dkr); border: 2px solid var(--ac); border-radius: 10px; width: min(300px, 100%); max-height: 80vh; overflow-y: auto; box-shadow: 0 20px 60px rgb(0 0 0 / 0.5); }
  .mh { display: flex; align-items: center; gap: 6px; padding: 12px 14px; color: var(--fg2); font-size: 13px; border-bottom: 1px solid var(--sel); }
  .mh .kb { margin-left: auto; }
  .opt { display: flex; align-items: center; justify-content: space-between; padding: 8px 14px; cursor: pointer; }
  .opt:hover { background: var(--lt); }
  .opt.f { background: var(--sel); box-shadow: inset 3px 0 0 var(--ac); }
  /* Half screen: the lead's row goes under the list, the columns lose what is least needed. */
  @container (max-width: 1060px) {
    .trk { padding: 8px 16px 14px; gap: 12px; }
    .trk.apps:has(.rd) { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) minmax(0, 46%); }
    .trk.leads { grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr) auto; }
    .trk.leads .rd .ph, .trk.leads .rd h2, .trk.leads .rd .note, .trk.leads .rd .top, .trk.leads .kv.lo { display: none; }
    .trk.leads .rd .body { padding: 10px 14px; gap: 6px; }
    .lcol { gap: 8px; }
    .apps .row { grid-template-columns: 112px minmax(0, 1fr) 100px; }
    .apps .row .cc, .apps .row .lk { display: none; }
    .leads .row { grid-template-columns: minmax(0, 1fr) 72px 96px; min-height: 40px; padding: 4px 12px; }
    .leads .row > :nth-child(2) { display: none; }
    .cell { min-height: 24px; }
    .gridp .ph { height: 28px; }
    .grid { gap: 4px; padding: 8px; }
    .ph .r .g { display: none; }
  }
</style>
