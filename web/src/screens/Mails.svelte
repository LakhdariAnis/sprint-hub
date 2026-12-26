<script lang="ts">
  // The Mails tab of the Internship project (1005): the folders of outreach/, a list, and the mail. The hub never sends: `c` copies the command, Anis runs it, `s` says he did.
  // The Replies folder (1009) also lists the check-replies suggestions as cards: `y` confirms one (the tracker row changes), `n` skips it, `enter` opens its row.
  // `r` starts today's check-replies step, or opens it when it has started (1115).
  import { inView } from '../scroll'
  import Markdown from '../Markdown.svelte'
  import Copy from '../Copy.svelte'
  import { say } from '../keys.svelte'
  import { FOLDERS, answer, checkReplies, companyOf, dayOf, loadMail, loadMails, loadReplies, loadTracker, mark, readable, type Mail, type Replies, type Reply, type Tracker } from '../internship'
  import { fade } from 'svelte/transition'
  import { ms } from '../motion'
  import { internship } from '../store.svelte'

  let { project, onrow }: { project: string; onrow: (row: number) => void } = $props()
  let mails = $state.raw<Mail[] | null>(null)
  let replies = $state.raw<Replies | null>(null)
  let tracker = $state.raw<Tracker | null>(null)
  let failed = $state<string | null>(null)
  // Enter on the @ item of Now says which folder to open on (1010); read once, then forgotten.
  let fi = $state(Math.max(FOLDERS.findIndex((f) => f.id === internship.go), 0))
  let mi = $state(0)

  // Read when the tab opens and after every `internship` event (a mail moved, a row changed).
  const load = () =>
    Promise.all([loadMails(), loadTracker(), loadReplies()]).then(
      ([m, t, r]) => ((mails = m), (tracker = t), (replies = r), (failed = null)),
      (e: Error) => (failed = e.message),
    )
  $effect(() => {
    void internship.version
    load()
  })

  // Suggestions: open ones first, then what was answered today (they leave the open list when answered).
  const today = $derived(dayOf())
  const open = $derived((replies?.replies ?? []).filter((r) => r.state === 'open'))
  const done = $derived((replies?.replies ?? []).filter((r) => r.state !== 'open' && r.answered === today))
  const inFolder = (id: string) => (mails ?? []).filter((m) => m.folder === id)
  const count = (id: string) => inFolder(id).length + (id === 'replies' ? open.length : 0)
  const folder = $derived(FOLDERS[fi])
  type Item = { reply: Reply; mail?: undefined } | { mail: Mail; reply?: undefined }
  const items = $derived<Item[]>(
    folder.id === 'replies'
      ? [...open.map((reply) => ({ reply })), ...inFolder('replies').map((mail) => ({ mail })), ...done.map((reply) => ({ reply }))]
      : inFolder(folder.id).map((mail) => ({ mail })),
  )
  const at = $derived(Math.min(mi, items.length - 1))
  const item = $derived(items[at])
  const sel = $derived(item?.mail)
  const reply = $derived(item?.reply)
  // The list has no body: the selected mail is read on its own, again when its folder or text may have changed.
  let full = $state.raw<Mail | null>(null)
  $effect(() => {
    const m = sel
    void internship.version
    if (!m) return void (full = null)
    let live = true
    loadMail(m).then((d) => live && (full = d), () => live && (full = null))
    return () => (live = false)
  })
  const detail = $derived(full && sel && full.file === sel.file && full.folder === sel.folder ? full : null)

  // j k walk the list; h l the folders (the first one's left and the last one's right stay).
  export const move = (d: number) => (mi = Math.max(0, Math.min(mi + d, items.length - 1)))
  export const step = (d: number) => ((fi = Math.max(0, Math.min(fi + d, FOLDERS.length - 1))), (mi = 0))

  const name = (m: Mail) => companyOf(m, tracker)
  async function act(what: 'checked' | 'sent', at: string, text: (co: string) => string) {
    if (folder.id !== at) return say(`${what === 'checked' ? 'y' : 's'} works in ${FOLDERS.find((f) => f.id === at)!.name}`, true)
    if (!sel) return say('Nothing selected', true)
    const co = name(sel)
    const why = await mark(sel, what)
    if (why) return say(why, true)
    say(text(co))
    load()
  }
  // `y` in Replies confirms the selected suggestion, `n` skips it; hubd refuses one whose row changed since (409).
  async function reply_(what: 'confirm' | 'skip') {
    if (!reply) return say(folder.id === 'replies' ? 'Select a suggestion' : `${what === 'confirm' ? 'y' : 'n'} works in Replies`, true)
    if (reply.state !== 'open') return say(`${reply.company}: ${reply.state} already`, true)
    const why = await answer(reply, what)
    if (why) return say(`${reply.company}: ${why}`, true)
    say(what === 'confirm' ? `${reply.company}: status ${reply.old} → ${reply.new}, confirmed (tracker.csv)` : `${reply.company}: suggestion skipped`)
    load()
  }
  export const skip = () => reply_('skip')
  let checking = false // a second `r` while the first is on its way does nothing
  export async function check() {
    if (checking) return
    checking = true
    const got = await checkReplies(project)
    checking = false
    if ('why' in got) return say(`Check replies: ${got.why}`, true)
    location.hash = got.hash
  }
  export const inReplies = () => folder.id === 'replies'
  // `enter` on a suggestion opens its tracker row (Leads).
  export function enter() {
    if (reply) onrow(reply.row)
  }
  export const checked = () => (folder.id === 'replies' ? reply_('confirm') : act('checked', 'to-check', (co) => `${co}: moved to to-send/, tracker drafted → planned`))
  export const sent = () => act('sent', 'to-send', (co) => `${co}: moved to sent/`)
  export async function copy() {
    if (folder.id !== 'to-send') return say('c works in To send', true)
    const cmd = detail?.command || sel?.command
    if (!cmd) return say('Nothing selected', true)
    try {
      await navigator.clipboard.writeText(cmd)
      say('copied, the hub never sends: run it in a terminal, then press s')
    } catch {
      say('Cannot copy: select the command and copy it by hand', true)
    }
  }

  $effect(() => void ((internship.folder = folder.id), (internship.go = '')))

  // The selected rows stay in view.
  $effect(() => {
    void [fi, mi, items.length]
    // The folders are a short fixed column: only the mail list jumps to its top and end.
    for (const el of document.querySelectorAll('.mails .fl .lr.f')) el.scrollIntoView({ block: 'nearest' })
    inView('.mails .list .lr')
  })

  const hot = (id: string, n: number) => (id === 'replies' ? open.length : n) > 0 && id !== 'sent'
</script>

<div class="mails">
  <section class="pn fold" aria-label="Folders">
    <div class="ph">Folders<span class="r"><span class="kb">h</span><span class="kb">l</span></span></div>
    <div class="fl">
      {#each FOLDERS as f, i (f.id)}
        {@const n = count(f.id)}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="lr row" class:f={i === fi} role="button" tabindex="0" aria-label="{f.name}, {n}" aria-pressed={i === fi} onclick={() => ((fi = i), (mi = 0))}>
          <span class="fn"><span>{f.name}</span><span class="c" class:hot={hot(f.id, n)}>{n}</span></span>
          <span class="s mono path">outreach/{f.id}/</span>
        </div>
      {/each}
    </div>
    <button class="btn chk" type="button" onclick={check}><span class="kb">r</span> Check replies</button>
  </section>

  <section class="pn list f" aria-label={folder.name}>
    <div class="ph">{folder.name}<span class="r">{items.length}</span></div>
    <div class="scroll">
      {#if folder.id === 'replies'}
        {#each replies?.errors ?? [] as e (e.file)}
          <p class="err" role="alert"><span class="mono">replies/{e.file}:{e.line}</span> {e.error}<br /><span class="dim">None of its suggestions is shown until the line is fixed.</span></p>
        {/each}
      {/if}
      {#each items as it, i (it.reply ? it.reply.id : it.mail.folder + it.mail.file)}
        {#if it.reply && it.reply.state !== 'open' && !(items[i - 1]?.reply && items[i - 1].reply!.state !== 'open')}<div class="dh">Done today</div>{/if}
        <!-- svelte-ignore a11y_click_events_have_key_events -->
        <div class="lr row" class:f={i === at} class:dn={it.reply && it.reply.state !== 'open'} role="button" tabindex="0" onclick={() => (mi = i)} in:fade={{ duration: ms() }}>
          {#if it.reply}
            {@const r = it.reply}
            <span class="t"><b>{r.company}</b><span class="mono when">{r.date}</span></span>
            <span class="s from">{r.sender}</span>
            <span class="s">{r.says}</span>
            <span class="chg"><span class="chip">{r.old}</span> → <span class="chip">{r.new}</span>{#if r.state !== 'open'}<span class="ans">{r.state}</span>{/if}</span>
          {:else}
            {@const m = it.mail}
            <span class="t"><b>{name(m)}</b>{#if m.followup}<span class="chip">follow-up</span>{/if}</span>
            <span class="s">{m.subject}</span>
          {/if}
        </div>
      {:else}
        <p class="dim pad">{failed ?? (mails ? folder.empty : '…')}</p>
      {/each}
    </div>
  </section>

  <section class="pn read" aria-label="Mail">
    <div class="ph">Mail<span class="r">{#if sel}<span class="mono">{sel.folder}/{sel.file}</span>{:else if reply}<span class="mono">replies/{reply.file}:{reply.line}</span>{/if}</span></div>
    {#if reply}
      <div class="rd scroll">
        <h2>{reply.company}</h2>
        <div class="hdrs">
          <b>From</b><span>{reply.sender}</span>
          <b>Date</b><span>{reply.date}</span>
          <b>Tracker</b><span>row {reply.row + 1}{#if reply.follow_up_date}, follow-up {reply.follow_up_date}{/if}</span>
        </div>
        <div class="sug" class:sdn={reply.state !== 'open'}>
          <div class="lb">SUGGESTED</div>
          <div>status <span class="chip">{reply.old}</span> → <span class="chip">{reply.new}</span>{#if reply.follow_up_date}, follow-up date {reply.follow_up_date}{/if}</div>
          <p class="says">{reply.says}</p>
          {#if reply.state === 'open'}
            <div class="acts">
              <button class="btn pri" type="button" onclick={checked}><span class="kb">y</span> Confirm: change the tracker</button>
              <button class="btn" type="button" onclick={skip}><span class="kb">n</span> Skip</button>
              <button class="btn" type="button" onclick={enter}><span class="kb">↵</span> Open the tracker row</button>
            </div>
          {:else}
            <p class="note">{reply.state} {reply.answered}. <button class="btn" type="button" onclick={enter}><span class="kb">↵</span> Open the tracker row</button></p>
          {/if}
        </div>
        <p class="note">Nothing changes until you confirm. Skip leaves the tracker as it is. Both write a <span class="mono">- done:</span> line in the replies file.</p>
      </div>
    {:else if sel}
      <div class="rd scroll">
        <h2>{sel.subject}</h2>
        <div class="hdrs">
          <b>To</b><span>{sel.to}</span>
          <b>Attachments</b><span>{sel.attachments.length ? sel.attachments.map((a) => a.split('/').pop()).join(', ') : 'none'}</span>
        </div>
        <div class="bd">{#if detail}<Markdown text={readable(detail.body ?? '')} />{:else}<span class="dim">…</span>{/if}</div>
        {#if folder.id === 'to-send'}
          <div>
            <div class="lb">SEND COMMAND</div>
            <div class="cmd mono"><span>{sel.command}</span><Copy text={sel.command} label="send command" /></div>
          </div>
        {/if}
        <div class="acts">
          {#if folder.id === 'to-check'}
            <button class="btn pri" type="button" onclick={checked}><span class="kb">y</span> Checked: move to To send</button>
          {:else if folder.id === 'to-send'}
            <button class="btn pri" type="button" onclick={copy}><span class="kb">c</span> Copy send command</button>
            <button class="btn" type="button" onclick={sent}><span class="kb">s</span> I sent it: mark sent</button>
          {/if}
        </div>
        <p class="note">
          {#if folder.id === 'to-check'}Checked moves the file to <span class="mono">to-send/</span> and sets its tracker row <span class="chip">drafted</span> → <span class="chip">planned</span>.
          {:else if folder.id === 'to-send'}The hub never sends. Copy the command, run it in a terminal, then press <span class="kb">s</span>: the file moves once <span class="mono">sent-log.csv</span> has it.
          {:else if folder.id === 'sent'}Sent: <span class="mono">sent-log.csv</span> has it.{/if}
        </p>
      </div>
    {:else}
      <p class="dim pad">Select a mail.</p>
    {/if}
  </section>
</div>

<style>
  .mails { flex: 1; min-height: 0; padding: 8px 28px 22px; display: grid; grid-template-columns: 210px minmax(0, 360px) minmax(0, 1fr); gap: 20px; align-items: stretch; }
  .dim { color: var(--fgd); }
  .pad { padding: 12px 16px; margin: 0; }
  .scroll { overflow-y: auto; min-height: 0; }
  .row { cursor: pointer; padding: 8px 14px; display: flex; flex-direction: column; justify-content: center; gap: 2px; min-width: 0; }
  .row:hover { background: var(--lt); }
  .row.f:hover { background: var(--sel); }
  .fn { display: flex; align-items: center; gap: 10px; }
  .fn .c { margin-left: auto; font: 12px var(--mono); color: var(--fg2); }
  .fn .c.hot { color: var(--bg); background: var(--y); border-radius: 10px; padding: 0 8px; font-weight: 700; }
  .path { font-size: 11.5px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .row.dn { opacity: 0.55; }
  .dh { padding: 10px 14px 4px; font: 11px var(--mono); letter-spacing: 0.08em; color: var(--fgm); border-top: 1px solid var(--sel); }
  .when { margin-left: auto; font-size: 11px; color: var(--fgm); }
  .chg { display: flex; align-items: center; gap: 6px; font-size: 12.5px; }
  .ans { margin-left: auto; font: 11px var(--mono); color: var(--g); }
  .err { margin: 8px 14px; padding: 8px 10px; border: 1px solid var(--r); border-radius: 6px; font-size: 12.5px; color: var(--r); overflow-wrap: anywhere; }
  .err .dim { color: var(--fg2); }
  .sug { border: 1px solid var(--y); border-radius: 8px; padding: 10px 12px; background: color-mix(in srgb, var(--y) 8%, var(--dk)); font-size: 13px; display: flex; flex-direction: column; gap: 8px; }
  .sug.sdn { border-color: var(--sel); background: var(--dk); }
  .says { margin: 0; font-size: 14px; }
  .t { display: flex; align-items: center; gap: 8px; min-width: 0; }
  .t b { font-weight: 600; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; flex: 1; }
  .row .s { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .rd { padding: 16px 20px; display: flex; flex-direction: column; gap: 12px; }
  h2 { margin: 0; font-size: 17px; font-weight: 600; line-height: 1.35; overflow-wrap: anywhere; }
  .hdrs { display: grid; grid-template-columns: auto 1fr; gap: 2px 12px; font: 12.5px var(--mono); color: var(--fg2); overflow-wrap: anywhere; }
  .hdrs b { color: var(--fgm); font-weight: 400; }
  .bd { border-top: 1px solid var(--sel); padding-top: 12px; font-size: 14px; }
  .lb { font: 11px var(--mono); letter-spacing: 0.08em; color: var(--fgm); margin-bottom: 4px; }
  .cmd { display: flex; align-items: flex-start; gap: 10px; font-size: 12.5px; background: var(--dkr); border: 1px solid var(--sel); border-radius: 6px; padding: 8px 10px; color: var(--g); overflow-wrap: anywhere; }
  .cmd span { flex: 1; min-width: 0; }
  .acts { display: flex; flex-wrap: wrap; gap: 8px; }
  .acts:empty { display: none; }
  .btn { height: 34px; padding: 0 12px; border-radius: 7px; display: inline-flex; align-items: center; gap: 8px; font: inherit; font-size: 13px; color: var(--fg); border: 1px solid var(--mu); background: var(--lt); cursor: pointer; }
  .btn.pri { background: var(--ac); border-color: var(--ac); color: var(--bg); font-weight: 500; }
  .btn.pri .kb { background: var(--bg); color: var(--ac); }
  .chk { margin: 10px; }
  .note { margin: 0; font-size: 12.5px; color: var(--fg2); }
  .note:empty { display: none; }
  /* Half screen: the folders become one row of four above the list and the mail. */
  @container (max-width: 1060px) {
    .mails { grid-template-columns: minmax(0, 250px) minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); gap: 12px; padding: 8px 16px 14px; }
    .fold { grid-column: 1 / -1; }
    .fold .ph { display: none; }
    .chk { margin: 6px; }
    .fl { display: flex; }
    .fl .row { flex: 1; border-right: 1px solid var(--sel); border-bottom: 0; min-height: 40px; }
    .fl .row .s { display: none; }
  }
  @container (max-width: 600px) {
    .mails { grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 36%) minmax(0, 1fr); padding: 4px 12px 10px; gap: 8px; }
    .rd { padding: 10px 14px; gap: 8px; }
    .from { display: none; }
    .mails { grid-template-rows: auto minmax(0, 44%) minmax(0, 1fr); }
  }
</style>
