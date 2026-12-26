<script lang="ts">
  import { keys } from './keys.svelte'

  const all: [string, string][] = [
    ['↑ ↓  j k', 'move up / down'],
    ['→  Enter', 'open'],
    ['←  Esc', 'back'],
    ['Ctrl+K  /', 'command palette: type to find a project, step or screen, or run an action; ↑ ↓ or Ctrl+P move, Enter goes, Esc closes'],
    ['g n', 'go to Now'],
    ['g c', 'go to Chat (new chat)'],
    ['g m', 'go to Tomorrow'],
    ['g p', 'go to Projects'],
    ['g q', 'go to Questions'],
    ['g s', 'go to Settings'],
    ['1 … 6', 'Chat, Now, Tomorrow, Projects, Questions, Settings (also Ctrl+1 … 6 in the app window)'],
    ['j k  ↵', 'Review: pick a step; Space and Shift+Space scroll its report, ↵ opens the step'],
    ['y u', 'Review: checked (the next step shows), and undo of the last y while the page is open and the lane has not started its next step'],
    ['c a', 'Review: c asks for changes with a comment (Enter sends); a approves a step of a `review: step` project; on `Approve sprint` (every step checked) Enter or a opens the sprint review'],
    ['V', 'a finished step (Step, Review), or a chat with a report: its report as a page in the browser you have open, and go to it; also the `open in browser` button'],
    ['d', 'Review: the step’s code changes in place of its report, and back; [ ] pick a file, z opens or closes it'],
    ['0', 'Review: the finished steps to check, with their reports (on the Internship project and in Tomorrow’s strip, 0 keeps its own meaning)'],
    ['U', 'Usage, from any screen: the Claude accounts, this PC, and what every project, run and chat takes of it'],
    ['S', 'the phone shares this PC\'s screen (the orange bar on top): turn it off, from any screen; also a click on its popup'],
    ['M', 'move the chat or step to another Claude account (Chat, Step, a row on Usage): a list with what each has left; it stays the same chat'],
    ['n l e x ↵', 'Usage, on an account card (k from the first row goes up to the cards): add an account, log in again, title and colour, take out (asks first), its projects and chats'],
    ['j k  ␣  ↵  x', 'Usage: move; Space unfolds or folds a row; Enter opens the run or chat (on a project: the project); x stops the run or chat after one question; `everything else` cannot be stopped'],
    ['7 … 9', 'the steps and chats under OPEN in the sidebar, newest first'],
    ['b', 'hide / show the sidebar labels'],
    ['v', 'how much the runs may take, from any screen: Auto, Away, Laptop in turn (Auto follows who is at the PC); also the buttons on Now and `Runs:` in the palette'],
    ['h  l  ← →', 'Project: focus the Sprints / Steps column; Enter on a step opens it'],
    ['s', 'start the step (Step screen)'],
    ['w', 'jump to the Hyprland workspace of this project (Project, Step); `W` on Project sets it (2 to 9, empty = none), its number shows as a chip'],
    ['A', 'pick the Claude login of this project (Project), one of the accounts in hub.toml, for its runs and chats'],
    ['G', 'code graph on / off for this project (Project): a popup asks; on builds it now and after each run and approve'],
    ['j k  h l', 'Internship project, Mails tab: j k pick a mail, h l the folder (To check, To send, Sent, Replies); `1` is the tab, `0` goes to Now'],
    ['y', 'checked: the draft is OK, it moves to To send and its tracker row goes drafted → planned (Internship, To check)'],
    ['c', 'copy the send command of the mail, `python3 internship/send_mail.py --send …`: you run it in a terminal, the hub never sends (Internship, To send)'],
    ['2  3', 'Internship project: Applications (forms and portals by deadline) and Leads (fit × chance grid) tabs; `1` is Mails'],
    ['o  ↵  h', 'Applications and Leads: `o` opens the link of the row, `↵` shows the row with its notes (Applications) or filters the list to its grid cell (Leads), `h` also shows dropped, rejected and closed rows'],
    ['← →  s  f', 'Leads: ← → set the chance (best to worst; none yet → medium); on Applications and Leads `s` picks the status from those the file uses, `f` types the follow-up date (YYYY-MM-DD, empty clears); each writes tracker.csv'],
    ['4  r  c  ↵', 'Internship project, Search runs tab (`4`): j k pick a run, `↵` shows its full text, `r` copies the search prompt and opens claude.ai, `c` opens a New chat that checks the results you paste'],
    ['y  n  ↵', 'Internship, Mails, Replies folder: one card per suggestion of the check-replies step; `y` confirms it (the tracker row changes), `n` skips it (nothing changes), `↵` opens its row on Leads; answered cards move to Done today'],
    ['r', 'Internship, Mails: makes today\'s check-replies step if needed and starts it; once started, opens it'],
    ['s', 'mark sent: after you ran the command, the mail moves to Sent once sent-log.csv has it; if not, the message says so (Internship, To send)'],
    ['s  e  g', 'Project tabs: Steps, Explainer, Graph (the graph while it is on)'],
    ['R', 'Refresh the explainer (Project, Explainer tab): a popup shows the cost and asks; the page keeps its text until the new one is written'],
    ['X', 'archive / unarchive this project (Project): a popup asks, y or Enter confirms, n or Esc cancels'],
    ['a', 'Projects: open the archived projects; Esc goes back'],
    ['W', 'set the Hyprland workspace of this project (Project): ↵ saves, empty clears, Esc leaves'],
    ['n', 'New step of the sprint under the cursor, written in a chat (Project): type what it does, ↵ sends; New chat elsewhere; on a Step in changes: a fresh run with your comment in its prompt, when the old chat cannot be resumed'],
    ['f', 'finish a doing run; press f or y again to send it to review, for a run whose end never arrived (Step)'],
    ['D', 'mark a step done that you did outside the hub: to review after a confirm, merged into its sprint (Step)'],
    ['R', 'reset a stuck step to todo after a confirm; s then starts a new chat, its runs and branch stay (Step)'],
    ['o', 'reopen the chat of a run whose terminal closed: the same Claude chat in a new terminal, the step back to doing (Step)'],
    ['j k  x', 'manual step: pick a task, tick / untick it (Step)'],
    ['y', 'checked: you looked at the done step of a with-me lane and it is OK, its next step starts and you go back to Now; Esc in that moment stays (Step)'],
    ['a', 'approve a done step of a `review: step` project: your hours if any, then a, y or Enter merges (Step)'],
    ['c', 'request changes: type the comment, Enter sends, Esc leaves the box (Step with a done step)'],
    ['a', 'approve the sprint: merges it into base, not pushed; type your hours, Enter approves, Esc cancels (sprint review)'],
    ['E', 'edit the client report (Report tab of a `client:` sprint review): Ctrl+S saves, Esc cancels; the Save as PDF button opens the print dialog with only the report'],
    ['c', 'chat about this: New chat with the project, or the step, already set (Project, Step)'],
    ['B', 'bulk run (Project of a `review: sprint` project): a panel lists the steps up to the first `Bulk: no` or blocked one; a number picks how many, Enter queues, Esc cancels. While a queue goes, B asks to stop it; `x` stops a queue (with two, it asks which) or forgets a stop'],
    ['m', 'parallel on / off for the sprint under the cursor (Project of a `review: sprint` project), until one of its steps starts: a parallel sprint has its own folder and bulk queue'],
    ['Ctrl+K', 'Close sprint (Project): the palette entry closes the sprint under the cursor; the panel shows planned, actual, the steps that move and the new factor; type your hours not in a run, Enter closes, Esc cancels'],
    ['Ctrl+K', 'Review sprint (Project): opens the review of the sprint under the cursor, also Enter on its row; h / l switch the tabs, [ ] z move in the diff'],
    ['r  j k', 'finished step (Step): switch between its report and its spec; j k scroll the report; on a narrow window p shows the checklist, t the report. Tab to a picture, ↵ opens it large, Esc closes it'],
    ['r  j k', 'a chat with a report: show it beside the chat, j k scroll it, r or Esc closes it. A running step: its report before it is done, when you asked for one'],
    ['p  t', 'Step: focus the Checklist / the Chat or Spec pane'],
    ['j k  Enter', 'Settings: pick a row; Enter edits a setting (Enter saves, Esc leaves) or copies a fix command'],
    ['c  s', 'Settings, on a project row: c takes the next colour (auto, then the six), s or Enter edits its short name (1 or 2 letters, empty = auto)'],
    ['Enter', 'Now, day not started: Start the day (nothing starts by itself); started: do the selected Needs you item (Check opens it on Review, Answer opens the Step page)'],
    ['a b c …  ← →', 'Now: pick a lane (its letter, A B C… in the day\'s order); o opens its step, s starts its next step when the lane is idle, p pauses / goes on with a lane that runs alone, w jumps to its workspace. A parallel sprint has its own card beside its lane (the letter again picks it): o, w, and x stops its queue'],
    ['j k  \\  t', 'Now: j k move in Needs you (oldest first), \\ hides / shows the panel (remembered), t goes to Tomorrow'],
    ['← →  h l', 'Tomorrow (opens on today until 05:00): the project; ↑ ↓ j k move its goal (the last step wanted), e puts it at the end of the sprint, Space turns it on / off (it keeps its goal), m with me / alone, t today / tomorrow / the day after, d n the day and night shift, Enter saves; leaving with changes asks first'],
    ['Tab  0 . 1 2 3', 'Tomorrow: Tab moves between the cards and the strip of today\'s time; in the strip ← → pick the project, 0 . 1 2 3 set your time (. is ½, 3 is 3+), saved at once'],
    ['e', 'list the broken files: file, line, message (also click the count in the status line); on Project it is the Explainer tab'],
    ['c  i', 'Chat (it opens with the box unfocused): put the cursor in the message box; Enter sends, Shift+Enter is a new line, Esc leaves the box'],
    ['Esc Esc', 'stop Claude, the second within 1.5 s: in a chat at once (also the red Stop button where send is, while the box is empty); on a running step it asks first. An open menu, a permission card, a dialog or an input method takes the first Esc'],
    ['Ctrl+W', 'Chat or Step, also from a box: close it (out of OPEN; a chat stays in the vault, a run goes on) and show the next open row, else Now; asks first when text is not sent. Elsewhere the browser asks before the window closes'],
    ['x  R', 'New chat: x closes the chat (out of OPEN, kept in the vault); R renames it'],
    ['a  d  A', 'New chat: answer the permission card: Allow, Deny, Allow for this chat (Esc leaves the box first)'],
    ['g', 'New chat of a project with the code graph on: show / hide the graph beside the chat (the sidebar folds meanwhile; ← → on the handle between them resize). `g` + letter is off there'],
    [']  [  j k', 'Diff view: next / previous file; Enter jumps to the file under the cursor (or click it in the list)'],
    ['z', 'Diff view: fold / unfold the file under the cursor; a file over 400 lines starts folded'],
    ['P', 'Push panel, from any screen: every project with commits not pushed; j k move, Enter or → shows the commits, p pushes the row, a pushes all, y or Enter confirms, Esc cancels. Also in the palette'],
    ['?', 'show / hide this help'],
  ]
</script>

{#if keys.help}
  <div class="back" role="presentation" onclick={() => (keys.help = false)}>
    <div class="box" role="dialog" aria-label="Key help">
      <h2>Keys</h2>
      <dl>
        {#each all as [k, text]}<dt><kbd>{k}</kbd></dt><dd>{text}</dd>{/each}
      </dl>
      <p class="dim"><span class="kb">j</span> <span class="kb">k</span> scroll this list. Keys are off while you type in a box.</p>
    </div>
  </div>
{/if}

<style>
  .back { position: fixed; inset: 0; background: color-mix(in srgb, var(--bg) 70%, transparent); display: grid; place-items: center; z-index: 10; }
  .box { background: var(--dkr); border: 1px solid var(--mu); border-radius: 8px; padding: 16px 22px; width: min(620px, calc(100vw - 32px)); max-height: calc(100vh - 32px); overflow-y: auto; }
  h2 { font-size: 15px; margin: 0 0 10px; }
  dl { display: grid; grid-template-columns: 110px 1fr; gap: 6px 14px; margin: 0; }
  dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }
  .dim { color: var(--fgd); margin: 12px 0 0; }
</style>
