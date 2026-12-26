# sprint-hub v2 — Design overview

Status: draft, 2026-10-16. Overview level only. Claude Code splits this into sprint steps.
**Scope and order: see `docs/ROADMAP.md`. It overrides the `MVP` / `v2` / `later` tags below.**
The current sprint-hub (`~/Work/sprint-hub`) and BenWhispers stay untouched. v2 is built on its own branch.

---

## 1. Vision

sprint-hub v2 is the control room for work that Claude Code and I do together. Every piece of work runs through
one loop: **spec → done (by Claude or by me) → reviewed → approved**. A vault of markdown files is the source of
truth, and a small daemon watches it and acts on it. The app is a keyboard-first window on the laptop, with Obsidian
and the phone for review and approval from anywhere.
It is not a generic todo app. It holds only work that fits the loop, plus deadlines that must not be missed.

### Daily routine it supports
My days have no fixed shape (school, remote dev job, side projects). So the Hub does not plan time blocks. It
answers four questions whenever I open it:
1. **What is running?** Steps Claude is working on now, with live checklists.
2. **What waits for me?** The review queue (Claude finished) and open questions from Claude.
3. **What is due?** Deadlines in the next 7 days (school, internship, client).
4. **What can I start next?** Todo steps whose dependencies are approved.

Typical moments:
- Start of a work block: open Today, start one or two steps (or one task of a step) with the right model.
- Away from the laptop: get a push on the phone ("Step 05a done"), read the summary, approve or request changes.
- End of the day: clear the review queue. The daily log writes itself.

---

## 2. Users and use cases

One user: me. Built so a recruiter can run the demo, but there are no multi-user features.

| Area | Use cases |
|---|---|
| **Work** (remote dev, e.g. BenWhispers) | Run sprint steps with Claude, review the diff, approve (local merge) or request changes, reopen the Claude chat to ask why. |
| **Side projects** (autonomous_car, tinyml-bearing-fault, …) | Same loop as work. Several projects at once on one Today screen. |
| **School (ESI)** | Deadlines (assignments, exams, PFE), and manual tasks inside a school project. |
| **Internship hunt** | Deadlines and follow-ups (MVP). v2: an internship project whose steps Claude drafts with my existing skills (`outreach-email`, `cv-writing`) and I review like code. |

Out of scope: habits, streaks, generic personal todos, time blocking, calendar sync.

---

## 3. Features

### Core loop
- **Multi-project index** `MVP`: all projects from the vault on one screen. Each project points to a repo path, or has none (non-code).
- **Strict md format** `MVP`: projects, steps and tasks use frontmatter plus fixed sections. The daemon validates them and shows clear errors for broken files.
- **States** `MVP`: todo, doing, done, approved, and changes requested (section 4). Shown everywhere with the same colours and icons.
- **Start a step** `MVP`: opens a new terminal with `claude` in the repo, using the step's model (opus / sonnet / haiku), on branch `step/<id>-<slug>`.
- **Remote Control** `MVP`: every run starts with `--remote-control <step-id>`, so the live session also shows up in the Claude mobile app. There I can approve permission prompts and chat with the run. On by default, turned off with `remote_control: false` per project or per step.
- **Start one task** `MVP`: start a single checklist item of a step. Claude is told to do only that task.
- **Live checklist** `MVP`: the tasks Claude ticks while working, updated live in the UI.
- **Session link and resume** `MVP`: every run is recorded with its Claude session id. One key reopens that chat (`claude --resume <id>`).
- **Done detection** `MVP`: a Claude Code hook tells the daemon when a run ends. The step moves to done and a notification fires.
- **Approve** `MVP`: marks the step approved and merges the step branch into main locally. Never pushes. On conflict it stops and notifies.
- **Request changes** `MVP`: my comment is saved in the step's review file. The step goes back, and the next run resumes the same chat with the comment.
- **Manual tasks** `MVP`: steps or tasks with `by: me`. Same states, but I tick them myself. Used for school, internship and work chores.
- **Create a step from the app** `v2`: a short form (title, model, tasks, deps) writes the files in the same format as the `new-sprint-step` skill.
- **Dependencies** `v2`: `needs:` in frontmatter. Blocked steps are greyed out and cannot be started.
- **Auto-queue** `later`: after I approve a step, offer to start the next unblocked step.

### Today and review
- **Today screen** `MVP`: running, waiting for review, questions, deadlines, next up, across all projects.
- **Review queue** `MVP`: done steps, oldest first. Shows Claude's final report, the files changed (diffstat) and the checklist.
- **Questions inbox** `MVP` read-only, `v2` answer: questions Claude wrote during a run. In v2 I answer in the app and the chat resumes with my answer.
- **Diff view** `v2`: the step branch diff against main inside the app.

### Deadlines and reminders
- **Deadlines file** `MVP`: one line per deadline in `~/Hub/deadlines.md`, plus an optional `due:` on any step or task. Easy to add from Obsidian on the phone.
- **Reminders** `MVP`: desktop notification (mako) and a phone push (ntfy over Tailscale), 3 days before, 1 day before, and on the day.
- **Overdue view** `MVP`: overdue items stay at the top of Today until done or moved.
- **Calendar feed (.ics)** `later`: only if I miss seeing deadlines in a calendar.

### Tracking and logs
- **Time and tokens per step** `v2`: wall time and token count read from the Claude session logs. No dollar cost (Pro/Max subscription).
- **Daily log** `v2`: the daemon writes `~/Hub/log/YYYY-MM-DD.md` (what started, finished, got approved, tokens, time). Readable in Obsidian.
- **Weekly summary** `later`: one page per week, generated from the daily logs.
- **Stats** `later`: per project, steps per week, review turnaround, changes-requested rate, model mix.

### Chats
- **Chat history per project** `v2`: every Claude Code chat run in the project's repo (read from `~/.claude/projects/<repo-path>/`), newest first: title, date, length, model, linked step, lines changed. `Enter` resumes it (`claude --resume <id>`). Preview shows the first prompt and the last answer.
- **Automatic titles** `v2`: use the `ai-title` Claude Code already writes for each chat (no extra tokens, no skill needed). Fallback: the first prompt. I can rename a chat in the Hub; the name is saved in the vault, never in Claude's files.
- **Link chats to steps** `v2`: chats started by the Hub are linked by session id. Other chats can be linked to a step by hand.
- **Chat chains** `v2`: follow `continued-in` so a chat that was continued shows as one thread.
- **Search chats** `later`: full-text search over all chat logs.

### Agent (my Claude Code setup)
- **Skills view** `v2`: every skill in `~/.claude/skills/` and from plugins, with its description, use count and last use (read from session logs). One key opens the `SKILL.md` in `$EDITOR`. Plugin skills are read-only.
- **Usage view** `v2`: tokens and time per day, per project, per model, and per skill. Built on the same session-log parsing as "Time and tokens per step". From 0.11.0 the Usage page shows how much of each Claude account is used and what each project, run and chat takes of the PC (section 5); tokens come later.
- **Project setup view** `v2`: per project, which `CLAUDE.md`, slash commands (`.claude/commands/`) and hooks apply. Shows broken or missing pieces (no checklist rule, no step command).
- **Skills per step** `later`: `skills:` in step frontmatter. The run prompt tells Claude to use them, and the review shows which skills were used.
- **Skill health** `later`: skills never used in 30 days, skills whose description never triggers, and a "turn this into a skill" hint when the same request repeats across sessions.

### Phone
- **Approve from Obsidian** `MVP`, off since 0.10.0: a `verdict:` in a step file does nothing (section 8). Approve in the phone app.
- **Approve permission prompts** `MVP`: through Claude Code Remote Control in the Claude mobile app (see Core loop). From 0.10.0 also in the phone app, with a signed answer (section 8).
- **Push notifications** `MVP`: ntfy for "done", "question", "merge conflict" and deadline reminders.
- **Phone app** `v2`: a native Android app built from my IDC app (`~/Projects/IDC`). Today, review queue (report, diffstat, checklist), approve, request changes, answer questions, add and tick deadlines, live checklist of running steps. Native notifications over its own connection replace ntfy. Built in Kotlin in 0.8.0; from 0.10.0 it opens with a fingerprint, starts and stops runs, opens chats and projects, takes speech and pictures, and answers permission questions (section 8). From 0.11.0 it also shows the usage of the accounts and the PC, shares files Claude made, starts a chat in any folder and opens the laptop's screen for a test.
- **Clipboard sync** `v2`: kept from IDC as a bonus (phone to laptop clipboard).
- **Pairing** `v2`: QR code shown on the laptop gives the phone a secret token. No automatic pairing.

### Look and feel
- **Omarchy theme** `MVP`: all colours come from `~/.local/state/omarchy/current/theme/colors.toml`. The app restyles live when I switch theme.
- **Keyboard-first** `MVP`: every action has a key. A command palette finds any project, step or action.
- **Own window** `MVP`: opens as an app window (no browser tabs) from a Hyprland binding.

---

## 4. Data model

### Entities
| Entity | What it is | Lives in |
|---|---|---|
| **Project** | A repo or a non-code area (school, internship). Name, repo path (optional), default model, merge rule. | `~/Hub/projects/<project>/project.md` |
| **Step** | One unit of work with a spec, a state and tasks. `by: claude` or `by: me`. | Spec: in the repo (`sprint/<id>-<slug>.md`). State and review: in the vault (`~/Hub/projects/<project>/steps/<id>.md`). Non-code projects: vault only. |
| **Task** | One checklist item inside a step. Can be started alone. | `## Tasks` section of the spec. Live ticks in `sprint/progress/<id>.md`, which Claude writes. |
| **Run** | One Claude Code session on a step or task: session id, model, start, end, tokens, result. | Listed in the vault step file. |
| **Review** | My verdict on a run: approve or request changes, with a comment. | `## Review` section of the vault step file. |
| **Question** | Something Claude asks me during a run, and my answer. | `## Questions` section of the vault step file. |
| **Chat** | Any Claude Code session in a project's repo: id, title (`ai-title` or my rename), dates, model, cost-state, linked step. A Run is a Chat the Hub started. | Read from `~/.claude/projects/<repo-path>/<id>.jsonl`. My renames and links live in `~/Hub/projects/<project>/chats.md`. |
| **Skill** | A Claude Code skill: name, description, source (mine or a plugin), use count, last use. | `~/.claude/skills/<name>/SKILL.md` (read-only to hubd). |
| **Deadline** | Date, text, tags, an optional link to a project or step. | `~/Hub/deadlines.md`, or `due:` in frontmatter. |
| **Log entry** | What happened on one day. | `~/Hub/log/YYYY-MM-DD.md` (written by the daemon). |

### Step states
```
todo ──start──▶ doing ──run ends──▶ done ──approve──▶ approved (merged)
                 ▲ ▲                 │ │
                 │ └───── reopen ────┘ │ terminal closed, same chat again
                 └── changes ◀─────────┘ request changes (comment)
```
- `blocked` is not stored. It is computed: a `needs:` step is not approved yet, nor (`review: sprint`) done and in the step's `sprint/<n>`: merged into it, or into the older sprint it starts from.
- Task states: `[ ]` todo, `[~]` doing, `[x]` done (same as the current checklist format).
- Only the daemon moves a step to `doing` and `done`. Only I move it to `approved` or `changes`.
- `done` closes the step 5 seconds later (0.9.1): its terminal, Claude, and every program Claude started (a Gradle daemon, a server), so nothing idle keeps its RAM. hubd stops the run's fence; what does not end within 10 seconds is killed. After a bulk step, `f`, a terminal I closed myself, and the
  answer to a message. It stays open when the queue stopped there, or while Claude still works. Not closed: Docker containers, and all that a run without a fence started. A program that another run uses too, like a shared Gradle daemon, ends for both. `o` or a message opens the same chat again.
- `reopen` (daemon): the step's terminal was closed, so the run ended; the last run's chat opens again
  (`claude --resume <session>`) and the step goes back to `doing` with a new run line, same session.
  A `doing` step whose run is gone (hubd found no session) reopens too and stays `doing`.
- A run whose last answer is an API error (login out, usage limit) does not move: the step stays
  `doing` with its run gone, a popup says why. `o` reopens the chat once it can go on, `R` resets it.
- `reset` (me, `R` on the Step screen): a stuck `doing`, `done` or `changes` step goes back to `todo`.
  Refused while its chat is open. Run lines, branch and commits stay; `s` starts a new chat.
- `mark_done` (me, `D` on the Step screen): a `todo` or `changes` step done outside hubd goes to
  `done`, merged into its sprint as a run end would. No run line is added.

### Vault layout
```
~/Hub/
  hub.toml                      # settings: projects root, reminder times, ntfy topic, Claude accounts
  deadlines.md
  projects/<project>/project.md
  projects/<project>/steps/<id>.md   # state, runs, review, questions
  log/YYYY-MM-DD.md
```

### File format (short example)
`~/Hub/projects/benwhispers/steps/05a.md`:
```markdown
---
step: 05a
title: Home — boutique focus list
state: done            # todo | doing | done | changes | approved
by: claude
model: sonnet
branch: step/05a-home-focus-list
needs: [04]
due: 2026-10-24
---

## Runs
- 2026-10-15 21:40 · sonnet · session 3f2a…c91 · 42 min · 1.2M tokens · task all

## Review
verdict:               # hubd writes it; written by hand it does nothing
comment:

## Questions
- Q: Use first-frame posters or design-3 posters? — A:
```

`~/Hub/deadlines.md`:
```markdown
- 2026-11-03 Fraunhofer IPA application #internship
- 2026-11-10 Compilation TP report #school
```

The spec files in the repo keep the current format (`sprint/<id>-<slug>.md`, `.claude/commands/sprint-<id>.md`,
`sprint/progress/<id>.md`), so BenWhispers works without changes.

hubd reads three lines in a spec file, each at the start of a line and all optional: `Bulk: no — <why>` (never in a bulk run),
`Size: small | medium | big` (how much RAM the step takes) and `Uses: emulator` (what only one run at a time may have). Which one
to use when: section 5, under "waits until there is room".

---

## 5. Architecture

```
 Obsidian (laptop + phone) ──edits──▶ ~/Hub vault ◀── Syncthing ──▶ phone
                                          │ watch
 Svelte UI (app window) ◀─HTTP + SSE─▶ hubd daemon ──git / spawn terminal──▶ repos + claude
 Phone app (v2, IDC) ◀─ WS, Tailscale ─▶   │  ▲
                                            │  └── Claude Code hook (run ended) ── POST localhost
                                            ├──▶ mako (notify-send)
                                            └──▶ ntfy ──▶ phone push
```

- **Vault** (`~/Hub`): the source of truth for state, reviews, questions, deadlines and logs. Plain md, readable without the app.
- **`~/.claude`**: skills, session logs and settings. hubd reads them for runs, usage and the Agent screen. It writes only one thing there: the run-ended hook.
- **Repos**: hold step specs and code. The Hub reads them. It writes to them only through git (branch, merge) and by creating new step files on request.
- **hubd (daemon)**: one Python process, run as a systemd user service.
  - Watches the vault and repos. Parses and validates files. Keeps a SQLite index as a fast cache (it can always be rebuilt from the md files).
  - Runs a small, fixed set of actions: start a run, merge, send a notification, write a log. Nothing else.
  - Serves the HTTP API, an SSE stream for live updates, and the built Svelte UI.
  - Schedules deadline reminders.
- **UI**: Svelte single-page app served by hubd, opened in a small WebKit window (`scripts/app_window.py`). Talks only to hubd.
- **Claude Code**:
  - Started by hubd in a new terminal (`xdg-terminal-exec`), with a session id chosen up front (`--session-id`), so the run is linked before it starts.
  - Every step run (start, resume, reopen) lives in a fence (0.9.1, `src/hubd/fence.py`): in the terminal, `claude` starts through `systemd-run --user --scope`, in a scope of its own, `hubrun-<project>-<step>-<session>-<random>.scope`. `systemd-run --scope` turns into `claude`, so its pid, folder and environment stay the same.
    - The kernel keeps the limits: for a run its size plus half (2.25 to 9 GB; a learned size raises it, never lowers it) and 1 GB swap, for all runs together `runs_ram_gb`, never under 9 GB, and 2 GB swap (`hubruns.slice`, set when a run starts). Swap has its own limit because it is zram: it lives in RAM and is not counted in the first one.
    - Over the limit, the kernel stops the biggest program (a test, the emulator). `claude` normally goes on and sees that its command failed.
    - `CPUWeight` of the slice is 50, on Laptop 20 (Away and Laptop, below); the default is 100: when all cores are busy, the browser goes first.
    - No `systemd-run`, or it refuses: the run starts without a limit, hubd logs why, and `hubd doctor` says it.
    - Not in the fence: Docker containers a run starts (they belong to the Docker service), chats in the app (they have a scope, but no limit: below), and terminals I open myself.
  - A step that hubd starts by itself (a bulk queue, a lane of the day) waits until there is room (0.9.1, `src/hubd/room.py`). A step I start myself starts at once, and counts.
    - A step file says `Size: small`, `Size: medium` or `Size: big`: 1.5, 3 or 6 GB. No line, or another word: medium, and big when it uses the emulator. This counts until hubd has learned what such steps really take (below). The line stands alone, at the start of a line, under the title:

      | Line | When |
      |---|---|
      | `Size: small` | Code, docs and unit tests: no browser, no build that fills the RAM. |
      | `Size: medium` | Playwright with up to 2 workers, or a web build. |
      | `Size: big` | The Android emulator, a Gradle build, a robot simulator, a model on the GPU, or more than one heavy thing at once. |
      | `Uses: emulator` | The step starts the Android emulator (`android/emulator.sh`). |
      | `Uses: <word>` | Anything else this PC has only once: `gpu`, `robot-sim`. The same word in every step that needs it; several with commas: `Uses: emulator, gpu`. |

    - It fits when the sizes of all step runs plus its own are at most the GB of the profile (`runs_ram_gb`, 9, or `laptop_ram_gb`, 4.5; 1000 means no limit, then no step waits for RAM), and `free_ram_gb` (2) stays free on the PC when every run has grown to its size. A run that uses more than its size counts with what it uses. 10 minutes after its start, a run counts with what it uses now plus 1 GB, at most its size: two that grow at once can then reach the limit of all runs. These numbers, and `free_disk_gb`, are in `hub.toml` and on the Settings page. A profile with 1000 GB has no limit: its steps never wait for RAM.
    - It stays first in its queue, with `waiting: {step, reason, since, for, ram_since}` in `bulk.json` (a with-me lane: `day.json`). hubd tries again every minute and when a run ends.
    - Only one running step has a word of `Uses:`, in all projects together. The next one waits: "waiting for the emulator, 1312 has it". A word that gets free goes to the step that waited longest. A run whose terminal was closed has it no more, 2 minutes after its start at the earliest. A step I start myself does not wait for the word, but has it.
    - A step that had no RAM for 30 minutes is next: until it runs, hubd starts no step of another queue or lane, also one that would fit. Several wait that long: the oldest first. While no step runs and it still does not fit, other programs (the browser) hold the RAM: then another step may start, one at a time, until there is room. A step that waits for a word or for disk space holds nobody up.
    - Under `free_disk_gb` (10) free on the disk of the project's repo, none of its steps starts by itself. One notification per disk; the queues go on when there is space again. hubd never deletes anything for it.
    - A size over `runs_ram_gb` can never fit: the queue stops and says so. RAM that cannot be read: the step starts, hubd logs it once.
    - A queue's run whose end hubd never heard does not hold its queue for 4 hours (0.9.1): the hook at the end of a turn tries again for 20 seconds while hubd restarts, and each minute hubd ends the run of a queue whose Claude is gone, 2 minutes after its start at the earliest. An odd error stops only that queue, with the reason.
    - Known limit: the sizes of what runs are at most `runs_ram_gb`, but each run may take half more. When one goes over its size while the others use all of theirs, the limit of all runs together is reached first, and the kernel stops the biggest program of all of them, maybe not the guilty one.
    - What is still open of a step that does not run any more (it stopped its queue, so I have to look at it) counts in the GB of all runs with what it holds.
    - `scripts/night.py` tries all of it in half a minute, scaled 1 to 30, in `hubtest.slice`.
  - Away and Laptop (0.9.1): two profiles say how much the runs may take. Away, nobody is at the PC: 9 GB (`runs_ram_gb`). Laptop, I am at it: 4.5 GB (`laptop_ram_gb`), so one medium and one small step, or three small ones.
    - I choose Auto (the default), Away or Laptop: `PUT /profile`, or a tap on the phone. The choice is kept in `profile.json` next to `bulk.json`. `GET /profile`, `/now` and the event `profile` have `{choice, now, gb}`.
    - Auto is Away after 10 minutes without keyboard or mouse, and at once when the screen is locked. It is Laptop at the first touch, or when a locked screen is unlocked.
    - `src/hubd/idle.py` asks Hyprland over its Wayland socket: `ext-idle-notify` for keyboard and mouse (a video that keeps the screen on does not count as somebody), `hyprland-lock-notify` for the lock. Hyprland tells it, nothing is polled. No answer: Auto is Laptop, and hubd logs why. After a restart of hubd the 10 minutes start again.
    - Only starts look at the profile. A big step that runs when I come back goes on, and nothing new starts until it fits. Only `CPUWeight` of `hubruns.slice` changes, also for what runs: 50 on Away, 20 on Laptop. A RAM limit never goes down with the profile, because the kernel would stop programs at once.
    - A step over Laptop's GB waits with `for: away`: it holds nobody up, neither with its turn nor with a word of `Uses:`. When the profile changes, what waits is tried at once.
  - The real peak (0.9.1): every minute and when the run ends, hubd reads `memory.peak` and `memory.events` of the run's scope. The kernel forgets both with the scope's last program, so the value of the minute before stays. The peak counts file cache too, as the limit does. A run without a fence has none.
    - It is kept in the step file under `## RAM`, one line per run (`- <start> · session <id> · peak 1.23 GB · stopped at 4.5 GB`). Not in the run's line: an older hubd refuses a field it does not know.
    - Sizes are learned (1.0.0): a step counts with the highest peak of the last 5 measured steps of its project with the same `Size:` and `Uses:` lines, from 1.5 to 6 GB. Under 3 such steps, and for the emulator, the `Size:` line counts.
    - When `oom_kill` goes up, hubd tells me once per run, and the Step page says it: "1402 went over 4.5 GB, a program in it was stopped" (or that all runs together took too much). The run goes on.
    - The Step page shows the peaks, and "said big, took 1.2 GB" when the highest is over the `Size:` line or, after the run, under half of it. hubd never edits the step file for it.
  - What each run and chat takes of the PC (0.11.0, `src/hubd/resources.py`): RAM, CPU and the 5 biggest programs, summed up per project, and the rest of the PC as one number, so the sum is the PC.
    - A chat of the app starts in a scope of its own too, `hubchat-<session>-<random>.scope` in `app.slice`, only to be counted: no RAM limit and no other CPU share. So what Claude started counts also when it left Claude's process tree. No `systemd-run`: the chat starts all the same, and its numbers are `null`.
    - RAM is counted as for the room above, without file cache. CPU is percent of all cores, from two samples at least a second apart.
    - A program is named by its file (`node`), never by its command line or its own title: they can hold a password.
    - The PC: CPU, RAM, heat of the CPU, fan, free disk, battery. What it does not have is `null`. One point a minute for half an hour, for small lines.
    - `GET /resources` gives the last numbers and counts as "somebody looks" for 30 seconds: then new ones come every 2 seconds as the event `resources`. An open page asks again before that. Else hubd measures once a minute. A look costs 2 to 4 ms of CPU, an open page 0.24 % of one core.
    - What hubd costs with no page open (step 1612, 13 projects and 234 steps): 0.36 % of one core, 0.24 % in 0.10.0. On top of that comes `claude -p /usage`, 1 to 2 seconds of CPU per account every 5 minutes: about 1 % of one core with two accounts.
    - The phone has the numbers in `state.json`, which is not written more often for them, and every 10 seconds in `phone/resources.json` while its usage page is open (`docs/phone-format.md`).
  - Started with `--remote-control <step-id>` (unless turned off), so the session can be followed and its permission prompts approved from the Claude mobile app. This goes through my Claude account, not through hubd.
  - A user-level hook (`~/.claude/settings.json`, so client repos stay clean) fires when the session ends and tells hubd on localhost. The hook only acts when the env variable from hubd is set.
  - Writes the live checklist and its questions as it does today.
- **Phone**:
  - MVP: Obsidian + Syncthing to edit the vault (approve until 0.10.0, deadlines), ntfy for pushes, and the Claude mobile app for Remote Control of running sessions.
  - v2: the phone app, reworked from IDC. Its Flutter client (foreground service, persistent WebSocket, pairing, inbox, design) is reused. The IDC Python daemon is not run: its typed `{type, payload}` message router moves into hubd as a WebSocket endpoint, so there is one daemon with one set of allowed commands. The app connects over Tailscale (LAN discovery only as a fallback at home). ntfy is then dropped.

Token rules:
- hubd never calls a model by itself. Parsing, titles, usage, reminders and merges cost zero tokens.
- Prefer one session per step. Starting single tasks makes each new session read the spec and files again.
- Request changes resumes the same chat only while it is small. A long chat (e.g. over ~150k tokens of context) gets a fresh session with a short summary of the review comment and the diff instead.

Flow example (approve from phone): I tap *Approve* in the phone app → it writes a signed file in `phone/inbox/` → Syncthing
syncs → hubd checks the signature and what I was looking at → merges the branch locally → sets `state: approved` → logs it →
the phone shows "done".

---

## 6. Tools and stack

| Tool | Why |
|---|---|
| **Python 3.12 + uv** | Same as sprint-hub. uv gives reproducible installs without sudo. |
| **FastAPI + uvicorn** | Small, typed HTTP API with SSE support. Auto-generated API docs help the portfolio. |
| **watchfiles** | Fast file watching (Rust-based) for the vault and the progress files. |
| **pydantic** | One schema per file type. Validates frontmatter and gives clear errors. |
| **python-frontmatter + markdown-it-py** | Read frontmatter and the fixed sections of md files. |
| **SQLite (stdlib)** | Rebuildable index for fast Today and search queries. Not the source of truth. |
| **git CLI (subprocess)** | Branch state and local merges. No extra library, same behaviour as my terminal. |
| **APScheduler** (or a small asyncio loop) | Deadline reminders at fixed times. |
| **SvelteKit (static adapter) + TypeScript + Vite** | Reactive UI for live checklists, keyboard navigation and a command palette. Built to static files that hubd serves. |
| **SSE** | One-way live updates from hubd to the UI. Simpler than WebSockets. |
| **Claude Code CLI + hooks** | Start runs (`--model`, `--session-id`, `--remote-control`), resume chats (`--resume`), detect the end of a run. |
| **Claude mobile app (Remote Control)** | Approve permission prompts and talk to a running session from the phone. No hosting. |
| **Omarchy theme file** | `colors.toml` mapped to CSS variables. The UI matches the desktop. |
| **mako / notify-send** | Desktop notifications, already part of Omarchy. |
| **ntfy (self-hosted, Tailscale only)** | MVP phone push without a public service. Dropped in v2 when the phone app arrives. |
| **Flutter + flutter_foreground_task + web_socket_channel** (v2) | The phone app, reused from IDC. A foreground service keeps the link to hubd open for live updates and notifications. |
| **Syncthing** | Device-to-device sync of the vault. No cloud. |
| **Obsidian** | Read and edit the vault on laptop and phone. |
| **Tailscale** | Private network for ntfy and, in v2, the phone app. |
| **systemd user service** | Starts hubd at login and restarts it on a crash. |
| **pytest + Playwright** | Unit tests for parsing and state rules. One end-to-end test of the main loop. |
| **GitHub Actions** | CI for tests, lint and the UI build. Shows code quality on the public repo. |

---

## 7. Main screens and keys

### Screens
1. **Today**: running, review queue, questions, deadlines (7 days plus overdue), next up.
2. **Projects**: all projects with step counts per state.
3. **Project**: steps in order, with state, model, deps and checklist progress.
4. **Step**: spec, live checklist, runs (with sessions), review, questions.
5. **Review queue**: done steps with report, diffstat and checklist. Approve or request changes.
6. **Questions**: open questions across projects.
7. **Deadlines**: list by date. Add, move, mark done.
8. **Chats** (v2): chat history per project, also a tab on the Project screen.
9. **Log** (v2): daily log pages.
10. **Agent** (v2): skills, usage, and project setup.
11. **Command palette**: overlay on every screen.

### Keys
| Key | Action |
|---|---|
| `Super+Shift+S` | Open or focus the app (Hyprland binding, as today) |
| `Ctrl+K` or `:` | Command palette |
| `g t` / `g p` / `g r` / `g q` / `g d` / `g c` / `g a` | Go to Today / Projects / Review / Questions / Deadlines / Chats / Agent |
| `j` / `k`, `Enter`, `Esc` | Move, open, back |
| `s` | Start the selected step (model from frontmatter) |
| `t` | Start only the selected task |
| `m` | Change model before starting |
| `o` | Open the linked Claude chat (`claude --resume`) |
| `a` | Approve (confirm, then merge) |
| `c` | Request changes (comment box) |
| `x` | Tick a manual task or deadline |
| `n` | New step (v2) or new deadline |
| `e` | Open the file in `$EDITOR` |
| `y` / `Y` | Copy the selected item's value (path, branch, command) / the code block under focus |
| `/` | Filter the current list |
| `?` | Key help |

---

## 8. Security and privacy rules

- **Sync only between my own devices.** Syncthing with known device ids only. No cloud sync and no shared folders.
- **The daemon accepts only known commands**, from the PC app or from a signed tap of the phone. A `verdict:` written in a step file does nothing (0.10.0): on Android every app with file access can write there. hubd never runs a command written in a vault file. A tap's text goes to Claude as my words, never to a shell.
- **No automatic pairing.** IDC today accepts any new device. The Hub version pairs only through a QR code shown on the laptop, and a paired device can be revoked from the laptop.
- **The phone may do a fixed list of things** (`docs/phone-format.md`): check, ask changes, approve, answer, tick, plan, write to a chat, and from 0.10.0 start and stop a step or a bulk run, open a chat, make a project, answer a permission question. Anything else is refused and logged.
- **Why the phone may start runs and allow tool calls** (Anis, 2026-12-23; before, both were for the laptop only):
  - *Signature*: each tap is signed with the key that `hubd phone pair` made. Another app on the phone can write a file, but not sign one, and a file without a good signature is thrown away.
  - *Fingerprint*: the app opens, and its key can be used, only with my fingerprint (step 1503). My unlocked phone in another hand cannot do anything.
  - *Short life*: a start, a stop, a new chat or a new project older than 30 minutes is refused, so nothing starts hours later when the laptop wakes. A permission answer counts only while that same question waits. Each tap is done once.
  - *Hash*: what the phone shows is not signed. So the answer to a permission question carries the SHA-256 of the exact tool, input and folder I saw, and hubd refuses it when Claude asks for something else. A question takes no answer in its first 0.7 seconds on the screen, so a tap meant for the one before does not count for it.
  - *No wider than the laptop*: the same methods and refusals as in the PC app. A start names no model and no effort: the step file decides. A new chat's place is a name that hubd knows, or from 0.11.0 a folder (next point).
- **A chat may run in any folder of my home, with exceptions** (0.11.0, `src/hubd/folders.py`), from the PC app and from the phone. The same rules for both:
  - *Never in* the home folder itself, `~/.ssh`, `~/.gnupg`, `~/.config`, `~/.local`, `~/.claude*` or the vault. Links are followed first, and the folder is checked again before each message.
  - *Trust*: `claude -p` never asks to trust a folder, but runs the hooks in its settings. So a folder with its own `.claude/settings.json` or `settings.local.json` is refused until I ran `claude` there once and said yes.
  - The internship folder is refused from the phone, and its chats are not sent there.
- **What Claude made leaves the laptop only from one folder** (0.11.0, `src/hubd/files.py`, `phone_files.py`): `files/` beside a step's report, or `chats/scratch/files/<chat>/`. Syncthing ignores both. hubd copies what may go to `phone/files/`: plain files, no links, at most 20 MB each and 200 MB together, nothing of the internship project. On the phone another app gets a copy of the one file I open or share, and cannot read the vault through it. From 1.0.0 a chat's `report.md` there and the pictures it shows go to `phone/chat-reports/` under the same limits, also from an internship chat.
- **The phone may see and use this screen** (0.11.0, step 1610; for an app or all of it from 1.0.0, step 1701). Whoever connects has the whole laptop, so this is the most powerful thing a tap can ask for:
  - *Going on*: only by a signed tap not older than 5 minutes, for a step whose report has a `Test:` line, for one app, or for the whole screen, with a new password each time. The password is in no synced file in plain text: it is encrypted for the paired phone.
  - *Who can connect*: wayvnc listens on the Tailscale address only, never on Wi-Fi, a cable or `0.0.0.0`. Without Tailscale it is refused. It asks for the password over TLS, and there is one viewer at a time.
  - *Going off*: after Done, 2 minutes after the viewer left, after 30 minutes in any case, before the PC sleeps, and when hubd stops. It runs in a systemd unit that holds a pipe to hubd: when hubd is killed, the pipe closes and systemd ends all of it. No clean-up by hubd is needed.
  - *Which app*: the phone sends an id, never a command, a path or an argument. hubd opens it only when it lists that id itself, from the installed `.desktop` files (`src/hubd/apps.py`). Who can write there on this PC can run programs anyway; the folder is not synced.
  - *Where an app opens*: on the separate desktop, never on the real screen. It gets no session bus, no runtime folder and no systemd of the real desktop, and an app that is open on the laptop is refused. Browsers get a profile of their own in `~/.local/state/sprint-hub/phone-browser` (mode 700), so mine is not touched. Its cookies are there without the keyring.
  - *What opens for a step*: only an address on this PC, from the report. A command of a report is text, hubd never runs it: the vault is synced, so another app on the phone could write there.
  - *On the PC*: a popup that comes back until the share is off, and an orange bar in the app. A click on either, or `S` in the app, ends it.
  - *Apps on the separate desktop close with it*: 2 seconds to close by themselves, then they are killed. What is not saved is lost.
  - *Not a wall*: `apart` keeps the phone's keys and windows off the real screen, but its terminal and programs are Anis's own, with all his files.
- **What this does not cover**: the vault's other files (a step's `state:`, `## Questions`, `days/`, `project.md`) are synced and not signed, and hubd reads them as they are. An app with file access on the phone could still change those.
- **Only a page of this PC may use hubd.** The API has no login, and any web page open in a browser can send to `127.0.0.1`. hubd refuses a request whose `Origin` or `Host` is not this PC (0.10.0, found in the check of step 1515).
- **Network**: hubd listens on `127.0.0.1` only. In v2 it also listens on the Tailscale interface, for the phone app only, with TLS (`wss://`) or Tailscale's encryption, and a per-device token checked on every connection. Never on `0.0.0.0`. ntfy is reachable only over Tailscale. Notification text is short (project, step id, title) and contains no code or client data.
- **Remote Control** is the other way to approve tool calls from the phone, off unless a project turns it on. It goes through my logged-in Claude account, not through hubd, and does not ask for the app's fingerprint.
- **Claude permissions are never loosened.** hubd never passes `--dangerously-skip-permissions` or another flag that turns permissions off, also not for a run that the phone starts. Runs use my normal Claude Code permission settings; a bulk run, where nobody can answer, has Claude Code's own `auto` mode, as when it is started on the laptop.
- **Git safety**: merge only into main, only on approve, never force, never delete branches. Approve never pushes: hubd pushes only when Anis asks (night push, `POST /push` or `POST /projects/<p>/push`), only the base branch to its upstream, fast-forward only, never a `sprint/` or `step/` branch, never a project with `push: false`. Stop on conflict and notify. A per-project `merge: manual` turns the merge off.
- **Client repos stay clean.** No hub files in client repos except the sprint files that already exist. The hook is user-level, not per repo.
- **`~/.claude` is read-only to hubd**, except for installing its own hook. Skills and settings are edited only by me, in my editor.
- **Validate before acting.** A broken or unknown file is shown as an error and ignored. Every automatic action is written to the daily log.
- **Demo data is fake.** The public repo and the demo use a sample vault, with no client code, names or BenWhispers content.

---

## 9. Portfolio angle

- **Story**: "A control room for AI coding agents. Markdown files are the API, a daemon steers Claude Code runs, and I review and approve from anywhere." It shows systems thinking (daemon, events, state machine, sync), product design, and AI tooling.
- **What to show**:
  - The state machine and the "markdown is the API" architecture diagram in the README.
  - The live checklist ticking while Claude works.
  - Theme switching: the app restyles live with Omarchy themes.
  - Clean code: typed API, schema validation, tests, CI.
  - v2: one protocol across three clients (laptop UI, phone app, Obsidian files), with secure QR pairing.
- **Demo idea (60–90 s video)**: start a step on the laptop → checklist ticks live → phone gets a push "done" →
  approve on the phone in Obsidian → laptop merges and the Today screen updates → press `o` to reopen the chat and ask why.
- **Demo mode**: `hubd --demo` loads a sample vault and a fake repo, so anyone can try it without Claude or my data.
- **README**: short pitch, GIF, architecture diagram, data model, security rules, and how to run the demo.

---

## 10. Open questions left

1. **Reminders when the laptop is off**: ntfy (MVP) and the phone app (v2) both need the laptop awake, so no pushes when it sleeps. In v2 the app could keep a local copy of deadlines and remind on its own. Options: accept it, use a phone-side reminder app, or add the `.ics` feed later.
2. **Done detection**: which Claude Code hook event fits best (session end vs. stop), and how to tell "finished" from "I closed the terminal"? Settle in the first build step.
3. **Questions channel**: Claude writes questions to the progress file or to the vault step file? (BenWhispers today uses `sprint/QUESTIONS.md`.)
4. **Task-level start**: the prompt that keeps Claude to one task, and what happens to the step state when only some tasks are done.
5. **Merge style**: `--no-ff` merge commit or fast-forward, and per-project defaults (client repos may want `merge: manual`).
6. **Migration**: import BenWhispers' current state (branches, `PROGRESS.md`) into the vault once, read-only on the repo.
7. **Spec location for new projects**: keep specs in the repo (hybrid, as decided), or allow vault-only specs for small projects?
8. **Internship project (v2)**: link it to `internship/tracker.csv`, or replace the CSV with vault steps?
9. **IDC rework scope**: which IDC screens stay (remote mouse, keyboard, sensors, easter eggs) and which are cut to keep the app focused.
10. **Plan limits**: can the Usage view show how much of the Pro/Max limit is left? Only if Claude Code exposes it in a file or command. Otherwise show tokens only. → Yes (1601): `claude -p /usage` gives it in percent, `src/hubd/usage.py`.
11. **Claude log format**: `~/.claude/projects/*.jsonl` (`ai-title`, `cost-state`, `continued-in`) is internal and undocumented, so it can change with any Claude Code update. The parser must skip unknown lines and never crash.
