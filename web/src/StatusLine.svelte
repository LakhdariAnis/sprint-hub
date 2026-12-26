<script lang="ts">
  import { keys } from './keys.svelte'
  import { hub } from './hub.svelte'
  import { nav } from './nav.svelte'
  import { router } from './route.svelte'
  import { now } from './now.svelte'
  import { internship, key, lists, steps, typeOf, workspaceOf } from './store.svelte'

  // The screen on show, not the URL: the frame swaps with the screen.
  const r = $derived(nav.route ?? router.route)
  // Only keys that do something now: start and approve depend on the step's state.
  const cur = $derived(
    r.name === 'step' ? steps[key(r.project, r.id)]
    : undefined,
  )
  const canStart = $derived(!!cur && (cur.state === 'todo' || cur.state === 'changes') && cur.by !== 'me')
  // The Step page's bar (908): checked when a with-me lane waits for this step, approve in a `review: step` project.
  const checkable = $derived(r.name === 'step' && cur?.state === 'done' && !cur.checked && !!now.view?.lanes.some((l) => l.project === r.project && l.mode === 'with-me' && l.state === 'waits' && l.current?.step === r.id))
  const approvable = $derived(r.name === 'step' && cur?.state === 'done' && !cur.sprint_branch)
  const bulkable = (project: string) => !!lists.projects?.some((p) => p.id === project && p.reviewMode === 'sprint' && p.parallel)
  const when = (on: boolean, h: [string, string][]) => (on ? h : [])
  const hints = $derived<Record<string, [string, string][]>>({
    chat: [['c i', 'compose'], ['n', 'new chat'], ['Esc Esc', 'stop'], ['M', 'account']],
    now: [['a b c', 'lane'], ['o', 'open'], ['s', 'start next'], ['p', 'pause'], ...when(!!now.view?.parallel?.length, [['x', 'stop queue']]), ['j k', 'Needs you'], ['↵', 'do it'], ['\\', 'panel'], ['t', 'Tomorrow'], ['v', 'room for runs']],
    tomorrow: [['← →', 'project'], ['↑ ↓', 'goal'], ['e', 'to end'], ['␣', 'on / off'], ['m', 'with me / alone'], ['t d n', 'day, shifts'], ['↵', 'save']],
    projects: [['↑ ↓', 'move'], ['→ ↵', 'open project']],
    project: typeOf(r.name === 'project' ? r.project : '') === 'internship' ? (internship.tab === 'mails' ? internship.folder === 'replies' ? [['j k', 'card'], ['h l', 'folder'], ['y', 'confirm'], ['n', 'skip'], ['↵', 'tracker row'], ['r', 'check replies'], ['1 2 3 4', 'tab'], ['0', 'Now'], ['Esc', 'back']] : [['j k', 'mail'], ['h l', 'folder'], ['y', 'checked'], ['c', 'copy send command'], ['s', 'mark sent'], ['r', 'check replies'], ['1 2 3 4', 'tab'], ['0', 'Now'], ['Esc', 'back']] : internship.tab === 'apps' ? [['j k', 'move'], ['o', 'open form'], ['↵', 'notes'], ['s', 'status'], ['f', 'follow-up'], ['h', 'all'], ['1 2 3 4', 'tab'], ['Esc', 'back']] : internship.tab === 'runs' ? [['j k', 'move'], ['↵', 'full text'], ['r', 'search on claude.ai'], ['c', 'check results'], ['1 2 3 4', 'tab'], ['Esc', 'back']] : [['j k', 'move'], ['← →', 'chance'], ['s', 'status'], ['f', 'follow-up'], ['o', 'open link'], ['↵', 'filter cell'], ['h', 'all'], ['Esc', 'back']]) : [['j k', 'move'], ['h l', 'column'], ['↵', 'open step'], ['n', 'new step'], ['c', 'chat about this'], ...when(bulkable(r.name === 'project' ? r.project : ''), [['B', 'bulk run'], ['m', 'parallel']]), ...when(!!workspaceOf(r.name === 'project' ? r.project : ''), [['w', 'workspace']]), ['A', 'account'], ['Esc', 'back']],
    step: [...when(cur?.state === 'done' || cur?.state === 'approved', [['r', 'report / spec'], ['j k', 'scroll']]), ...when(canStart, [['s', cur?.state === 'changes' ? 'continue chat' : 'start']]), ...when(cur?.state === 'changes' && cur.by !== 'me', [['n', 'new chat']]), ...when(!!cur?.runs.length && cur.by !== 'me' && (cur.state === 'done' || (cur.state === 'doing' && !!cur.run_gone)), [['o', 'reopen chat']]), ...when(cur?.state === 'doing' && cur.by !== 'me' && !cur.run_gone, [['Esc Esc', 'stop']]), ...when(cur?.state === 'doing' && cur.by !== 'me', [['f', 'finish']]), ...when(cur?.by === 'me', [['x', 'tick']]), ...when(checkable, [['y', 'checked']]), ...when(approvable, [['a', 'approve']]), ...when(checkable || approvable, [['c', 'request changes']]), ...when(!(checkable || approvable), [['c', 'chat about this']]), ...when(!!workspaceOf(r.name === 'step' ? r.project : ''), [['w', 'workspace']]), ...when(!!cur?.runs.length && cur.by !== 'me', [['M', 'account']]), ['Esc', 'back']],
    questions: [['j k', 'move'], ['↵', 'open step']],
    usage: [['j k', 'move'], ['␣', 'unfold'], ['↵', 'open'], ['x', 'stop, asks once'], ['M', 'move account'], ['n l e', 'card: add, log in, title']],
    review: [['j k', 'step'], ['y', 'checked'], ['u', 'undo'], ['c', 'changes'], ['a', 'approve'], ['d', 'code'], ['Space', 'scroll'], ['⇧Space', 'up'], ['↵', 'open step']],
    settings: [['j k', 'move'], ['↵', 'edit / copy']],
  })
  // Last = first to drop when the line is full: tab keys go before b and ?.
  const common: [string, string][] = [['b', 'sidebar'], ['?', 'help'], ['0 … 6', 'tab']]
  // Sidebar open and the content narrower than ~800 px: say what gives room.
  let width = $state(1920)
  const tight = $derived(width < 1036 && !keys.rail)
  const list = $derived([...(hints[r.name] ?? []), ...common.map((h): [string, string] => (tight && h[0] === 'b' ? ['b', 'more room'] : h))])
  const warned = $derived(hub.errors.filter((e) => e.level === 'warning').length)
  const broken = $derived(hub.errors.length - warned)
  const mode = $derived(keys.pending ? 'GO' : r.name === 'step' ? `STEP ${r.id}` : r.name.toUpperCase())
  // shortcut: focus names the route, not the selected row; screens set their own focus from step 213c on.
  const focus = $derived(
    r.name === 'step' ? `${r.project} › ${r.id}`
    : r.name === 'project' ? r.project
    : r.name[0].toUpperCase() + r.name.slice(1),
  )
</script>

<svelte:window bind:innerWidth={width} />
<footer class="keys">
  <span class="md">{mode}</span>
  {#if broken}
    <button class="er" type="button" onclick={() => (keys.errors = true)}>⚠ {broken} broken {broken === 1 ? 'file' : 'files'}</button>
  {/if}
  {#if warned}
    <button class="er" type="button" onclick={() => (keys.errors = true)}>⚠ {warned} {warned === 1 ? 'warning' : 'warnings'}</button>
  {/if}
  {#if keys.again}
    <span class="nt" role="status">{keys.again}</span>
  {/if}
  {#if keys.notice}
    <span class="nt" class:bad={keys.notice.bad} aria-live="polite" title={keys.notice.text}>{keys.notice.text}</span>
  {/if}
  {#each list as [key, text]}
    <span>{#each key.split(' ') as k}<span class="kb">{k}</span> {/each}{text}</span>
  {/each}
  <span class="fc">focus: {focus}</span>
</footer>

<style>
  .keys {
    height: 32px; flex: none; display: flex; flex-wrap: wrap; align-content: flex-start; gap: 0 18px; padding: 0 28px; overflow: hidden;
    background: var(--dk); border-top: 1px solid var(--sel); font: 12px var(--mono); color: var(--fg2); white-space: nowrap;
  }
  .md { background: var(--ac); color: var(--bg); font-weight: 700; padding: 0 8px; border-radius: 3px; line-height: 18px; }
  /* Items that do not fit wrap to the hidden second line: the last ones drop whole, none is cut mid-word. */
  .keys > span { height: 31px; display: flex; align-items: center; gap: 4px; }
  .keys > .md { height: auto; align-self: center; }
  .fc { margin-left: auto; }
  /* Right after the mode like the broken files: read in full at half screen, cut with an ellipsis only past that. */
  .keys > .nt { color: var(--g); max-width: 60%; overflow: hidden; text-overflow: ellipsis; }
  .keys > .nt.bad { color: var(--y); }
  /* Right after the mode: the groups that do not fit drop from the end, this one stays. */
  .keys > .er { height: auto; align-self: center; padding: 0 8px; border: 1px solid var(--y); border-radius: 3px; background: none; font: inherit; line-height: 16px; color: var(--y); cursor: pointer; }
  .keys > .er:hover { background: var(--lt); }
</style>
