<script lang="ts">
  import AccountTag from '../AccountTag.svelte'
  import { appear } from '../motion'
  import { untrack } from 'svelte'
  import { stop as stopChat } from '../chat.svelte'
  import Header from '../Header.svelte'
  import { COLORS, form, pickMove, send, type Card } from '../accounts.svelte'
  import { saved } from '../chat.svelte'
  import { accountOf } from '../store.svelte'
  import { hub, tintOf } from '../hub.svelte'
  import { ask, say, useKeys } from '../keys.svelte'
  import { loadNow, now as view } from '../now.svelte'
  import { stepHash } from '../palette'
  import ProjectIcon from '../ProjectIcon.svelte'
  import { inView } from '../scroll'
  import { stopStep } from '../steps'
  import { key as stepKey, steps } from '../store.svelte'
  import { rowsOf, type Item, type Row } from '../takes'
  import { LEVEL, shownOf, startsOf, type Limit } from '../usage'

  let now = $state(Date.now())
  // An older hubd has no /resources.
  let missing = $state(false)
  // Asking says "somebody looks" for 30 s: hubd then measures every 2 s and sends `resources` events.
  async function look() {
    now = Date.now()
    if (document.hidden) return
    try {
      const r = await fetch('/resources')
      missing = r.status === 404
      if (r.ok) hub.resources = (await r.json()) ?? hub.resources
      await Promise.all([loadNow(), loadCards()])
    } catch {
      // hubd down: the frame says so
    }
  }
  // Every account with its projects and chats (GET /accounts, 1707); again when its numbers or the list change.
  let cards = $state<Card[] | null>(null)
  async function loadCards() {
    const r = await fetch('/accounts')
    if (r.ok) cards = (await r.json()).accounts
  }
  let comments = false
  $effect(() => {
    void hub.usage
    untrack(() => loadCards().catch(() => {}))
  })
  // The card under the cursor, by name; null: the cursor is in the list below.
  let on = $state<string | null>(null)
  const card = $derived(cards?.find((c) => c.account === on))
  const cardName = (c: Card) => c.title || c.account
  function move(d: number) {
    if (!cards?.length) return select(at + d)
    if (card) {
      const i = cards.indexOf(card) + d
      on = cards[Math.max(0, i)]?.account ?? null
    } else if (d < 0 && at === 0) on = cards[cards.length - 1].account
    else select(at + d)
  }
  $effect(() => {
    if (on) inView('.accs .acc.f')
  })

  const done = (line: string) => (say(line), loadCards().catch(() => {}))
  const failed = (e: Error) => say(e.message, true)
  const lost = () => (comments ? ' hub.toml has comments: this change loses them.' : '')
  async function withComments(open: () => void) {
    comments = (await send('/accounts', 'GET').catch((): Record<string, any> => ({}))).comments ?? false
    open()
  }
  const add = () =>
    withComments(() =>
      form({
        title: 'Add a Claude account',
        text: `A terminal opens for its login. Leave the folder empty for a new one, or name one that is there.${lost()}`,
        yes: 'Add',
        fields: [{ name: 'name', label: 'Name (small letters)', value: '' }, { name: 'folder', label: 'Folder (optional)', value: '' }],
        run: (v) =>
          void send('/accounts', 'POST', { name: v.name.trim(), ...(v.folder.trim() && { folder: v.folder.trim() }) }).then((r) => {
            on = r.account
            r.problem ? say(`${r.account} is added, but no terminal opened: ${r.problem}`, true) : done(`${r.account} is added`)
            loadCards()
          }, failed),
      }),
    )
  const login = (c: Card) => void send(`/accounts/${c.account}/login`, 'POST').then(() => done(`A terminal opens: log in to ${cardName(c)} there`), failed)
  const edit = (c: Card) =>
    withComments(() =>
      form({
        title: `Title and colour of ${c.account}`,
        text: `The name stays.${lost()}`,
        yes: 'Save',
        fields: [
          { name: 'title', label: 'Title (empty: its name)', value: c.title ?? '' },
          { name: 'color', label: 'Colour', value: c.color ?? '', options: [['', 'none'], ...COLORS.map((v): [string, string] => [v, { ac: 'accent', y: 'yellow', o: 'orange', g: 'green', m: 'magenta', r: 'red' }[v]!])] },
        ],
        run: (v) => void send(`/accounts/${c.account}`, 'PATCH', { title: v.title.trim() || null, color: v.color || null }).then(() => done(`${c.account} is saved`), failed),
      }),
    )
  const takeOut = (c: Card) =>
    withComments(() =>
      ask({
        title: `Take ${c.account} out?`,
        text: `It leaves the list. Its folder ${c.folder} and its chats stay.${lost()}`,
        yes: 'Take out',
        run: () => void send(`/accounts/${c.account}`, 'DELETE').then((r) => ((on = null), done(r.text)), failed),
      }),
    )
  const chatTitle = (id: string) => saved.list?.find((c) => c.id === id)?.title || 'New chat'
  // Its projects and chats, one to go to.
  function inside(c: Card) {
    const to: [string, string, string][] = [
      ...c.projects.map((p): [string, string, string] => [hub.names[p] ?? p, 'project', `#/projects/${encodeURIComponent(p)}`]),
      ...c.open.map((id): [string, string, string] => [`${chatTitle(id)} (${id.slice(0, 4)})`, 'chat', `#/chat/${id}`]),
    ]
    if (!to.length) return say(`${cardName(c)} has no project and no open chat`)
    ask({ title: cardName(c), text: 'Its projects and open chats:', yes: to[0][0], choices: to.map((t) => t[0]), hints: to.map((t) => t[1]), run: (name) => (location.hash = to.find((t) => t[0] === name)![2]) })
  }

  $effect(() => {
    untrack(look)
    const t = setInterval(look, 10_000)
    return () => clearInterval(t)
  })

  const res = $derived(hub.resources)
  // The biggest project starts unfolded (the picture of 1501).
  let open = $state<Set<string> | null>(null)
  $effect(() => {
    if (!open && res?.projects.length) open = new Set([`p:${res.projects[0].project ?? ''}`])
  })
  // The order stays while he moves in the list, and 10 s after his last key.
  let order = $state.raw<string[] | null>(null)
  let release: ReturnType<typeof setTimeout>
  $effect(() => () => clearTimeout(release))
  const rows = $derived(res ? rowsOf(res, open ?? new Set(), order) : [])
  function hold() {
    order ??= rows.map((r) => r.key)
    clearTimeout(release)
    release = setTimeout(() => (order = null), 10_000)
  }

  // The selected row by key; when it is gone, the row now in its place.
  let sel = $state({ key: null as string | null, at: 0 })
  const at = $derived.by(() => {
    const i = rows.findIndex((r) => r.key === sel.key)
    return i >= 0 ? i : sel.key === null ? 0 : Math.max(0, Math.min(sel.at, rows.length - 1))
  })
  function select(i: number) {
    on = null
    hold()
    const n = Math.max(0, Math.min(rows.length - 1, i))
    if (rows[n]) sel = { key: rows[n].key, at: n }
  }
  $effect(() => {
    void [rows[at]?.key, at]
    inView('.tree .ur')
  })

  function fold(r: Row | undefined) {
    if (!r || r.open === null) return
    hold()
    sel = { key: r.key, at }
    const next = new Set(open)
    if (!next.delete(r.key)) next.add(r.key)
    open = next
  }

  const projectName = (p: string | null) => (p === null ? 'no project' : (hub.names[p] ?? p))
  const nameOf = (i: Item) => (i.kind === 'step' ? `${i.id} ${i.title}` : i.title)
  function go(r: Row | undefined) {
    if (!r) return
    if (r.kind === 'item' && r.item.kind === 'step' && r.project) location.hash = stepHash(r.project, r.item.id)
    else if (r.kind === 'item' && r.item.kind === 'chat') location.hash = `#/chat/${r.item.id}`
    else if (r.kind === 'item' && r.project) location.hash = `#/projects/${encodeURIComponent(r.project)}`
    else if (r.kind === 'project' && r.group.project) location.hash = `#/projects/${encodeURIComponent(r.group.project)}`
    else if (r.kind === 'program') say('A program has no page: Enter on its run or chat opens that')
  }

  function stop(r: Row | undefined) {
    if (!r) return
    if (r.kind === 'other') return say('Not started by hubd: it cannot be stopped from here', true)
    if (r.kind !== 'item' || r.item.kind === 'job') return say('Only a run or a chat can be stopped: move to its row', true)
    const { item, project } = r
    if (item.kind === 'step' && !project) return
    ask({
      title: `Stop ${item.kind === 'step' ? `step ${item.id}` : 'this chat'}?`,
      text:
        item.kind === 'step'
          ? `${item.title}: Claude ends, with all it started. What it wrote stays, and starting the step goes on in the same chat. A bulk run it is in stops too.`
          : `${item.title}: Claude ends, with all it started. The next message goes on in the same chat.`,
      yes: 'Stop',
      run: () =>
        void (item.kind === 'step' ? stopStep(project!, item.id) : stopChat(item.id)).then(
          () => (say(`Stopped: ${nameOf(item)}`), look()),
          (e: Error) => say(e.message, true),
        ),
    })
  }

  // `M` on a run or a chat: on in another account.
  function moveRow(r: Row | undefined) {
    if (r?.kind !== 'item' || r.item.kind === 'job' || (r.item.kind === 'step' && !r.project)) return say('Only a step or a chat can move: move to its row', true)
    const { item, project } = r
    if (item.kind === 'step') pickMove({ project: project!, step: item.id }, steps[stepKey(project!, item.id)]?.account ?? accountOf(project!))
    else pickMove({ chat: item.id }, saved.list?.find((c) => c.id === item.id)?.account ?? (project ? accountOf(project) : 'claude'))
  }

  // On a card: n add, l log in, e title and colour, x take out, ↵ its projects and chats. Elsewhere n stays New chat.
  useKeys({
    j: () => move(1),
    k: () => move(-1),
    ' ': () => !card && fold(rows[at]),
    Enter: () => (card ? inside(card) : go(rows[at])),
    x: () => (card ? takeOut(card) : stop(rows[at])),
    M: () => !card && moveRow(rows[at]),
    get n() { return card ? add : undefined },
    get l() { return card ? () => login(card) : undefined },
    get e() { return card ? () => edit(card) : undefined },
  })

  const gb = (n: number | null) => (n === null ? '–' : `${n.toFixed(1)} GB`)
  const pct = (n: number | null) => (n === null ? '–' : `${Math.round(n)} %`)
  const part = (n: number | null, of: number | null) => (n === null || !of ? 0 : Math.min((100 * n) / of, 100))
  const what = (r: Row) => {
    if (r.kind === 'other') return 'browser, desktop, other programs'
    if (r.kind === 'project') {
      const n = (kind: Item['kind'], one: string) => {
        const c = r.group.items.filter((i) => i.kind === kind).length
        return c ? `${c} ${one}${c > 1 ? 's' : ''}` : ''
      }
      return [n('step', 'step'), n('chat', 'chat'), n('job', 'job')].filter(Boolean).join(', ')
    }
    if (r.kind !== 'item') return ''
    if (r.item.kind !== 'step') return r.item.kind
    const tasks = r.project ? steps[stepKey(r.project, r.item.id)]?.tasks : undefined
    return tasks?.length ? `${tasks.filter((t) => t.state === 'done').length} of ${tasks.length} tasks` : ''
  }
</script>

{#snippet limit(name: string, l: Limit | null)}
  <span>{name}</span>
  {#if l}
    <span class="um {LEVEL[l.level]}"><i style="width:{Math.min(l.percent, 100)}%"></i></span><b>{l.percent} %</b><span class="new">{l.resets_at ? `new ${startsOf(l, now)}` : ''}</span>
  {:else}
    <span class="nk">not known</span>
  {/if}
{/snippet}

{#snippet stat(name: string, value: string, unit: string, warn = false)}
  <div><span>{name}</span><b class:warn>{value}</b><span>{unit}</span></div>
{/snippet}

<div class="page">
  <Header>
    {#snippet crumb()}This PC and Claude{/snippet}
    Usage
  </Header>

  <div class="body">
    <div class="top">
      <section class="pn" aria-label="Claude accounts">
        <div class="ph">Claude accounts <span class="r">k to the cards · n add</span></div>
        <div class="accs">
          {#each cards ?? [] as a (a.account)}
            {@const u = shownOf(a, now)}
            <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
            <div class="acc" class:old={u.old} class:f={a.account === on} aria-current={a.account === on ? 'true' : undefined} data-account={a.account} onclick={() => (on = a.account)} ondblclick={() => inside(a)}>
              <b class="an" style:color={a.color ? `var(--${a.color})` : undefined}>{cardName(a)}{#if a.title}<em>{a.account}</em>{/if}{#if u.old}<em>{u.age} old</em>{/if}</b>
              <span class="log" class:no={!a.login}>{a.login ? `logged in${a.plan ? ` · ${a.plan.replace('claude_', '')}` : ''}` : 'not logged in: l'}</span>
              {@render limit('5 h', u.five)}
              {@render limit('week', u.week)}
              {#if u.why}<span class="why">{u.why}</span>{/if}
              <span class="why">projects: {a.projects.map((p) => hub.names[p] ?? p).join(', ') || 'none'}</span>
              <span class="why">open chats: {a.open.map(chatTitle).join(', ') || 'none'}</span>
              {#if a.hooks}<span class="why no">{a.hooks}</span>{/if}
            </div>
          {:else}
            <p class="dim">{cards ? 'No account.' : 'Reading the accounts…'}</p>
          {/each}
        </div>
      </section>
      <section class="pn" aria-label="This PC">
        <div class="ph">This PC</div>
        {#if res}
          {@const pc = res.pc}
          <div class="stats">
            {@render stat('cpu', pct(pc.cpu), pc.cores ? `of ${pc.cores} cores` : '')}
            {@render stat('ram', gb(pc.ram), pc.ram_total ? `of ${Math.round(pc.ram_total)}` : '')}
            {#if pc.heat !== null}{@render stat('heat', `${pc.heat}°`, 'cpu')}{/if}
            {#if pc.fan !== null}{@render stat('fan', `${pc.fan}`, 'rpm')}{/if}
            <!-- Under 10 GB hubd starts nothing by itself (1403). -->
            {#if pc.disk !== null}{@render stat('disk', `${Math.round(pc.disk)} GB`, 'free', pc.disk < 10)}{/if}
            {#if pc.battery !== null}{@render stat('battery', `${pc.battery} %`, pc.plugged === null ? '' : pc.plugged ? 'plugged in' : 'on battery')}{/if}
          </div>
        {/if}
      </section>
    </div>

    <section class="pn f list" aria-label="Who takes it">
      <div class="ph">
        Who takes it
        {#if view.view?.room && view.view.profile}<span class="n">runs {view.view.room.used} of {view.view.profile.gb} GB</span>{/if}
        <span class="r">ram · cpu</span>
      </div>
      {#if res}
        <div class="scroll tree" role="tree" aria-label="Who takes it">
          {#each rows as r, i (r.key)}
            <!-- svelte-ignore a11y_click_events_have_key_events, a11y_interactive_supports_focus -->
            <div class="lr ur l{r.level}" use:appear={r.level ? -6 : 0} class:f={!card && i === at} role="treeitem" aria-level={r.level + 1} aria-selected={!card && i === at} aria-expanded={r.open ?? undefined} onclick={() => select(i)} ondblclick={() => go(r)}>
              <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
              <span class="mk" onclick={() => fold(r)}>{r.open === null ? '' : r.open ? '▾' : '▸'}</span>
              <span class="nm">
                {#if r.kind === 'project'}
                  {#if r.group.project}<span class="ic" style="color:{tintOf(r.group.project)}"><ProjectIcon project={r.group.project} /></span>{/if}{projectName(r.group.project)}
                {:else if r.kind === 'item'}{nameOf(r.item)}
                  {#if r.item.kind === 'chat'}<AccountTag account={saved.list?.find((c) => c.id === r.item.id)?.account} project={r.project} />{:else if r.item.kind === 'step' && r.project}<AccountTag account={steps[stepKey(r.project, r.item.id)]?.account} project={r.project} />{/if}
                {:else if r.kind === 'program'}<span class="mono">{r.name}</span>
                {:else}everything else{/if}
                <em>{what(r)}</em>
              </span>
              <span class="um ram" aria-hidden="true"><i style="width:{part(r.ram, res.pc.ram_total)}%"></i></span><b class="gb">{gb(r.ram)}</b>
              <span class="um cpu" aria-hidden="true"><i style="width:{part(r.cpu, 100)}%"></i></span><b class="pc">{pct(r.cpu)}</b>
            </div>
          {/each}
        </div>
      {:else}
        <p class="dim pad">{missing ? 'This hubd does not measure the PC yet: restart it to get the list.' : 'Measuring…'}</p>
      {/if}
    </section>
  </div>
</div>

<style>
  /* Fills the window: the list scrolls inside its pane. A low window scrolls the page instead. */
  .page { height: 100%; display: flex; flex-direction: column; container-type: size; overflow: auto; }
  .body { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 16px; padding: 8px 28px 22px; }
  .top { flex: none; max-height: 62%; overflow: auto; display: grid; grid-auto-rows: max-content; grid-template-columns: minmax(0, 1fr); gap: 16px; }
  .accs { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); }
  .acc { display: grid; grid-template-columns: auto minmax(40px, 1fr) auto auto; gap: 6px 10px; align-content: start; align-items: center; padding: 12px 16px; font: 12.5px var(--mono); color: var(--fg2); }
  .an { grid-column: 1 / -1; font: 600 14px var(--sans); color: var(--fg); }
  em { font: 12.5px var(--mono); font-style: normal; color: var(--fg2); margin-left: 10px; }
  .acc b:not(.an) { color: var(--fg); text-align: right; }
  .old b:not(.an), .old .um { opacity: .55; }
  .nk { grid-column: 2 / -1; }
  .why, .log { grid-column: 1 / -1; overflow-wrap: anywhere; }
  .acc { border: 1px solid transparent; border-radius: 8px; cursor: default; }
  .acc.f { border-color: var(--ac); background: var(--lt); }
  .no { color: var(--y); }
  .stats { display: grid; grid-template-columns: repeat(auto-fit, minmax(110px, 1fr)); gap: 12px 16px; padding: 12px 16px; font: 12.5px var(--mono); color: var(--fg2); }
  .stats span { display: block; }
  .stats b { display: block; color: var(--fg); font-size: 16px; }
  .stats b.warn { color: var(--y); }
  .um { height: 8px; border-radius: 4px; background: var(--sel); overflow: hidden; display: block; }
  .um i { display: block; height: 100%; background: var(--x, var(--ac)); }
  .um.cpu i { background: var(--m); }
  .ur.f .um { background: var(--bg); }
  .list { flex: 1; min-height: 220px; }
  .ur { display: grid; grid-template-columns: 18px minmax(0, 1fr) minmax(40px, 150px) 66px minmax(40px, 150px) 48px; gap: 12px; align-items: center; padding: 0 16px; font: 13px var(--mono); cursor: default; }
  .ur:hover:not(.f) { background: var(--lt); }
  .ur.l1 { padding-left: 46px; min-height: 42px; }
  .ur.l2 { padding-left: 74px; min-height: 32px; color: var(--fg2); }
  .ur b { text-align: right; font-weight: 600; white-space: nowrap; }
  .ur.l2 b { color: var(--fg2); font-weight: 400; }
  .mk { color: var(--fg2); cursor: pointer; align-self: stretch; display: flex; align-items: center; }
  .nm { font: 14px var(--sans); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .ic { display: inline-block; vertical-align: -3px; margin-right: 8px; font: 700 12px var(--mono); }
  .dim { color: var(--fgd); }
  .pad, .accs > p { padding: 12px 16px; margin: 0; }
  @container (max-width: 1100px) { .ur { grid-template-columns: 18px minmax(0, 1fr) 60px 62px 60px 42px; gap: 10px; } .body { padding: 8px 16px 14px; } }
  @container (max-width: 640px) {
    .ur { grid-template-columns: 14px minmax(0, 1fr) 62px 42px; }
    .ur .um { display: none; }
    .ur.l1 { padding-left: 30px; }
    .ur.l2 { padding-left: 44px; }
  }
</style>
