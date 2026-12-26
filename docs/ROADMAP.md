# sprint-hub v2 — Roadmap

Status: 2026-12-25. This file sets the **scope and order** of v2. It overrides the `MVP` / `v2` / `later` tags in
`docs/HUB-DESIGN.md`. HUB-DESIGN stays the long-term picture. This file says what gets built, and when.

A version takes one or more sprints. Sprint sizes follow the `new-sprint` skill (≤ 15 h planned of an 18 h budget). Sprints have an order, not a calendar week (Anis, 2026-12-22); the sprint table is in `sprint/README.md`. Each version ends with something that runs, tests that pass in CI and a short demo.
Only the next sprint has step files (one step = one run of at most 1 h). The sprint after it gets its steps when the current one closes, so the plan can use
what the last sprint taught.

---

## Rules for every version

These rules fix the four weak points from the review (2026-10-16).

### 1. The pitch is the engineering, not the AI
- The README leads with the system: *an event-driven daemon that runs a state machine over plain markdown files, with a
  human review gate before anything is merged*. Claude Code is one runner behind an adapter, not the headline.
- **Anis writes the README pitch, the state-machine section and every ADR "Decision / Why" himself.** The agent may
  write a list of questions or options, but never the answer. These are the parts an interviewer will ask about.

### 2. Every tool has to justify itself
- 0.2.0 uses only the tools in the table below. A new tool needs an ADR in `docs/decisions/` (template there)
  **before** the step that adds it: the problem it solves, the simpler choice it beats, and what it costs.
- Max two new tools per version.
- Exception, 0.5.0: four new tools (Syncthing, Obsidian, ntfy, Tailscale), see ADRs 0002 and 0003. TODO(Anis): why.
- No tool is added "for the portfolio". If it would only look good, it stays out.

### 3. Code first, small commits
- No design-only steps: a doc step only documents code that already exists (e.g. `107`). Design happens inside the step that builds it (an ASCII sketch agreed in chat, then code).
- **Commit after every finished checklist task** (see `CLAUDE.md` → Commits). The git history must show the
  project growing in small working steps, not big dumps.
- Every step ends with a check Anis does in the browser, then his OK. (Explain-back dropped, Anis, 2026-10-19.)

### 4. Never depend directly on things we don't control
**The problem, in plain words:** HUB-DESIGN reads Claude Code's private files (`~/.claude/projects/*.jsonl`,
`ai-title`, `cost-state`, …) and depends on Omarchy and Remote Control. Nobody promised those files will stay the
same. Anthropic can change them in any update without telling anyone. Then sprint-hub breaks one morning and nobody
can see why. A recruiter who tries the demo without Claude or Omarchy can't run it at all. That looks like a
project held together with tape.

**The fix:**
- **Adapters.** Everything outside our control sits behind one small interface in its own module:
  `AgentRunner` (Claude Code), `ThemeSource` (Omarchy), `Notifier` (notify-send), and later `UsageSource` (the
  Claude logs). The rest of the code talks only to the interface.
- **Documented things first.** Starting runs uses only documented CLI flags (`--model`, `--session-id`,
  `--resume`). Done detection uses a documented Claude Code **hook** (`Stop` / `SessionEnd`), not log parsing.
  Undocumented logs are used only for nice-to-have data (tokens, chat titles), never for the core loop.
- **A fake for each adapter.** `FakeRunner` simulates a Claude run (ticks a checklist, then reports done). Tests and
  `hubd --demo` use it, so anyone can run the full loop without Claude, Omarchy or my data.
- **Fail soft and say why.** If an undocumented file changes, the parser skips what it doesn't know and shows a
  warning. It never crashes. `hubd doctor` checks the installed `claude` version, its flags and the hook, and
  tells you what is wrong.
- **Contract tests.** Real samples (anonymised) of every outside format live in `tests/fixtures/`. When Claude Code
  updates, run the tests again with a fresh sample and you know at once whether something broke.

---

## Versions

### 0.2.0 — Core loop, laptop only (Sprints 1–2, ids `101`–`114`, then `2xx`)
Start a step, watch the checklist live, the run ends, review it, approve (local merge) or request changes.
Runs fully in demo mode. Tests and CI are green.

Tools (the only ones allowed in 0.2.0):

| Tool | Why |
|---|---|
| Python 3.12 + uv | Same as v1, installs without sudo. |
| FastAPI + uvicorn | HTTP API + SSE with little code. |
| pydantic + python-frontmatter | Validate the md files and give clear errors. |
| watchfiles | React to file changes without polling. |
| Svelte + Vite + TypeScript | Live UI with little code. |
| git CLI, notify-send | Already on the machine. |
| pytest, Playwright, ruff, GitHub Actions | Tests, one e2e test, lint, CI. |

Cut from HUB-DESIGN's MVP: SQLite (an in-memory index rebuilt from the files is enough for one user), APScheduler,
markdown-it-py, Syncthing, Obsidian, ntfy, Tailscale, Remote Control. Each one can come back in a later version, with an ADR.

### 0.2.1 — App window (Sprint 2, step `215`)
sprint-hub opens as its own window (Chromium `--app`, no tabs or URL bar) with `SUPER + SHIFT + P`, and starts hubd if needed.
Ctrl+1/2/3 for the screens if the app window allows it. No new tool: Chromium and Hyprland are already on the machine.
A Rust/Tauri window can replace it later, with an ADR.

### 0.3.0 — Daily use (Sprints 3–5)
Things that make Anis use it every day instead of v1:
Omarchy theme and the Settings screen (both moved from 0.2.0 on 2026-10-19),
deadlines file + reminders (asyncio loop + notify-send), overdue on Today, manual tasks (`by: me`), questions inbox
(read-only), command palette, systemd user service, one-time read-only import of every project in `projects.toml`.

**Weekly planning** (new, from Anis 2026-10-16), same rules as the `new-sprint` skill:
- Read `hours:` from step frontmatter. Actual hours = agent time (run start → run-ended hook, recorded by hubd for every run) + Anis's own time not overlapping a run (entered on approve), written as `Time: <h> h (agent <a> h)` in PROGRESS.
- Sprint bar on the Project screen: planned / 15 h and actual / 18 h; turns red over budget.
- **Week view** on Today (removed in 0.7.0): this week's `work` sprint and `personal` sprint across all projects, hours done vs planned, days left in the week. Warns on two sprints in one track, or none in `work`.
- **Project ETA**: remaining sprints and hours, finish week (weeks removed in 0.7.0), with the calibration factor (actual ÷ planned over the last 3 closed sprints).
- Data only from the md files (zero tokens). No calendar sync.


### 0.4.0 — Chat in the app (Sprint 6)
Moved ahead of "Away from the laptop" (Anis, 2026-11-09). New chat is the home screen: the app opens on it. Claude
runs in the page through the documented headless mode (`claude -p`, stream-json in and out, `--session-id` /
`--resume`), behind a `ChatRunner` adapter with a fake for tests and demo (rule 4). Model, effort and project pills, a
`/` menu, project / sprint / step context, permission prompts in the page, tool calls, open chats in the sidebar,
a markdown subset without a new tool. Also: Ctrl+W asks before closing the app window, and a second window can be opened.
Each project can have its own Hyprland workspace (`workspace: 2`–`9` in `project.md`): a step run opens its terminal
there (613a), the hub shows the number and `w` jumps to it (613b).

### 0.5.0 — Away from the laptop (Sprint 7)
Shipped: close a sprint (701, 702), Remote Control on runs (703), ADRs 0002–0004 (704), approve from a file edit (705),
Syncthing + Obsidian set-up and `docs/phone.md` (706), the Sprint 6.5 graph and Explainer (651–663b), e2e and check pass (710a, 710b).
Cut or moved: ntfy phone push (707, 708, 709) parked to a later version; screenshots on the phone not planned yet;
close sprint has no `c` key, it is `Ctrl+K` → "Close sprint"; Syncthing is not installed on the laptop yet (`hubd doctor` warns).
Close a sprint at week end (moved from 0.3.0 on 2026-11-01): move unfinished steps to the next sprint, ask for actual hours.

Review and approve from the phone without building an app:
Syncthing + Obsidian approve flow, `--remote-control` on runs.
Each of these new tools needs its ADR first. If one ADR can't justify its tool, cut that feature.
Phone push (ntfy over Tailscale, steps 707–709) parked on 2026-11-29 (Anis): 707 waited for ADR 0003's Decision,
and 0.6.0 helps more every day. 0.5.0 ships with 701–706 plus the check pass (710a, 710b).

Screenshots on the phone (Anis, 2026-11-29, to plan, no step yet): the agent takes screenshots during a run and saves
them in the vault, so Syncthing brings them to Obsidian on the phone. Open: what is shot (the web page it builds, the
whole screen, the terminal), with which tool (`grim`, Playwright), and whether ntfy attaches one. After step 706.

**Sprint 6.5, inside 0.5.0 (Anis, 2026-11-25; Sprint 7 paused after 701, resumes at 702):** a code graph and an
explainer per project. Chat on the full screen in a reading font (651, 652). graphify builds a code-only graph (free)
for each project that turns it on (654–656). Claude uses the graph in chats and the nodes it names light up (657, 659).
The Graph pane, and the chat + graph split view (658a, 658b). The Explainer tab: one scroll page, 9 fixed sections,
stages by project type, a weak-spots block from the graph, refresh with its cost shown first (660–662).
e2e and the check pass (663a, 663b). Docs go into the graph only when Anis asks in a chat.
**Rule 2 exception:** graphify is a 5th new tool in 0.5.0 (rule 2 says max two). It has its own ADR,
`docs/decisions/0004-graphify.md`; the phone tools above are ADRs 0002 and 0003 (704). If ADR 0004 can't justify it, cut the feature.

### 0.6.0 — Focus (Sprints 8–10). Shipped 2026-12-17
Added 2026-11-29 (Anis), ahead of 1.0.0. Anis runs steps in bulk, then checks; plans one or two days ahead, before
sleep; ping-pongs between two thinking projects while a vibe project runs alone. Design: canvas "Hub Week + Internship".
No new tool.
- **Sprint 8, sprint review. Shipped 2026-12-04** (steps 801–814b). Cut or moved:
  approve never pushes (Anis, 2026-11-30): pushing moved to a Push panel, `P` (812–813), a button per project, `push: false` keeps
  one local; the client report PDF is the browser's Save as PDF (no new tool); the sprint flow is opt-in per project (`review: sprint`).
  Every step of a sprint goes onto one `sprint/<n>` branch from the project's base; a
  finished step merges into it by itself, so the next step starts from all earlier work. One review per sprint: the
  whole diff (diff view, moved from 1.0.0) with a tab per step, each step's report, checklist and hours; request changes
  on one step reruns only that one. Work projects get a client report (md, PDF on request) Anis edits before approve.
  Approve sprint merges into base locally and closes the
  sprint (701); it never pushes (see above). Bulk run (added 2026-11-30, Anis): queue the next N steps of a sprint; each starts when the last one
  finished and merged, never asks Anis (it takes the recommended choice and logs it for the review), and the queue stops
  at the first step that does not finish or at a step marked `Bulk: no` (one that needs Anis).
- **Sprint 9, day flow. Shipped 2026-12-16** (steps 901–911b). Tomorrow replaces
  Today: per project a **goal** (the last step wanted), on or off, and a mode, **with me** (each step checked, the next
  starts after "checked") or **alone** (runs to its goal, checked in the sprint review); the day and night shifts; Anis's
  own time per project in one tap (replaces 1.0.0's daily log and time per step). Now shows lanes A, B, C… in the day's
  order and a Needs you panel (`\` hides it); the app opens on it. **Start the day** is one key; nothing starts at boot
  or outside a shift, and a `Bulk: no` step always waits in Needs you. Checked is not approve (approve stays in the
  sprint review; `review: step` projects approve on the Step page). The Today and per-step Review pages are gone.
  Cut or moved from the plan above and the mockups (Anis, 2026-12-11): no thinking/vibe kinds and no V lane (any number
  of projects, more than 2 *with me* warns, never blocks); no "number of steps" per project, a goal instead; **Start the
  day** instead of starting at boot; the `@` mail lane moved to Sprint 10; "This week" (sprint tracks, two-sprints
  warning) went with Today and is not rebuilt. Steps are the unit, not hours: agent minutes per step are already
  recorded (median 13 min over 218 runs on 2026-11-29).
- **Sprint 10, internship project. Shipped 2026-12-17** (steps 1001–1011b, **0.6.0 released** once Anis approves 1011b).
  The internship folder `~/Projects/personal/internship` is the hub's Internship project (`type: internship`, a folder
  that is not a repo) with four tabs: **Mails** (real folders `to-check/`, `to-send/`, `sent/`, `replies/`; `y` checked,
  `c` copies the `send_mail.py --send` command, `s` marks sent; the hub never sends), **Applications** (forms and portals
  with deadlines), **Leads** (fit × chance, `tracker.csv` has a `chance` column), **Search runs** (`search-log.md`, `r`
  starts a run as a chat). A daily "check replies" step reads Gmail through Claude's connector and only suggests status
  changes; in Replies Anis confirms (`y`) or skips (`n`) each one; no mail password in hubd. The `@` lane joins Now and
  Tomorrow (what waits to be checked or sent sits in Needs you). Cut or moved: no new tool; nothing in the internship folder
  is committed (it has no git history and holds private data); "check replies" makes one step per day through
  `POST /internship/replies/step`, no screen or Tomorrow rule calls it yet (questions in `sprint/questions/1008.md`,
  open); a search run starts as a chat because steps cannot be created from the app before 1.0.0.

### 0.7.0 — Reports and review (Sprint 11). Built 2026-12-22, steps 1101–1118
Released once Anis approves the sprint. Added 2026-12-22 (Anis), ahead of 1.0.0. Anis runs steps in bulk, then checks
them one by one. This version makes the checking fast and fixes what annoys him every day.
- **A report per step, in every project**: `~/Hub/projects/<p>/reports/<id>/report.md` with pictures and short videos next
  to it. Md, not HTML: the hub draws it now, the phone app reads the same files in 0.8.0. Videos are made small, and leave
  the vault when the sprint closes.
- **One Review page** (`0`): every finished step that waits, its report, `y` checked, `u` undo, `c` changes, `d` code, then the
  sprint's approve. One browser test walks it all, from planning the day to the approved sprint.
- **Fixes**: selected rows never hide under a list's header, a readable collapsed sidebar, a chat does not take the
  keyboard when it opens, today can be planned (also after midnight), a step with no code no longer blocks its sprint.
- **Dependencies** (`needs:`) and **a new step from the app** (`n`, written in a chat), both moved here from 1.0.0.
- **Internship**: searching happens on claude.ai with a prompt the hub prepares; Claude Code checks and records.
- **Removed**: calendar weeks (week view, finish week, overdue flags). Remote Control is off by default.
- Not built: step runs inside the hub's own chat (the terminal does the job, the gain would mostly be looks).
- Changed from the plan: a need is *in* when it is merged into the same sprint or approved, checked alone is not enough; a new
  step needs the `new-sprint-step` skill in Claude; the claude.ai search is started by hand from a copied prompt.
- Moved, no step yet: hubd takes a run that waits for a background command for finished (seen in 1117: it merged early and
  stopped the bulk run); a colour per project fixed in `project.md`.
- No new tool. ffmpeg is already on the machine and optional: without it, videos stay as they are.

### 0.8.0 — Two sprints at once and the phone app (Sprint 12). Built 2026-12-22, steps 1201–1222
Released once Anis approves the sprint.

**Two sprints at once** (1201–1208, added by Anis): a sprint marked parallel runs in its own folder with its own bulk queue,
beside the current one, and each is approved on its own. In the same steps, moved here from 0.7.0: a bulk run waits for
Claude's background command, and each project keeps one colour and short name.

**The phone app** (1209–1222). Moved up from Parked (Anis): the rule "only after the internship applications are sent" is
dropped for it. A native Android app in Kotlin. Syncthing copies files between phone and laptop: no server, no Tailscale, no
Remote Control.
- **The files** (`docs/phone-format.md`): hubd writes one state file and the step chats, the app writes a new signed file
  per tap. Nobody edits a file of the other, so Syncthing makes no conflict copies.
- **On the phone**: what needs Anis and what runs; reports with pictures and video; checked, ask changes, approve a step or a
  sprint; answer questions; plan today and tomorrow; tick deadlines; read a step chat and write to it.
- **Checked together** (1222): `scripts/phone-walk.py` taps through the app on the emulator against a demo hubd, from a running
  step to the approved sprint, and through a laptop that is off, files in the wrong order, a file twice and a forged one.
- Changed from the plan: Kotlin, not Flutter, so nothing of the IDC app is reused. The app does not read or write the vault's md
  files, but for the reports it shows. Messages to step chats were not in the first list.
- Limits, by design: a change arrives with the next sync, not at once; the laptop must be on for anything to run; live
  permission prompts cannot be answered from the phone; the app never starts a run by itself, but **a message can make a
  finished step run again**.
- Moved, no step yet: take a project out of the day plan from the phone; turn off `verdict:` in synced step files, which are
  not signed; own hours count twice when two sprints ran on the same days; after a parallel sprint is approved first, the
  next one does not become current by itself.
- New tools: Kotlin with Gradle, and Syncthing, which is not installed on the laptop yet. ADR 0005 (the app) has its options, and
  ADR 0002 (Syncthing) still lacks its Decision. TODO(Anis): Decision and Why of both.

### 0.9.0 — The phone app in its new design (Sprint 13). Built 2026-12-23, steps 1301–1315
Released once Anis approves the sprint.

Designed with Anis first (1301, 1302): one page per project instead of four tabs, and one list of everything behind `+`.
- **What the phone gets from the laptop**: the colours of the running Omarchy theme, a pixel icon per project, what a step
  will do before it runs, a bulk run as one thing to check, the reports of approved sprints. Old finished steps stay away.
- **Chats** always arrive, or phone and laptop say why not.
- **The app**: the new look, the project page, the list, report, chat, tomorrow, settings, a few swipes, and notifications
  that open the right place. No server: the app itself makes them.
- Only new fields in `docs/phone-format.md`: the app of 0.8.0 still reads the files.
- **Checked together** (1315): `scripts/phone-walk.py` answers a question, asks changes, gets the notification of the rerun with
  the app closed, checks, plans tomorrow and approves the sprint, on the emulator against a demo hubd; also a bulk run and the
  bad cases of 1222. Not on a real phone yet.
- Changed from the design: solid bars instead of glass, because scrolling comes first; no `+ chat`, `+ project` or resting
  projects in the list.
- Waits for Anis's yes, so not in these steps: start or stop a run from the phone, a new chat or project, allow a command,
  mails and applications on the phone.
- No new tool.

### 0.9.1 — Bulk runs that never fill the PC (Sprint 14, steps 1401–1408)
Added 2026-12-23 (Anis), ahead of 1.0.0: the PC froze on 22 and 23 December while runs filled its 16 GB.
A RAM limit per run, a queue that waits until there is room, and two profiles: Away and Laptop.
- **Fence** (1401): every step run lives in a systemd scope with a RAM limit the kernel keeps. A run that takes too much loses
  the program that took it; the desktop and the other runs go on. Not in the fence: Docker containers, chats in the app and
  terminals Anis opens himself. How it works: `docs/HUB-DESIGN.md`, section 5.
- **Room** (1402–1404): steps have a size, a bulk step starts only when it fits, one emulator at a time, and hubd learns from
  the real peaks. Since 1402 a step waits in its queue until it fits; since 1403 one run at a time has the emulator,
  a step that waits long gets its turn, and nothing starts on a full disk. Since 1404 hubd keeps each run's real RAM peak and
  guesses the size of a step without `Size:` from it: `docs/HUB-DESIGN.md`, section 5.
- **Away and Laptop** (1405–1407): how much the runs may take, and what waits and why, on the laptop and on the phone.
  Since 1405 hubd knows the two profiles: 9 GB when nobody is at the PC, 4.5 GB when Anis is, by itself or by his choice.
  Hyprland says whether somebody is there: `docs/HUB-DESIGN.md`, section 5. Now shows it on the laptop (1406), the project
  page and the settings on the phone (1407).
- **Checked together** (1408): `scripts/night.py` runs three bulk runs at once against a real hubd, everything 1 to 30, with
  stand-ins for `claude` that take RAM: the budget is never passed, the big step gets its turn, one run at a time has the
  emulator, a program that goes wild is stopped alone, and a restart of hubd in the middle loses nothing. Not a real night yet.
- No new tool: systemd already runs hubd.

### 0.10.0 — The phone steers (Sprint 15). Built 2026-12-24, steps 1501–1515
Released once Anis approves the sprint.

Added 2026-12-23 (Anis), ahead of 1.0.0. He decided in the terminal that the phone may do more, and that the app then opens only
with a fingerprint.
- **Safe first** (1502, 1503): only signed taps change something, so a `verdict:` in a step file does nothing any more; a tap
  that starts or stops something counts for 30 minutes; a permission answer holds the hash of what he saw. Why this is safe:
  `docs/HUB-DESIGN.md`, section 8.
- **Start and stop** a step or a bulk run (1504, 1505), a full `+` page with every project and all its sprints (1506).
- **Chats** without a step, a new chat in any project or a general folder, a new project (1507–1509).
- **Permission questions** answered on the phone (1510, 1511).
- **A microphone** in every message field, and pictures from the phone to Claude (1512–1514).
- **Checked together** (1515): `scripts/phone-walk.py steer` opens the app with a finger, starts a step, answers its permission question,
  stops it, opens a chat, allows one command and denies one, sends a picture and stops Claude, on the emulator against a demo
  hubd. Not on a real phone yet. The review closed one hole: hubd refuses requests from a web page that is not on this PC.
- Known gaps: the vault's other files are not signed (`docs/HUB-DESIGN.md`, section 8); a step started alone from the phone stays
  open when Claude is done; a phone clock that runs up to 1 hour ahead makes the 30 minutes longer by that much.
- Not in it: internship mails and applications on the phone.
- No new tool.

### 0.11.0 — Usage and resources (Sprint 16). Built 2026-12-25, steps 1601–1612
Released once Anis approves the sprint. Step 1613 tries the app on his own phone after that.

Added 2026-12-23 (Anis), ahead of 1.0.0.
- **Usage** (1601–1604): how much of each Claude account is used, from Claude Code itself (`claude -p /usage`, no tokens), and what
  each project, run and chat takes of the PC. On a Usage page (`U`) and on the phone. How it works: `docs/HUB-DESIGN.md`, section 5.
- **Esc Esc** stops Claude in a chat at once, and on a running step after one question (1605).
- **Animations** on both (1606, 1607): short, a key never waits for one, and off with the system's own setting.
- **Files Claude made** for Anis open on the phone and go on to other apps from there (1608).
- **The laptop's screen on the phone, for one test** (1609–1611): a `test` button on a report that has a `Test:` line. Tried with Anis on
  his phone in 1609; the button itself only on the emulator, without the real AVNC and Tailscale.
- **Chats** (1611a–1611d, added 2026-12-25): every answer reaches the phone, with a notification; one more chat always opens; a finished
  step can be talked to while another one runs, in a folder of its own; a chat in any folder of the PC.
- **Mark a step done from the phone** (added in 1612, Anis).
- **Checked together** (1612): the whole diff, all suites, and `scripts/phone-walk.py`, also with a new part `new` for this version.
- Changed from the plan: the screen share was to be a button only; Anis also wants buttons for apps on it, that is Sprint 17.
- Known gaps: the phone's numbers of the PC are up to 5 minutes old unless its usage page is open; the phone does not say that a finished
  step's chat works in a folder of its own.
- New tools: wayvnc, sway and Tailscale on the laptop, AVNC on the phone, and the Python package `cryptography`; all but the last are
  needed only for the screen share. ADR 0006 has the options. TODO(Anis): its Decision and Why.

### 1.0.0 — Insight (Sprints 17–18)
Sprint 17: chat history, apps of the laptop on the phone, more Claude accounts, internship on the phone. Sprint 18: tokens per step,
the Chats and Planning chat screens from the mockups.
Tokens and chats read the undocumented Claude logs through `UsageSource` (rule 4).

### Parked (not planned)
Agent screen (skills, usage, setup), stats, weekly summary, `.ics` feed, skill health,
phone push over ntfy + Tailscale (707–709, ADR 0003).
Unpark only with an ADR, and only after the internship applications are sent.
