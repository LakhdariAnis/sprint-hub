# sprint-hub

<!-- **TODO(Anis): write the pitch in your own words (2–4 sentences).** Guiding questions:
1. What problem did you have that made you build this? Name one concrete moment.
2. ROADMAP rule 1 says lead with the system: an event-driven daemon, a state machine over plain markdown files,
   and a human review gate before anything is merged. Do you agree with that order, or does something else come first?
3. What should a reader know after the first sentence, before they try the demo?
-->

## Try it

Needs `uv` and Node 24. No Claude, Omarchy or your own projects needed: the demo runs on built-in data with a fake runner.

    cd web && npm ci && npm run build && cd ..   # once: builds the UI that hubd serves
    uv run hubd --demo

Open http://127.0.0.1:8765/. Keys: `1` Chat, `2` Now, `3` Tomorrow, `4` Projects, `5` Questions, `6` Settings, `0` Review, `U` Usage; `j`/`k` (or arrows)
walk a list, `h`/`l` move between columns, `Enter` opens, `Esc` goes back, `b` hides the sidebar, `Ctrl+K` or `/` opens
the command palette, `e` shows the errors; on a Project page `Ctrl+K` → "Close sprint" closes the sprint under the cursor. On the Step screen `s` starts a step and `f` finishes a run whose end never
arrived; on a done step `y` marks it checked, and `a` approves a `review: step` step; `B` queues a bulk run, `P` opens Push, `E` edits a client report. `?` shows all keys. A project opens on the step that needs
work, a step on its current task.

The app opens on Now (`n` opens New chat). In the demo it talks to a fake Claude; with `uv run hubd` and `claude` installed it runs the
real one in the page (`claude -p`, stream-json). Chat keys: `n` opens New chat from anywhere, `c` or `i` puts the cursor
in the message box, `Enter` sends, and `/` in the box opens the menu (`/model`, `/effort`, `/project`, `/sprint`, `/step`, `/clear`). When
Claude wants to edit a file or run a command, `a` allows it, `d` denies it, `A` allows it for the rest of the chat. `Esc Esc`
stops a running answer (on the page of a running step it stops the run, after one question), `x` closes the chat, `R` renames it. Open chats stay in the sidebar under OPEN, also after a hubd
restart. Three Claude processes stay open; for one more the chat that was idle longest steps back until its next message, and up to six
can work at once.

`/project` › `folder…` starts a chat in any folder of your home: type the path (`Tab` completes) or pick one. Not in the home folder
itself, `~/.ssh`, `~/.gnupg`, `~/.config`, `~/.local`, `~/.claude*` or the vault. A folder with Claude settings of its own is refused until you ran
`claude` in it once.

### Set it up on your own projects

In this order, from this repo:

1. List your projects in `~/.config/sprint-hub/projects.toml`:

       [[project]]
       name = "my project"
       path = "~/Projects/my-project"

2. `uv run hubd init` creates the vault (`~/Hub`, or `HUB_VAULT`) and `projects/my-project/` with its `project.md`
   and an empty `steps/`. Running it again changes nothing: a project already in the vault is never rewritten, and one
   you removed from `projects.toml` stays. A project whose path does not exist is skipped with a warning.
3. `uv run hubd import` writes one vault step per spec in each repo's `sprint/` (`uv run hubd import my-project` for one
   project). It reads the repos and writes only in the vault. A step from a closed sprint (`sprint/archive/`), or
   whose branch is already in a remote branch (pushed = reviewed), imports as `approved`; running it again also moves
   such a step from `todo` or `done` to `approved` and leaves every other step file as it is.
4. `uv run hubd install-hook` adds the hub hook to the `settings.json` of every login (`~/.claude`, `~/.claude-personal`, `~/.claude-backup`), so hubd hears when a run ends or waits for you, and Claude hears what you write to a step from the phone, and your yes or no to a permission question. Run it again after an update: `hubd doctor` says when the one in `~/.claude` is old.
5. `uv run hubd install-service` runs hubd from login on (see below).
6. `uv run hubd doctor` checks all of the above; every line should be `✔`.

After that, a project added to `projects.toml` and a new spec in a repo's `sprint/` show up by themselves.

- **Deadlines**: one line each in `~/Hub/deadlines.md`, `- [ ] 2026-11-05 PFE report draft #school [[sprint-hub/301]]`
  (tag and step link optional, `[x]` = done). Now lists the next 7 days, overdue first in red.
- **Manual steps**: `by: me` in a step's frontmatter; its `## Tasks` are the checklist, `x` on the Step screen ticks one.
- **Questions**: an agent writes `- [ ] question` to `sprint/questions/<id>.md` in the repo; answer with
  `- [x] question → answer`. Key `5` opens the inbox of open ones.
- **Theme**: `hubd serve` takes the colours of the current Omarchy theme and follows a theme switch live.

### Open it as an app window

`bin/sprint-hub-app` starts `hubd` if it is not running, then opens sprint-hub in a small window of its own
(`scripts/app_window.py`: WebKit, no browser; needs `python-gobject` and `webkit2gtk-4.1`), or focuses it if it is already open. On Omarchy (Hyprland), bind it in `~/.config/hypr/bindings.lua`:

    o.bind("SUPER + SHIFT + P", "Sprint hub", "/path/to/sprint-hub/bin/sprint-hub-app")

`bin/sprint-hub-app --new` always opens one more window (same `hubd`, own screen and cursor); bind it too if you want:

    o.bind("SUPER + SHIFT + ALT + P", "Sprint hub (new window)", "/path/to/sprint-hub/bin/sprint-hub-app --new")

On a chat or a step, Ctrl+W closes that row and shows the next one; the window stays. Everywhere else, and for Alt+F4 and
the close button, the browser asks "Leave site?" first. In a normal browser tab the browser keeps Ctrl+W.

This runs the real `hubd` on your vault, not the demo. Closing the window leaves `hubd` running.

### Code graph and explainer

For a project you choose, hubd can draw how its code is connected and write a one-page explainer of it. Both are
**opt-in per project**: nothing is built until you press `G` on that project's page (graph on or off, saved in
`project.md`). The demo has it on for `demo`.

- **Needs `graphify`** (a separate Python tool, `graphify` on your `PATH`). Without it the graph stays off; the demo
  uses a built-in fake graph instead. The graph files live in the hub's own folder, never inside your repo.
- **Graph**: the Graph tab of the Project page and, in a chat whose project has the graph on, `g` (or the Chat | Chat +
  Graph switch) opens the map next to the chat. Claude can query it from the chat, and the nodes it names light up.
- **Explainer**: the Explainer tab (`e`) is one scroll page with 9 fixed sections and stages that fit the project
  `type:` (ml, app, robotics or report). It needs the graph on. `R` refreshes it. The file is `explainer.md` next to `project.md`.
- **Costs**: building and refreshing the graph is code only and free (no model, no tokens). Writing or refreshing the
  explainer is one Claude turn and spends tokens (about $0.10–0.30); hubd shows the cost and asks before it runs. Docs go into
  the graph only when you ask for it in a chat, and that costs tokens too. The weak-spots block of the explainer is
  rebuilt from the graph for free.

### Usage

`U`: how much of each Claude account is used (the 5 hour and the weekly limit, also in the top bar), and what every project, run and chat
takes of this PC, the biggest first. `Space` unfolds a row, `Enter` opens the run or chat, `x` stops it after one question.

The limits come from Claude Code itself (`claude -p /usage`, every 5 minutes, no tokens); hubd never sees a login. What a run or chat takes
is counted in its systemd scope; without a systemd user session those numbers are missing. A number that is not known says so, it is never 0.

### Files Claude made

Claude puts a finished file you asked for (a PDF, a picture, a report for a client) in the `files/` folder of its step or chat. It stands
under the report and in the chat, on the PC and on the phone. Up to 20 MB each and 200 MB together go to the phone, the rest says "only on the
laptop". Nothing of the internship project goes.

### The phone app

A native Android app (Kotlin, Compose) in `android/`. There is no server: Syncthing copies the vault, hubd writes one
`phone/state.json` for the app, and each tap in the app is a new signed file in `phone/inbox/` that hubd acts on. Set-up, about 30
minutes: [docs/phone.md](docs/phone.md); `uv run hubd doctor` checks it. The files: [docs/phone-format.md](docs/phone-format.md).

- **A project is one page**, its open neighbours are tabs on top: the question it asks with the answers as buttons, the bulk run,
  approve, the steps of the sprint, the next deadline, old reports. A swipe goes to the next tab.
- **`+` is the list of everything**: what needs you in any project, the plan, all projects, and the wheel for the settings.
- **A step opens what fits**: before it runs what it will do, while it runs its chat, after that its report with pictures and video.
  There you tap *Checked*, *Ask changes* or one of the designs it lets you pick from. After a bulk run the last report checks all of its steps.
- **It opens only with your fingerprint**, and so does the key that signs your taps: without your finger nothing is shown or sent.
- **Start and stop**: a step from its page, a bulk run from its sprint. A tap that starts or stops something counts for 30 minutes.
- **Mark done**: a step whose chat is still open or stopped, or one you did without sprint-hub. It then waits for your check.
- **Chats and projects**: a new chat in a project, a general folder or any other folder of the PC, and a new project from one message. Speak a message with the
  microphone, or add pictures from the gallery or the camera.
- **Permission questions**: the card shows the whole command and its folder. *allow once*, *no*, or in a chat without a step *allow every …
  in this whole chat*. The answer counts only for exactly what you saw. Step chats need the hook of 0.10.0 (`uv run hubd install-hook`).
- **Usage**: the first line of the `+` page shows the Claude limits and the PC. A tap opens who takes it, new about every 10 seconds.
- **Files to send**: a tap opens a file Claude made, the arrow gives it to WhatsApp, Gmail or any other app.
- **Test on the laptop**: a report with a `Test:` line has a `test` button. It shows a screen of the laptop in AVNC, over Tailscale, for at
  most 30 minutes. `done`, *Checked* and *Ask changes* turn it off, and so does `S` or the popup on the laptop.
  What to install: [docs/phone.md](docs/phone.md#10-try-a-step-on-the-laptops-screen).
- **Tomorrow**: the goal and the mode of each project for today and tomorrow, and the deadlines.
- **Step chats**: read what Claude wrote and write back. Claude gets a message while it works, when it waits, or in a chat
  that is opened again for it, so a message can make a finished step run again.
- **Notifications**, off until you turn them on: Claude asks, a run ended or stopped, Claude answered in a chat. A tap opens that chat or report. The app makes them
  itself from the synced files; it has no internet permission.
- **Limits**: a tap arrives with the next sync, and the laptop must be awake. Starting the day, pushing, mails and applications
  stay on the laptop. The app says "waiting for the laptop" until hubd answered, and refuses to act on a result you have not seen.
- **Off by default**: `phone = true` in `~/Hub/hub.toml` turns it on, `uv run hubd phone pair` shows the code to type in the app.

### Away from the laptop

- **Close a sprint**: on a Project page put the cursor on a sprint, press `Ctrl+K` and pick "Close sprint". The panel shows
  planned and actual hours, the steps that move to the next sprint and the new factor. Type your own hours (not in a run),
  `Enter` closes, `Esc` cancels.
- **Obsidian** can read the vault `~/Hub` on the phone, but no longer approves: a `verdict:` in a step file does nothing
  since 0.10.0. Approve in the phone app, whose taps are signed. hubd warns when Syncthing left a `sync-conflict` copy.
- **Remote Control**: off by default. With `remote_control: true` in `project.md` (or on one step) a run starts with
  `--remote-control "<project> <step id>"`, so it also shows in the Claude app on the phone, where you can answer its
  permission prompts.
- **Claude login**: `account:` in `project.md` picks it: `claude` (default `~/.claude`), `personal` (`~/.claude-personal`)
  or `backup` (`~/.claude-backup`). `A` on the Project page picks it (1, 2, 3). Each login's `settings.json` needs the hub hook.
- Phone pushes (ntfy) are parked, not in 0.5.0.

### Your day

The day is planned the evening before, or the same day, and run from one screen.

- **Tomorrow** (`3`): opens on tomorrow, and from midnight until 05:00 on today, the day about to start. A card per
  project with its steps. Pick a **goal** (the last step wanted), turn the project on, and set its mode. `m` switches it between **with me** and **alone**, `t` walks today, tomorrow and the day after, `d` and
  `n` turn the day and night shift on or off, `Enter` saves. Any number of projects may be on; more than 2
  *with me* projects warns and never blocks. The strip "Your time today" below the cards (`Tab`, then `0 . 1 2 3`) records
  your own time per project, and closing a sprint fills its hours box from it.
- **Start the day** (`Enter` on Now): nothing starts by itself at boot. One key starts every lane, A, B, C… in the
  day's order. Nothing new starts outside the day's shifts: a step due before a shift waits and starts when it opens.
- **With me / alone**: a *with me* lane runs one step, waits for you, and starts the next after you mark the step
  checked. An *alone* lane runs its steps one after the other up to its goal and is checked in the sprint review.
- **Checked** (`y` on the Review page or on a done step's page): "I looked at this step, it is OK, start the next". It is not approve:
  approve stays in the sprint review (a `review: step` project approves with `a` on the step).
- **Needs you** (the panel on the right of Now, `\` hides it, `j` `k` and `Enter` walk it, oldest first): steps to check,
  open questions, permission prompts, and lanes that stopped. A step with `Bulk: no` never starts alone: it waits here.

![Tomorrow: a card per project, goal, with me / alone, shifts, your time](docs/screens/tomorrow.png)
![Now: lanes A, B, C, the Needs you panel, steps today](docs/screens/now.png)

### Internship

A project with `type: internship` is the internship folder (`outreach/to-check/`, `to-send/`, `sent/`, `replies/`,
`tracker.csv`, `search-log.md`) shown in four tabs, `1`–`4`:

- **Mails**: the folders side by side. `y` marks a draft checked (it moves to `to-send/`), `c` copies the
  `send_mail.py --send` command for it, `s` marks it sent once you ran it.
- **Applications**: forms and portals with their deadlines.
- **Leads**: fit × chance, best first. `s` sets the status, `←` `→` the chance, `f` the follow-up date.
- **Search runs**: `search-log.md`, newest first. `r` copies a search prompt (built from `SEARCH.md`, without mail addresses
  or notes) and opens claude.ai, where the search runs; `c` opens a chat that checks the results you paste into it.

The hub never sends mail: approve only copies the command, and you run it. A daily "check replies" step (`r` on Mails starts
today's) reads Gmail through Claude's Gmail connector and only *suggests* status changes; in **Replies** `y` confirms one and `n` skips it.
No mail password is stored in hubd. What waits to be checked or sent shows on Now and Tomorrow as the `@` lane.

![Internship, Mails tab: folders, the mail to check, the send command](docs/screens/internship.png)

### Review

Key `0`, with the number of finished steps you have not checked yet: from one step or a whole bulk run, all projects on one page.

- `j` / `k` pick a step, `Space` and `Shift+Space` scroll its report. A `?` on a row: the report needs something from you.
- `y` checked, the next one shows; `u` undoes the last `y`. `c` asks for changes with a comment. `d` shows the step's code
  changes in place of the report. `a` approves a step of a `review: step` project.
- Once every step of a `review: sprint` sprint is checked, its row says **Approve sprint** and opens the sprint review below.

![Review: the finished steps on the left, the report of the one picked](docs/screens/review.png)

### Sprint review

Opt-in per project. In `project.md` set `review: sprint`: every step run then starts on its own branch made from
`sprint/<n>`, and when the run ends hubd merges it into `sprint/<n>` by itself, so the next step starts from all earlier
work. A conflict stops the merge and the next start, and says so. A step that changed no code, or one of your own (`by: me`),
has nothing to merge and does not hold the sprint back.

- **Review**: on a Project page, `Enter` on a sprint row (or `Ctrl+K` → "Review sprint") opens one review: an All tab with
  the whole diff, and a tab per step with its report, checklist, hours and diff. `h` / `l` switch tabs, `[` `]` walk files, `z` folds one.
- **Request changes** (`c`, on a step tab): type the comment, `Enter` reruns only that step; its fix merges into
  `sprint/<n>` again and the later steps keep their work.
- **Approve** (`a`): merges `sprint/<n>` into base, approves every step and closes the sprint. It never pushes.
- **Client report**: a project with `client: <name>` gets a Report tab. hubd writes `reports/sprint-<n>.md` in the vault
  from the step reports (one Claude turn, cost shown first); `E` edits it (`Ctrl+S` saves), "Save as PDF" prints it
  from the browser. Approve asks first if there is no report.
- **Push**: `push: false` in `project.md` keeps a project local only (no Push button). `P`, from any screen, opens the
  Push panel: every project whose base is ahead of its upstream; `p` pushes one, `a` all, `y` confirms. Never forced.
- **Colour and short name**: each project keeps one colour on every screen and a short name for the phone. Change them on Settings
  (`c` next colour, `s` short name), or with `color:` (`ac`, `y`, `o`, `g`, `m`, `r`) and `short:` (1 or 2 letters) in
  `project.md`.
- **Icon**: each project has a pixel icon, picked from its name ("ros2 car" gets a car), else a folder. `icon: <name>` in
  `project.md` picks another one. The names and the drawings are in `src/hubd/icons.txt`; a new icon is one more block there.

### Bulk run

On a `review: sprint` project, `B` on its Project page queues the next N steps of the current sprint. Each starts when
the last one finished and merged, from all earlier work, and never asks you: at every "ask Anis" point it takes the
recommended choice and logs it in `sprint/bulk/<id>-decisions.md` in the repo; the log shows in that step's tab of the
sprint review. A step with a line `Bulk: no — <why>` in its step file, a `by: me` step, or one that
needs a step outside the list ends the list before it.

The queue stops, with a notification and the reason, at the first step whose checklist is not all ticked, whose log ends
in `STOPPED:`, whose merge conflicts, or that runs over 4 h. `B` again stops a running queue; `x` stops a queue or forgets a stop.

When Claude ends a turn while a command still runs in the background, the step is not finished: the queue waits until Claude
wakes up and ends it. Open tasks with nothing in the background: the queue stops after 15 minutes without a sign of Claude, or
when its process is gone. All tasks ticked but something still runs, a dev server say: the step ends after 15 quiet minutes.

### Bulk runs at night

Start a bulk run in as many projects as you like: hubd starts what fits in the RAM, the rest waits and starts by itself.

- **Limits**: each run has a RAM limit that the kernel keeps. A run that takes too much loses the program that took it, the others
  and the desktop go on. This needs a systemd user session; `uv run hubd doctor` says whether runs have a limit.
- **Size**: a line in the step file, under its title: `Size: small`, `Size: medium` or `Size: big` (1.5, 3 or 6 GB). Without it hubd
  guesses from the project's last runs. `Uses: emulator` (or another word, like `gpu`): only one run at a time has it.
- **Waiting**: Now says what waits and why. After 30 minutes without RAM a step is next (unless your browser holds
  the RAM: then the others go on, one at a time). With less than 10 GB free on the disk
  nothing starts by itself. A step you start with `s` never waits.
- **Away and Laptop**: with nobody at the PC the runs may take 9 GB, else 4.5 GB. `v` sets it: Auto, Away or Laptop. The numbers
  are on the Settings page.
- **A finished step closes** by itself, with every program it started, a Gradle daemon or a server too. `o` opens its chat again.
- **The next morning**: a step's page shows how much RAM each run took at most, under its runs, and whether a program was stopped.

### Two sprints at once

For two sprints of one project that have nothing to do with each other. The project needs `review: sprint`. On its Project page:

1. `h` goes to the sprints, `j` / `k` pick one, `m` marks it **parallel**. This works until one of its steps starts.
2. `B`, `Enter` starts the bulk run of the current sprint. `B`, `Enter` again starts the parallel one beside it. Each queue has
   its own line, and its own card on Now; `x` stops one of them (it asks which).
3. When they are done, check the steps on Review (`0`) and approve each sprint, in any order.

If both changed the same lines, the second approve is refused: it names the files, merges nothing, and shows the commands that
fix it (merge the base branch into that sprint, by hand). Then approve again.

#### Talk to a finished step while another one runs

`o` on a finished step, a message to it, or changes you asked for: when another step or a bulk run holds the folder, the chat
opens in its own git worktree, `~/.local/share/sprint-hub/worktrees/<project>/step-<id>`, on the step's branch. The step that
runs and its queue go on as if nothing happened. The Step page shows the folder.

When the chat ends, its commits are merged into the sprint branch and the folder is removed. It stays when something is not
committed or not merged (a conflict), and the Step page says why. Fix it there, in the chat or by hand, and commit: hubd looks
again every minute. `sprint/setup.sh` runs in it first, as below. A step that stopped halfway keeps waiting for its folder.

#### The folder of a parallel sprint

`parallel: [16]` in `project.md` (with `review: sprint`) is for a sprint that has nothing to do with the current one. Its
branch starts from the base branch, never from an older sprint, and its steps run in their own git worktree,
`~/.local/share/sprint-hub/worktrees/<project>/sprint-16`, made at the first start. Your own folder keeps its branch and files.

`sprint/`, `.claude/commands/` and `.claude/settings.local.json` are linked into that folder when git ignores them, so
checklists, questions and decisions stay in one place. The links are listed in the repo's `.git/info/exclude`.

`sprint/setup.sh`, if the repo has one, runs once in a new folder before its first chat opens: install the dependencies,
copy `.env` (`$MAIN_REPO` is your own folder). It has 10 minutes. When it fails, the start is refused with its last line and
the next start tries again. Keep it in the repo, not in the vault: the vault is synced, a synced file must not be a command.

Approving the sprint removes the folder, with everything git ignores in it, but never what a link points at. With uncommitted
changes it stays, and a popup says where. The branches stay too. `o` on a step makes a missing folder again, at the same path.

A parallel sprint has its own bulk queue, next to the project's normal one: `POST /projects/<project>/bulk` with
`{"count": 5, "sprint": 16}` starts it. Without a sprint it takes the lowest one that is not parallel. When one queue stops, the
other goes on; `DELETE /projects/<project>/bulk?sprint=16` empties only that one. Two steps in the same folder still never run
together. A day lane takes no step of a parallel sprint. While both run, each new bulk run is told that a fixed port may be
taken.

Claude asks "Trust this repository?" once per repository, not per folder: a repo you already use with Claude does not ask.

### Dependencies

`needs: [1105, 1106]` in the frontmatter of a step's command file (`.claude/commands/sprint-<id>.md`): the step cannot start
before those are in. *In* means approved, or done and merged into the same `sprint/<n>`; checked alone is not enough. The
Project list, the Step page and Tomorrow show which step it waits for. A *with me* lane waits and goes on by itself.

### A new step

`n` on a Project page opens a chat for a new step of the sprint under the cursor: type what it should do, `Enter` sends, allow
the file writes, and the chat links to the new step. Claude writes it with a `new-sprint-step` skill, which must be
installed in your Claude (it is not part of this repo).

### Step reports

Every run is told to end with a short report in the vault: `~/Hub/projects/<project>/reports/<step id>/report.md`, its
pictures and videos next to it. A video over 5 MB is made smaller in the background when the run ends (needs `ffmpeg`,
optional: without it the file stays as it is). When a sprint closes, the videos of its steps move to
`sprint/archive/sprint-<n>/media/<step id>/` in the repo; text and pictures stay in the vault.
Read them on the Review page or on the step's own page, where `r` switches between report and spec.

### Run hubd as a service

`uv run hubd install-service` writes `~/.config/systemd/user/hubd.service`, shows the diff, asks y/N, then enables and
starts it. hubd then runs from login on (reminders need that), restarts after a crash and logs to
`journalctl --user -u hubd`. `uv run hubd uninstall-service` undoes it; `bin/sprint-hub-app` still works without it.

- **`PATH`** is copied from the shell that runs `install-service` (so `claude` under mise is found). Run it again after
  `claude` moves. **`WAYLAND_DISPLAY`** and the other desktop variables are read from `systemctl --user show-environment`
  each time hubd opens a terminal or a notification.
- Port 8765 taken: hubd logs one line and exits with 98; the unit does not restart on 98.
- **`git switch` on this repo changes the code the service runs.** The unit points at this repo's `.venv/bin/hubd`; a
  branch with a broken hubd means a broken service. Restart it after a switch: `systemctl --user restart hubd`.

## Screenshots

Taken from `uv run hubd --demo` (built-in data, fake runner).

![A chat in the demo: Claude's answer in Literata, a tool line, the cost line](docs/screens/chat.png)
![Chat and code graph side by side (g)](docs/screens/chat-split.png)
![Projects](docs/screens/projects.png)
![Step with its checklist and spec](docs/screens/step.png)

## How it works

The state diagram is in [docs/states.md](docs/states.md).

<!-- **TODO(Anis): write the state-machine section in your own words.** Start from [docs/states.md](docs/states.md) (the diagram).
Guiding questions:
1. Why may only the daemon move a step to `doing` and `done`, and only you to `approved` and `changes`?
   What would go wrong if Claude could mark its own step `approved`?
2. Where does the source of truth live (the markdown files), and what happens to the state when hubd restarts?
3. What is the review gate for, in one sentence?

**TODO(Anis): step 614 added `reopen` (daemon, `done` to `doing`).** Say in your words why a closed terminal may
bring a `done` step back to `doing` without your review, and why only the daemon may do it.

**TODO(Anis): `reset` (me, `doing`/`done`/`changes` to `todo`, `R` on the Step screen).** Say when you
reset a step instead of requesting changes, and why the daemon never does it.

**TODO(Anis): `mark_done` (me, `todo`/`changes` to `done`, `D` on the Step screen).** Say why work done
outside hubd still goes through review.
-->

## Tests and CI

    uv run pytest                  # API, model, runner and hook tests; no Claude needed
    uv run ruff check              # lint
    uv run python scripts/night.py # three bulk runs at once, 1 to 30: real RAM limits, 300 MB, half a minute (needs systemd)
    HUBD_REAL=1 uv run pytest tests/test_fence_real.py   # one run over its RAM limit; both show an `Out of memory` popup, on purpose
    HUBD_REAL=1 uv run pytest tests/test_resources_real.py   # what a chat and a run take of the PC, for real: 7 seconds, one busy core
    cd web && npm run build && npm run e2e   # browser tests on the demo (Playwright), about 6 minutes
    cd android && ./gradlew testDebugUnitTest lintDebug assembleRelease   # the phone app; needs an Android SDK
    uv run python scripts/phone-walk.py      # laptop and app together, on the emulator (android/emulator.sh start, app, finger)

The e2e tests (`web/e2e/`) start `hubd --demo` themselves; `HUBD_PORT=8766` keeps them off a hubd you already run. `tests/fixtures/` holds anonymised samples of the
outside formats (the vault files, the Claude Code hook input), so a change in those formats shows up as a failing test.
CI (`.github/workflows/ci.yml`) runs the first three on every push and pull request.

## Roadmap

Versions and scope: [docs/ROADMAP.md](docs/ROADMAP.md). Long-term design: [docs/HUB-DESIGN.md](docs/HUB-DESIGN.md).
Built, waiting for approve: 0.7.0 (reports and review), 0.8.0 (two sprints at once, the phone app), 0.9.0 (the phone app in its
new design), 0.9.1 (bulk runs that never fill the PC), 0.10.0 (the phone starts and stops runs, chats and answers permission questions) and 0.11.0 (usage
and resources, files to share, a test on the laptop's screen). Released: 0.6.0 (focus: the sprint review, the day flow and the internship project). Next: 1.0.0 (insight). The v1 Textual app is on `main` (tag `v0.1.0`).
