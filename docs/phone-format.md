# Phone format: what laptop and phone say to each other

Version **1**. hubd on the laptop and the Android app talk only through files in `phone/` in the vault (`~/Hub`).
Syncthing copies them. There is no server. The example files in `tests/fixtures/phone/` are part of this format: the
tests of hubd and of the app read the same ones.

## The files

| File | Written by | Removed by | What |
|---|---|---|---|
| `phone/state.json` | hubd | nobody | everything the app's lists show |
| `phone/chats/<project>/<step>.json` | hubd | hubd, when the step is approved | the last messages of a step chat |
| `phone/free-chats/<chat>.json` | hubd | hubd, when it is not in `chats` any more | the last messages of a chat without a step. New in 0.10.0 |
| `phone/resources.json` | hubd | nobody | what takes the PC, live while the app's usage page is open. New in 0.11.0 |
| `phone/files.json` | hubd | nobody | the files Claude made for Anis, and which are here. New in 0.11.0 |
| `phone/files/<id>` | hubd | hubd, when the file is gone or has no room any more | a copy of one of them. New in 0.11.0 |
| `phone/chat-reports/<chat>/` | hubd | hubd, when the chat is not in `chats` any more | the report of a chat, with its pictures and videos (→ Reports of chats). New in 1.0.0 |
| `phone/reports/<project>.json` | hubd | hubd, when the project has none any more | the reports of its approved steps |
| `phone/inbox/<id>.json` | the app | hubd, after its ack is in `state.json` | one tap |
| `phone/pictures/<name>` | the app | hubd | a picture that a tap names (→ Pictures). New in 0.10.0 |

- **One writer per file**, so Syncthing never makes a conflict copy. The app never changes a file that exists: not these,
  not a step file, not `deadlines.md`.
- Both sides write to a name ending in `.tmp` in the same folder and rename it, so nobody reads half a file.
- Everybody reads only the names in the table. `.tmp` files, Syncthing's own files and `*.sync-conflict-*` are not read.
- Reports stay the md files they are: `projects/<project>/reports/<step>/report.md`, with pictures and videos beside it.
  The app reads them there.

## Rules for every file

- UTF-8 JSON, one object.
- **Every field in the tables below is always there.** Nothing to say is `null`, `[]` or `{}`, never a missing field.
- A moment is ISO 8601 with its offset, in seconds: `2026-12-22T14:32:05+01:00` (`Z` is fine too). A day is `2026-12-22`.
- **No value that changes by itself**, such as "12 min" or "in 3 days": there is a moment or a day, and the app counts.
  Otherwise the file would be written and synced every minute.
- A step id is a string (`"301"`, `"01a"`), a sprint number is a number. `project` is the id: the folder name in
  `projects/`.
- No secrets, mails, contacts or applications in any of these files. A command that Claude asks for is there as it is, also
  when Claude wrote a password in it. The internship project shows counts only: its steps,
  sprints, questions and lane are left out, because they can name companies.

## `state.json`

| Field | What |
|---|---|
| `version` | `1` |
| `written_at` | when hubd wrote it. With no change hubd writes it again every 5 minutes, so this is "laptop seen" |
| `key_check` | which key the laptop holds (→ Key), `null`: not paired, no tap is accepted |
| `theme` | the colours of the PC, `null`: hubd cannot read them now, the app keeps the last ones |
| `profile` | how much of the PC the runs may use (→ `profile`). New in 0.9.1: a file of an older hubd has none |
| `usage` | how much of each Claude account is used (→ `usage`). New in 0.11.0: a file of an older hubd has none |
| `resources` | what takes the PC (→ `resources`), `null`: hubd did not measure yet. New in 0.11.0: a file of an older hubd has none |
| `screen` | the PC shares its screen (→ `screen`), `null`: it does not. New in 0.11.0: a file of an older hubd has none |
| `projects` | every project that is not archived |
| `sprints` | every sprint with a step in `steps` |
| `steps` | every step that is not approved, but the old finished ones (→ Old finished steps) |
| `bulk` | the last bulk run of each sprint, as one thing to check |
| `needs` | what waits for Anis, oldest first |
| `questions` | every open question |
| `deadlines` | every open deadline: all late ones, and up to 30 days ahead; by day |
| `plan` | two days, today and tomorrow as the laptop saw them |
| `places` | the names of the general folders where a chat without a project can start (`places` in `hub.toml`), those that are there now. New in 0.10.0: a file of an older hubd has none |
| `folders` | where the last chats ran, the last used first, 8 at most, each `~/…`: a `new_chat` can name one as `folder`. Never one of the internship project. New in 0.11.0 |
| `apps` | the apps of the PC that `screen_on` can open, by name, 60 at most: `{"id", "name"}`. Only those with a window of their own. It changes when apps come or go. `files`, `browser` and `terminal` can always be opened and are not in it. New in 1.0.0: a file of an older hubd has none, and then it opens no app |
| `chats` | the chats without a step (→ `chats`). New in 0.10.0: a file of an older hubd has none |
| `acks` | what happened to each tap |

The lists of the app are filters on `steps`. Running: `run` is not `null`. To review: `state` is `done`.

**`theme`**

| Field | What |
|---|---|
| `mode` | `dark` or `light` |
| `colors` | an object, name → `#rrggbb`. The names are those of `web/src/theme.css` without the `--`, always all 17: `bg`, `dk`, `dkr`, `lt`, `sel`, `mu`, `fg`, `fg2`, `fg3`, `ac`, `r`, `y`, `o`, `g`, `c`, `b`, `m` |

They are the colours the PC app shows, already corrected where a theme's text or state colour is too faint. When the theme
changes on the PC, hubd writes the file again.

**`profile`**

| Field | What |
|---|---|
| `choice` | what Anis set: `auto`, `away` or `laptop` |
| `now` | what holds now: `away`, the runs may use the PC fully, or `laptop`, they leave room for him. With `auto` it is `away` after 10 minutes without keyboard or mouse, or while the screen is locked |

**`usage[]`**: every Claude account of the laptop, `claude` first. Before 1.0.0 only those in use. hubd asks Claude Code every 5 minutes, and at
once when a limit started again or Anis logged in. The mail address of an account is never in a file of the phone.

| Field | What |
|---|---|
| `account` | its name, short: `claude`, `personal`, `work`. It never changes |
| `title`, `color` | what Anis calls it, and a name in `theme`: `colors`, each `null` when he set none. New in 1.0.0 |
| `login` | `false`: not logged in, so nothing can run in it. New in 1.0.0 |
| `used` | a project, a step that is not approved or an open chat uses it. New in 1.0.0 |
| `five_hour`, `week` | the 5 hour and the weekly limit: `{"percent", "level", "resets_at"}`. `null`: not known, never shown as 0 |
| `percent`, `level` | how much is used, a whole number; `ok`, `warn` from 80 or `full` from 95 |
| `resets_at` | when the limit starts again, `null`: Claude did not say. Once it is past, `percent` says nothing any more: show "not known" |
| `at` | when the numbers were read: their age. `null`: never |
| `why` | why the last look gave no number, or why one is `null`; `null`: nothing is wrong. With numbers they are those of `at` |

**`resources`**: the PC, and which project, run or chat takes it. The same object is in `resources.json`.

| Field | What |
|---|---|
| `at` | when it was measured: the age of all its numbers. hubd measures once a minute, but new numbers alone do not write `state.json`, so they can be 5 minutes old in a file that is up to date. Newer ones: `resources.json` |
| `pc` | the PC itself, a value it does not have or does not say is `null`, never 0: |
| `cpu`, `cores` | percent of all cores together, over the last seconds; how many cores |
| `ram`, `ram_total` | GB in use, without what the kernel gives back when needed; GB there are |
| `heat` | of the CPU, in °C |
| `fan` | the fastest one, turns a minute; 0: it stands still |
| `disk` | GB free on the disk of the vault |
| `battery`, `plugged` | percent; `true`: on the mains |
| `line` | for a small line: `cpu`, `ram`, `heat` and `fan`, each a list with one point a minute, oldest first, 30 at most, all four equally long. A point can be `null`. `cpu` is that of the whole minute |
| `projects` | what each project takes, the most RAM first: `project` (`null`: chats without a project), `ram`, `cpu`, `items`. It can be a project that is not in the `projects` of `state.json`, such as an archived one |
| `items` | its runs and chats, the most RAM first. `[]` for the internship and an archived project: only their sums |
| `kind`, `id`, `title` | `step` (`id` is the step), `chat` (`id` as in `chats`), or `job`: Claude writes something for the project, such as its explainer, and there is nothing to open. An item can be a step that ended and left a program running |
| `ram`, `cpu` | GB and percent of the whole PC, as in `pc`. `null`: not known, never shown as 0 |
| `programs` | the 5 biggest of it: `name` (the program only, never its command line), `ram`, `cpu`. Their sum can be less than the item's |
| `other` | `ram` and `cpu` of everything that is not of hubd: the browser, the desktop, terminals. With all of `projects` it is `pc` |

**`screen`**: only while the PC shares its screen (→ The screen of the PC).

| Field | What |
|---|---|
| `project`, `step` | the step it is for. Both `null`: it is on for no step (new in 1.0.0) |
| `app` | the id of the app that a tap opened last, `null`: none. New in 1.0.0 |
| `show` | `apart`: a small desktop that only the phone sees, `whole`: the real screen |
| `until` | when it goes off at the latest: 30 minutes after it went on |
| `secret` | where to connect and with which password, encrypted (→ The password of the screen) |

**`projects[]`**

| Field | What |
|---|---|
| `id`, `name` | the id and the name to show |
| `short` | 1 to 3 letters or digits, no two projects have the same |
| `color` | a name: `ac`, `r`, `y`, `o`, `g`, `m`, `b` or `c`. It is a name in `theme`: `colors`. Without a theme the app has its own table |
| `icon` | the pixels of its icon: 9 rows of 9 with `\|` between them, `1` is a filled square, `.` an empty one. Never `null` |
| `lane` | the letter in today's plan (`"A"`), `"@"` for the internship project, else `null` |
| `sprint` | the current sprint, or `null` |
| `account` | the Claude account its runs use, one of `usage`. New in 0.11.0 |
| `hours_left` | hours still to do, the same number as on the Project screen, or `null` when the project has no sprint table |
| `state` | `needs you`, `running` or `quiet` |
| `mails` | only the internship project: `{"check": 3, "send": 2, "reply": 2}`, else `null` |
| `new_chat` | `true`: a new chat can start in it. `false`: it has no repo on the laptop, or it is the internship project. New in 0.10.0 |
| `all_sprints` | every row of the project's sprint table: `{"sprint", "goal", "closed"}`, `goal` at most 80 characters or `null`. The only place a sprint without an open step is named. `[]`: no table, or the internship project. New in 0.10.0 |

**`sprints[]`**

| Field | What |
|---|---|
| `project`, `sprint` | which one |
| `parallel` | `true`: it runs beside the current one |
| `review` | `sprint`: approved as a whole with `approve_sprint`. `step`: each step with `approve_step` |
| `total`, `done`, `checked` | how many steps it has, how many are finished, how many Anis checked. An approved step counts in all three |
| `branch`, `base` | approve merges `branch` into `base`. `branch` is `null` with `review: step` |
| `why_not` | why it cannot be approved now; `null`: it can. Always a text with `review: step` |
| `busy` | the step that has the folder of this sprint now: it runs there, or stopped before it was done. No other step of the sprint can start until it is done. `null`: the folder is free. New in 0.10.0 |
| `bulk_no` | why no bulk run of it can start now; `null`: it can, if `busy` lets it. New in 0.10.0 |
| `needs` | step id → the steps its `blocked` is about, only for its steps that have one. In a bulk run a step can wait for one that is ticked before it. New in 0.10.0 |
| `with_me` | step id → why a bulk run cannot take it: Anis has to be there. Only for such steps that did not start or can go on. New in 0.10.0 |
| `models` | step id → the model a start would use, for each of its steps that Claude still has to start or to go on. Nobody chooses it on the phone. New in 0.10.0: a file of an older hubd has none |

**`steps[]`**

| Field | What |
|---|---|
| `project`, `step`, `title`, `sprint` | `sprint` can be `null` |
| `state` | `todo`, `doing`, `done` or `changes` |
| `by` | `claude` or `me` |
| `run` | `running`, `asks` (a question or a permission is open), `gone` (it stopped before it was done and can go on: Anis stopped it, its terminal was closed, or Claude was cut off), or `null`: no run now |
| `started_at` | when the run that goes on now started, else `null` |
| `done_at` | when its last run ended, else `null`. The app sends it back with a tap (→ Taps on something old) |
| `minutes` | all its finished runs together, `null`: not recorded |
| `checked` | `true`: Anis looked at it |
| `tasks` | the checklist: `{"text", "state"}` with state `todo`, `doing` or `done`. `[]` for a `todo` step, and for a `done` one with every task ticked |
| `about` | what a step that did not start will do: `{"goal", "tasks"}` from its step file. `goal` is a text or `null`, `tasks` a list of texts, together 600 characters at most; a text that was cut ends in `…`, and a last task `…` means there are more. `null`: it started, its file says nothing, or `state.json` would pass its limit (→ Size) |
| `blocked` | why it cannot start yet, or `null` |
| `report` | `{"path", "pictures", "videos"}`: the path from the vault's root and how many of each, or `null`: no report in the vault |
| `test` | what the `Test:` line of its report names to try on the PC: `{"text", "opens"}`, or `null`: nothing. `opens`: `true` when `text` is an address on the PC, which opens by itself after `screen_on`. Else it is a text to show, such as a command he types himself. New in 0.11.0: a file of an older hubd has none |
| `account` | the Claude account its chat is in: that of its project, or the one it was moved to (→ `move_chat`). New in 1.0.0, as the next two |
| `full` | `{"account", "go_on"}`: that account is full, or was when Claude last answered. `go_on`: the accounts that can go on with it, the one with the most room first, for `move_chat`; `[]`: none has room now. `null`: not full, or the step has no chat |
| `move` | a move to another account: `{"to", "state", "reason"}`. `state`: `waiting` (with a `reason`: Claude is answering), `moving`, or `refused` with the reason, for an hour. `null`: none |
| `chat` | the path of its chat file, or `null` |

**What can be started and stopped** (0.10.0). hubd checks it again when the tap comes, and more than is in the file: the
`reason` of a refused tap says it.

| Tap | When | Why not |
|---|---|---|
| `start_step` | `by` is `claude`, and `state` is `todo` or `changes`, or `run` is `gone` ("go on") | `blocked`; or the sprint's `busy`, when that is another step |
| `stop_step` | `run` is `running` or `asks` | |
| `start_bulk` | each step as in `start_step` | the sprint's `bulk_no`; its `busy`, when that is not the first step of the run; the step is in `with_me`, or has one in `needs` that is not ticked before it |
| `stop_bulk` | the run in `bulk` is `running` | |

**Old finished steps** are left out, with their questions, so that the lists hold only what Anis can still act on. A `done`
step is old when
- its sprint is `closed` in the project's sprint table, or
- it has no report, and its sprint is not the current one, not a parallel one, and cannot be approved now (`why_not` is a
  text). A step with no sprint counts as one of these.

A step that `needs` or `plan` names always stays, and one of a run in `bulk` too, unless its sprint is closed. This changes only `state.json`: the step file, its state and the laptop's
screens stay as they are. `total`, `done` and `checked` of a sprint count its left out steps too.

**`bulk[]`**

| Field | What |
|---|---|
| `project`, `sprint` | whose run it is. A sprint that never had one is not here, and it goes when the sprint is approved |
| `state` | `running` (also between two steps, or while it waits for a shift), `done` or `stopped` |
| `steps` | the ids of its steps in the order of the run, those that did not start yet, or did not because it stopped, at the end. Each is in `steps`, where its state is |
| `step` | the one that runs now, or the one it stopped at, else `null` |
| `why` | why it stopped, else `null`. `stopped by you`: Anis did it, with a tap or on the laptop. Its `step` is then the one he stopped, or the first that did not start: the one before it can still finish |
| `waiting` | `{"step", "reason", "since"}`: the run is `running`, but its next step waits for room: RAM, disk space, Away, a `Uses:` word, its folder, or its chat moves to another account. `reason` is what to show, `since` the moment it began to wait. `null`: it does not wait. Nothing for Anis to do, so it is not in `needs`. New in 0.9.1: a file of an older hubd has no `waiting` |

The report to read after a run is that of the last of its `steps` that is `done`. A step can be missing from a run that was
going when hubd was updated to 0.9.0.

**`needs[]`**: `kind`, `project`, `step`, `sprint`, `text`, `since`. `step` and `sprint` can be `null`. Kinds: `check` (a
finished step), `question`, `permission` (only the laptop can answer it), `account` (the project's Claude
account cannot start or work: no login, a folder it does not trust, hooks missing; `text` names the account and what to
do on the laptop; also for a step that is next to start), `stopped` (a queue stopped, `text` says why),
`needs you` (any other thing that waits in a lane), `mail`.

**`questions[]`**: `project`, `step`, `text`, `options`, `recommended`. `options` are the short answers to show as buttons,
`[]` when the question names none. `recommended` is one of them or `null`.

**`deadlines[]`**: `date`, `text`, `tags`, `link`, `tick`. `link` is `project/step` or `null`. `tick: false`: it comes from
a step's `due:` and goes when the step is approved, it cannot be ticked.

**`plan[]`**: `date`, `started`, `lanes`, `goals`.
- `lanes`: the projects of that day in order, each `{"project", "mode", "goal", "title"}`. `mode` is `with-me` or `alone`,
  `goal` is a step id and `title` that step's title, `null` when the step is gone.
- `goals`: per project id the steps that can be its goal, in order. Every one is in `steps`. It has the projects that are
  not in the plan of the day too.
- The app finds a day by its `date`, never by its place: after midnight a laptop that sleeps still says yesterday.

**`chats[]`**: the chats without a step, those of the PC app too, the last used first: every open one and every one of the
last 7 days, 20 at most. Never one of the internship project. None is ever left out to make the file smaller (→ Size).

| Field | What |
|---|---|
| `chat` | its id, for `chat_message`, `stop_chat` and `chat_model` |
| `project`, `place` | where it runs: a project, or the name of a general folder. All of them and `folder` `null`: a chat of the PC with no project, which never runs commands |
| `folder` | any other folder of the PC, `~/…`: the app shows its name. `null` with a `project` or a `place`. New in 0.11.0 |
| `title` | the start of its first message, or the name Anis gave it on the PC; at most 80 characters |
| `model`, `effort` | as in `new_chat`, never `null` |
| `account`, `full`, `move` | as those of a step. New in 1.0.0, as `was` |
| `was` | the ids it had before, `[]`: none. A move to another account gives a chat a new id: the one with the old id is this one, and its page goes on here |
| `used_at` | when Anis last wrote in it |
| `open` | `false`: closed on the PC. A message opens it again |
| `run` | `running`: Claude works. `asks`: a permission question is open. `null`: Claude waits for him |
| `error` | why his last message got no whole answer, such as a Claude that did not start; else `null` |
| `file` | the path of its chat file, or `null`: not there yet |
| `action` | the id of the `new_chat` or `new_project` tap that opened it, else `null`. The app then drops its own waiting copy |
| `report` | the report Claude wrote in it, also while it goes on (→ Reports of chats): `{"path", "at", "pictures", "videos"}`, or `null`: none. `path` is from the vault's root, `at` when this version was written. New in 1.0.0: a file of an older hubd has none |

**Size.** `state.json` stays under 250 KB (256000 bytes). `chats` goes in whole. Over the limit hubd leaves out, in this
order and only as much as it has to:
1. `about`, a project's last steps first;
2. `tasks`, `report` and `started_at` of `done` steps, those done longest ago first: `tasks` is `[]`, the two others
   `null`. The app then shows no checklist and no report button on the step's chat, and "done" instead of "done, to
   read". The row of the step still opens the report from the vault.

hubd writes a line to its log each time what it leaves out changes. With nothing left to leave out the file is bigger than
the limit, and the log says so.

**`acks`**: an object, action id → `{"result", "reason", "at"}`, kept 7 days.

| `result` | Means |
|---|---|
| `waiting` | the laptop has it, Claude has not. Only for `message`, since 1.0.0 for `move_chat`, and since 0.10.0 for any tap whose pictures are not all there (→ Pictures). `reason` can say what it waits for, and can change |
| `done` | it happened. For `message`: Claude got it. For `move_chat`: the chat has moved |
| `refused` | nothing happened, `reason` says why in plain words. It is always there. Only a `new_project` can stop halfway: `reason` then says what is there |

`waiting` becomes `done` or `refused`, with a new `at`. `done` and `refused` never change.

## `chats/<project>/<step>.json`

| Field | What |
|---|---|
| `version`, `project`, `step` | `1`, and which chat |
| `written_at` | when hubd wrote it |
| `readable` | `false`: hubd could not read Claude's session file; `messages` is `[]`. Writing to the step still works |
| `why` | why it is not readable, as a text to show: what the Claude account of the project lacks and what to do on the laptop, or what is wrong with Claude's file. `null` when it is `readable`. New in 0.9.0: a file of an older hubd has no `why` |
| `cut` | `true`: older messages were left out |
| `asks` | the permission questions of Claude that wait, oldest first (→ Permission questions). Almost always none or one, two at most: the next ones come when these are answered. New in 0.10.0: a file of an older hubd has no `asks` |
| `messages` | the last 50 at most, oldest first |

**`messages[]`**: `from`, `at`, `text`, `action`, `pictures`.
- `from`: `claude`, `me` (Anis), or `work`: one line for what Claude did in between, such as `4 commands, 2 files changed`.
- `at` can be `null`.
- `action`: the id of the inbox file when Anis sent it from the phone, else `null`. The app then drops its own waiting copy.
- `pictures`: how many pictures came with it, `0` with none. The pictures themselves are not sent back. `text` can be empty
  then. New in 0.10.0: a file of an older hubd has none.

- Only what Claude and Anis wrote, never tool output. The rules and the command a run starts with are left out; a review
  comment in it is a message of `me`. One text over 16000 characters ends in `…`.

**Which steps have one**: every step with a run that is not approved, except those of the internship project. It is the
chat of the last run, so a run in a new chat starts the list anew. hubd looks every 5 seconds and writes only when a
message changed, so `written_at` is not "laptop seen": that is in `state.json`. The last message can still change: `work`
counts on.

A run that just started gets its file with its first message, or after 2 minutes. When the account lacks something the
file is there at once, with `readable: false` and `why`.

**The folder of a project** is there before its first chat and stays when its last one goes: Syncthing does not watch a
folder that was removed and made again, so a chat in it would come with its full scan, once an hour. `hubd doctor` names
the chats that Syncthing has an old copy of.

The file is at most 100 KB. The title, the state and the checklist of the step are in `state.json`.

## `free-chats/<chat>.json`: a chat without a step

`version`, `chat` (its id), `written_at`, `readable`, `why`, `cut`, `asks` and `messages`, as in the file of a step chat, and with the
same limits: the last 50 messages, 100 KB. Its place, title and state are in `state.json`: `chats`, and it is there as long as
the chat is in that list, so there are 20 at most. What a chat says can go in: only the internship project's chats stay off
the phone.

- `action` of a message is the `new_chat` or `chat_message` tap it came with.
- A new chat gets its file with its first message, within some 10 seconds, or after 2 minutes with a `why`; at once when Claude
  did not start.
- The folder is there before the first chat, for Syncthing, as the folder of a project.

## `reports/<project>.json`: old reports

| Field | What |
|---|---|
| `version`, `project` | `1`, and whose reports |
| `reports` | the approved steps that have a report, newest first; those with no `done_at` are last |

**`reports[]`**: `step`, `title`, `sprint`, `done_at`, `path`, `pictures`, `videos`, as in `steps[]` and its `report`.

- A finished step of a closed sprint that was never approved is here too, because it is not in `steps` (→ Old finished
  steps).
- No file: the project has no old report. The internship project and an archived one never have a file.
- hubd writes a file only when it changed, so it has no `written_at`. The app reads it only on a project page, where each report stands in its sprint.
- The videos of a closed sprint move to the laptop, so `videos` can be 0 where the report names one.

## `files.json`: files to send on

Claude puts what Anis asked for or will send on in one folder per step, `projects/<project>/reports/<step>/files/`, or per
chat, `chats/scratch/files/<chat>/`. `.stignore` keeps these folders on the laptop: hubd copies what may go to `phone/files/`.

| Field | What |
|---|---|
| `version` | `1` |
| `files` | the 300 newest at most, newest first |

**`files[]`**: `project`, `step`, `chat`, `name`, `size`, `at`, `path`, `why`.
- `step` with its `project`, or `chat` with the `project` it is about, if any; the other one is `null`.
- `name` is the real name, for the screen and for the app that gets the file. `size` is in bytes, `at` is when it was changed.
- `path`: the copy, from the vault's root. Its name is an id: two files can have the same name, and Android's storage does
  not take every name. A copy that is not there or has another size is still on its way.
- `why`: why it is only on the laptop, as a text to show; `path` is `null` then. One of the two is always `null`.

**What goes**: files up to 20 MB, and 200 MB of them together, the newest first. Never a link, a folder, a hidden file, a `.tmp`
or an empty file. Which steps and chats: those of the projects the phone sees, also approved steps; so nothing of the
internship project or of an archived one, and only the chats in `chats`.

hubd looks every 5 seconds, writes the copies before the list, and removes a copy after the list does not name it any more.
The folder `phone/files/` is made once and stays, for Syncthing.

## `chat-reports/<chat>/`: reports of chats

A chat has a report when `chats/scratch/files/<chat>/` has a `report.md`: Claude writes it when Anis asks for one, also in the
middle of a chat. That folder stays on the laptop, so hubd copies `report.md` and the pictures and videos it shows to
`phone/chat-reports/<chat>/`, with their own names. The app reads it as the report of a step; there is nothing to check or
to approve. These files are not in `files.json`.

- A new version takes the place of the old one, and `at` in `chats` changes.
- The limits are those of `files.json`, and the 200 MB are for both: the reports go first. A picture over them is not
  copied, and `pictures` and `videos` count only what is there.
- Reports of the internship project's chats are copied too (Anis, 2026-12-25), but its chats are not in `chats` yet, so
  the app has no way to them. Its other files stay on the laptop.
- hubd looks every 5 seconds. The folder of a chat stays, empty, when its report goes, for Syncthing.

## `resources.json`: live numbers

`version` and `resources`, the same object as in `state.json`. hubd writes it about every 10 seconds while the app's usage page
is open, and only then: the app says so with a `usage_open` tap when the page opens and every minute while it stays open.
2 minutes without one end it. The file stays, with its old numbers.

- The app shows the newer of the two by `at`, here or in `state.json`, and always how old it is.
- Measured with two Syncthings on one PC, with the vault's settings (24 Dec 2026): `resources.json` takes 7 seconds, a tap 8
  to 16. So the first live numbers come up to about 25 seconds after the page opened, and what the page shows is 12 seconds
  old on average, 17 at most. A real phone on mobile data can be slower.

## `inbox/<id>.json`: one tap

The file has two fields and no others:

```json
{
  "payload": "{\"version\":1,\"id\":\"20261222T133205Z-5b0c77e1\",\"made_at\":\"2026-12-22T14:32:05+01:00\",\"action\":\"checked\",\"project\":\"demo\",\"step\":\"103\",\"done_at\":\"2026-12-22T13:02:00+01:00\"}",
  "sig": "<64 hex digits>"
}
```

`payload` is a string that holds JSON. It is signed as it is, so the two sides do not have to write JSON the same way
(Android writes `/` as `\/`, Python does not).

- `id`: `<time>-<random>`, the time in UTC as `YYYYMMDDTHHMMSSZ` and 8 random hex digits, small letters. It is the file
  name without `.json`. Two taps of one phone never have the same second: the later one takes the next. A file whose name and `id` differ is refused.
- `made_at`: the moment of the tap.
- `action`: one of those below. Nothing else is accepted.

| `action` | Its fields | What it does |
|---|---|---|
| `checked` | `project`, `step`, `done_at` | Anis looked at a finished step, it is OK |
| `checked_steps` | `project`, `steps` | the same for several steps, such as a run in `bulk`: all of them or none. `steps`: step id → its `done_at` |
| `changes` | `project`, `step`, `done_at`, `comment` | asks for changes; `comment` is not empty |
| `approve_step` | `project`, `step`, `done_at` | approves one step of a project with `review: step` |
| `approve_sprint` | `project`, `sprint`, `steps` | approves the sprint and merges it, never pushes. `steps`: step id → its `done_at`, for every step of the sprint in `state.json` |
| `answer` | `project`, `step`, `question`, `answer` | answers an open question; `question` is its `text` |
| `deadline` | `date`, `text` | ticks a deadline |
| `plan` | `date`, `project`, `mode`, `goal` | sets one project's lane of today or tomorrow, or adds it at the end. `goal: null` takes the project out of that day: `mode` is sent all the same and means nothing then, and a step that runs goes on. As Save on the laptop, a lane whose goal can no longer be one is left out |
| `message` | `project`, `step`, `text`, `pictures` | writes to the step's chat; `text` as below. `pictures` (→ Pictures) is new in 0.10.0 and can be missing: no pictures |
| `profile` | `choice` | sets `profile`: `auto`, `away` or `laptop`. Only later starts depend on it: a step that runs goes on. New in 0.9.1: an older hubd refuses it |

New in 0.10.0. An older hubd refuses them: "hubd does not know the action …".

| `action` | Its fields | What it does |
|---|---|---|
| `start_step` | `project`, `step` | starts a step. A stopped one goes on in the same chat |
| `start_bulk` | `project`, `sprint`, `steps` | starts a bulk run of these steps of one sprint. `steps`: a list of step ids, each once, in the order of the sprint's table, not empty |
| `stop_step` | `project`, `step` | stops the step's Claude. What it wrote stays, the step can go on later |
| `stop_bulk` | `project`, `sprint`, `running` | stops the sprint's bulk run. `running` is what happens to the step that runs now: `finish` or `stop` |
| `stop_chat` | `chat` | stops Claude in a chat without a step |
| `new_chat` | `project`, `place`, `folder`, `model`, `effort`, `account`, `text`, `pictures` | opens a chat with its first message. One of `project`, `place` and `folder` is not `null`: `place` is the name of a general folder (`personal`), never a path. `folder` (new in 0.11.0, can be left out) is a folder of the PC, `~/…`. `model` (`opus`, `sonnet`, `haiku`) and `effort` (`low`, `medium`, `high`, `xhigh`, `max`) are `null` unless Anis changed them. `account` (new in 1.0.0, can be left out, the app sends it only when Anis chose another one) is the Claude account of the chat; else that of its project, `claude` without one |
| `chat_message` | `chat`, `text`, `pictures` | writes to a chat without a step |
| `chat_model` | `chat`, `model`, `effort` | the model of a chat without a step, from its next message on |
| `permission` | `chat`, `request`, `hash`, `answer` | answers a permission question of Claude (→ Permission questions). `answer`: `allow` once, `chat` (allow for this whole chat) or `deny` |
| `new_project` | `name`, `kind`, `text`, `pictures` | makes a project and opens a chat in it with its first message. `name`: 1 to 60 characters on one line, no `/` or `\`, no `.` or space at the start. `kind`: `personal` or `work` |

New in 0.11.0:

| `action` | Its fields | What it does |
|---|---|---|
| `usage_open` | none | the usage page is open: `resources.json` gets new numbers for 2 minutes more. **It has no ack**: hubd removes the file at once, and the app keeps no copy and does not show it as waiting. Older than 2 minutes when hubd reads it: it does nothing |
| `screen_on` | `project`, `step`, `show` | shares the screen of the PC to try the step (→ The screen of the PC). `show`: `apart` or `whole` |
| `screen_on` | `app` | new in 1.0.0. Opens an app of the PC on the separate screen. `app`: `files`, `browser`, `terminal`, or an `id` of `apps`; never a command, a path or an argument |
| `screen_on` | `show` | new in 1.0.0. `whole`: the real screen as it is, for no step. Nothing opens |
| `screen_off` | none | ends it. `done` also when it is off already |

New in 1.0.0. An older hubd refuses it.

| `action` | Its fields | What it does |
|---|---|---|
| `move_chat` | `chat`, `account` | the chat goes on in another Claude account, with all that was said |
| `move_chat` | `project`, `step`, `account` | the same for the chat of a step |
| `project_account` | `project`, `account` | the Claude account that the project's runs and chats use from now on |

- `move_chat`: to Anis it is the same chat, with its title, files and report. The old account keeps the old one. Its project
  keeps its account, and the step's next runs use the new one. The ack is `waiting` until the laptop has done it, some 10
  seconds, or longer while Claude answers: then it moves right after that. Then `done`, or `refused` with the reason, and
  nothing changed. Refused: the account is full or has no login, the chat is in it already, the step runs or its chat is
  open in a terminal, it was approved or never ran. A second `move_chat` while the first one waits takes its place.
  A message that comes meanwhile reaches the chat after the move.
- `project_account`: chats and steps that have an account of their own keep it. Not done later than 30 minutes after the tap.
  Refused: no such project, or no such account. An account with `login` `false` can be chosen; nothing starts in it until he
  logs in on the laptop.
- Every tap that names a `chat` also counts with an id from its `was`.
- `chat` is the id of a chat without a step. A step's chat is named by `project` and `step`, but in `permission`, where
  `chat` is Claude's own id of any chat, copied from the question.
- `new_chat` runs in the repo of the project, or in the folder that `places` in the laptop's `hub.toml` gives the name. In
  both, Claude asks before every command and every change of a file. `model` `null` is `sonnet`, `effort` `null` is `medium`.
  Refused: a project with no repo on the laptop, an archived one, the internship project, a name that is not in `places`, a
  folder that is gone.
- `new_chat` with a `folder`: it must exist and be inside the home folder after links are resolved. Refused: the home
  folder itself, `~/.ssh`, `~/.gnupg`, `~/.config`, `~/.claude*`, `~/.local`, the vault, the internship folder, and a
  folder with Claude settings of its own that Claude does not trust yet. A project's repo opens as that project's chat.
  Claude asks before every command and every change of a file, as with a `place`.
- `new_project` makes an empty folder in `~/Projects` (`personal`) or `~/Work` (`work`), runs `git init` in it, adds the
  project to the vault and opens a chat in it with `text`, as `new_chat` with `model` and `effort` `null`. No GitHub
  repository, no commit, no push.
  - The folder's name is also the project's id: `name` without accents, in small letters, every row of other characters than
    `a` to `z` and `0` to `9` as one `-`, none at the ends. `Été 2027!` is `ete-2027`. The app shows it before he sends.
  - Refused, and nothing is made: no letter or digit is left; a project or a folder that gives the same name is there, also
    an archived project, or `FreeRtos` for `freertos`.
  - Refused halfway (no disk space, Claude does not start, hubd stopped): `reason` says what is made and what is not. hubd
    never removes the folder, and does not go on by itself.
- `chat_message` also goes to a chat that Claude left or that was closed on the laptop: it is opened again. While Claude
  works, the message waits in Claude for its turn. `done`: Claude has it.
- `chat_model`: both are named (`opus`, `sonnet`, `haiku`; `low` to `max`). Refused while Claude answers in the chat.
- `stop_chat` ends Claude in the middle of what it does. What it wrote stays, and the next message goes on in the same chat.
  Refused when Claude does not run in it.
- Claude runs in three chats. For a fourth one the chat that did nothing for the longest time gives its place up, its
  next message opens it again. When Claude works in all of them, the new one opens all the same, up to six: then the tap
  is refused.
- `start_bulk` starts all of its steps or none. A step in `changes`, or one that stopped, goes on in its chat. The first
  one waits for room (→ `bulk`, `waiting`); a step of `start_step` does not wait.
- After `stop_bulk` the steps that did not start stay in the run's `steps`, and `start_bulk` can start them again, also
  while the last one still finishes.
- `stop_step` ends Claude and every program it started, within 20 seconds. In a bulk run the run stops too. A message that
  Claude did not get yet is refused; one written after the stop makes the step go on, as for any closed chat.
- A start has no model and no effort: the step file decides, and a tap that names one is refused.
- `text` is 8000 characters at most. It can be empty only when there is a picture.

**`message`**: a step that Claude works on gets it between two tools or at the end of the turn, an idle chat wakes up, a
closed one is opened again with it. A `done` step is `doing` until Claude answered, then `done` again with a new `done_at`;
in `changes` the review comment goes along. Refused: an approved step, one with `by: me`, one with no run yet.
Several messages arrive in the order they were written. To Claude Code a message that came through a hook is a note, not
an answer of the person at the keyboard: it follows it, but it does not count as his approval of something risky.

### Pictures

Each picture is a file of its own in `phone/pictures/`. The app writes the pictures first, whole, then the tap that names
them. `pictures` is a list, `[]` with none, 4 at most:

| Field | What |
|---|---|
| `name` | the file's name: 32 random hex digits, small letters, and `.jpg`, `.png` or `.webp`. Never a path |
| `size` | its bytes, 3 MB (3 × 1024 × 1024) at most |
| `sha256` | the SHA-256 of its bytes, 64 small hex digits |

The picture is not signed, but its hash in the tap is: hubd takes only a file that is exactly that one. Each file belongs to
one tap: the app writes the same picture again, with a new name, to send it again.

What hubd does with them:
- **Syncthing can bring the tap first.** The ack is then `waiting`, with the reason "its pictures are not on the laptop
  yet", and nothing happens before all of them are there: Claude never gets the message without them. After 30 minutes the
  tap is refused. They count from when hubd read the tap, for `new_chat` and `new_project` from `made_at`. The app keeps its
  pictures until the ack is `done` or `refused`, or for a `message` until its `reason` is another one.
- The tap is refused when a file is a link or no normal file, has another size or hash, or is no JPEG, PNG or WebP. The first
  bytes of the file decide that, not its name.
- A message written later, without pictures, does not wait: it reaches Claude first. A stop from the phone refuses the taps
  before it that still wait for their pictures.
- hubd puts its own copy outside the vault, in `~/.local/state/sprint-hub/pictures/`, one folder per chat, and removes the
  file from `phone/pictures/`, also when it refuses the tap. The copy goes after 30 days.
- A file in `phone/pictures/` that no tap names goes one day after it came to the laptop.
- Claude gets the text with the path of each picture under it, and may read that one folder without a question.

### Permission questions

`state.json` and the chat files are not signed: another app could show Anis `ls` while Claude asks for `rm -r`. So he signs
what he saw, and hubd compares it with what Claude really asks.

A question that waits stands in `asks` of its chat's file, of a step or without one, with these fields. The examples are
`ask.json` and `ask-long.json`:

| Field | What |
|---|---|
| `chat`, `request` | the ids that the tap sends back |
| `call` | a string that holds JSON: `{"tool", "input", "folder"}`, the exact tool, its whole input and the folder it runs in |
| `hash` | the SHA-256 of the UTF-8 bytes of `call`, 64 small hex digits. Only to test an app with |
| `wide` | `true`: `chat` (allow this tool for the whole chat) is offered as an answer. Where it is `false`, `chat` allows once |
| `why` | what Claude wrote right before the question, 600 characters at most, or `null`. A command can say in `call` what it does too: `description` in its `input` |
| `laptop` | a text: only the laptop can answer this one, because it is too long for the phone (over 30 KB). `call` and `hash` are then `null`: nothing of it is shown cut. Else `null` |

- **The app shows only what it reads out of `call`**, all of it, and makes `hash` in the tap itself from that same string,
  before it reads the JSON inside. It never copies the `hash` of the file.
- `why` is not in the hash: the app shows it as Claude's words, beside what it read out of `call`.
- The question goes out of `asks` within some 5 seconds after it was answered, on the phone or on the laptop.
- **A step run** asks in its terminal, and that question works all the time: the first answer wins. The phone gets it only
  with the hook of 0.10.0 (`hubd install-hook`); without it `run` is `asks` and `asks` stays `[]`, so the app says to answer
  on the laptop. Claude's own questions with options (`AskUserQuestion`) are not here either: they are a message in the chat.
  After a yes in the terminal the question can stay up to a second longer, or until the command has ended when hubd cannot
  see it: an answer from the phone does nothing then.
- **No answer** is never a yes. In a step run Claude waits. In a chat without a step the question ends with a no after 10
  minutes, as on the PC.
- The ack is `done` when Claude has the answer, within a second or two.
- hubd refuses the answer when that question of that chat does not wait any more (answered, over, the chat is closed), and
  when the hash is another one.

### The screen of the PC

Who connects has the whole laptop, so this is the most powerful tap. hubd shares the screen with a VNC server on the
Tailscale address of the PC and on no other one, with a new password each time.

- `screen_on` counts for **5 minutes**, before or after `made_at` by the clock of the PC.
- Refused, with the reason: Tailscale does not run or is not connected, the report of the step has no `Test:` line, for a
  step: it is on for something else already. When it is on for that same step and `show`, the ack is `done` and nothing
  changes.
- **An app** opens on the separate screen that is on, also when that one is for a step, or on a new one. `until` and the
  password stay as they are. The ack comes when its window is there, or after 6 seconds. Refused: an id that is not in the
  list any more, an app that opened no window, and one that is open on the laptop, because its window would come there. Not
  so for `files`, `terminal` and the browsers: those always open on the separate screen.
- **From `apart` to `whole` and back** ends the share that is on and starts a new one, with a new password. The apps on the
  separate screen close.
- **The apps on the separate screen close with it**, however it ends. Each gets 2 seconds, as if he closed its window. What
  is not saved by then is lost: say so next to the button that turns it off.
- **The browser** there has a profile of its own, that stays: no logins, tabs or bookmarks of the one on the laptop.
- With the ack `done` the screen is ready, and `screen` is in the same `state.json`.
- An address of the PC that the report names opens by itself. A tap cannot name one. A command never runs by itself: with
  `apart` a terminal opens in the project's folder.
- **One viewer**: a new one with the password takes the place of the one before, so a phone that lost its connection gets in
  again.
- It goes off after `screen_off`, 2 minutes after the viewer left, 30 minutes after it went on, when the PC goes to sleep, when
  hubd stops or falls over, and when Anis turns it off on the PC. `screen` is then `null`.

### The password of the screen

`secret` is Base64 (the standard alphabet, with `=`) of 12 bytes of nonce, then what AES-256-GCM gives: the encrypted text with
its tag of 16 bytes at the end. No additional data.

- The AES key: HKDF-SHA256 (RFC 5869) over the 20 ASCII characters of the pairing key, no salt, info `sprint-hub screen v1`,
  32 bytes. No salt is 32 zero bytes: `PRK = HMAC-SHA256(zeros, key)`, then the AES key is `HMAC-SHA256(PRK, info + 0x01)`.
- The text inside is JSON: `host`, `port`, `user`, `password` and `until`.
- The app connects only to the `host` and `port` in there, and only before the `until` in there: those it can trust, the rest of
  `state.json` is not signed. It cannot be decrypted: another key, or somebody changed it. Then it connects to nothing.
- The example's password in `state.json` of the fixtures is `0f1e2d3c4b5a69788796a5b4c3d2e1f0`.

### Taps on something old

The phone can show a state that is hours old. So a tap says what Anis was looking at, and hubd refuses it when that is gone:
- `done_at` is not the same as now: the step ran again and he has not seen that result. In `checked_steps` one such step
  is enough: nothing is checked, and `reason` names it.
- `question`, or `date` with `text`, is not there any more exactly as sent: someone changed or answered it.
- a `screen_on` was not made in the last 5 minutes. A `screen_off` counts however old it is.
- a start, a stop, `new_chat` or `new_project` is older than 30 minutes when hubd reads it: the laptop slept, and it is not
  done hours later. A message still arrives, however late.
- a `permission` answer counts as long as that same question waits, and no longer.
- a `profile` made before the last choice, on the laptop or in a later tap: that one stands, and `reason` says it.

### Key

- `hubd phone pair` makes the key and shows it as a code of 20 characters in groups of 4: `K7QM-2XRD-…`. The characters are
  `0123456789ABCDEFGHJKMNPQRSTVWXYZ` (no I, L, O, U), each picked by a secure random generator: 100 bits, too many to guess
  from a signed file.
- When Anis types it, small letters count as capitals, `O` as `0`, `I` and `L` as `1`; spaces and `-` are dropped.
- **The key is the 20 ASCII characters of the code**, without `-`. Nothing is decoded.
- It is never in the vault, a log or a report. Laptop: `~/.config/sprint-hub/phone.key`. Phone: the app's private storage.
- `key_check` in `state.json` is the first 8 hex digits of HMAC-SHA256(key, `key`). When it is not the app's own, the app
  says that it must be paired again, and writes nothing.

### Signature

`sig` = HMAC-SHA256(key, the UTF-8 bytes of the `payload` string after the file's JSON is read), as 64 small hex digits.
The reader checks it over that same string, in constant time, **before** it reads the JSON inside.

Why: on Android every app with storage access can write in this folder, and a message to a step chat makes Claude work on
the laptop.

What the signature does not do:
- `state.json` and the chats are not signed: such an app could show Anis a false state. hubd's next write puts it right, and
  a tap on something that is not so is refused. For a permission question the hash does that (→ Permission questions).
- The rest of the vault is synced too and is not signed. Since 0.10.0 hubd does not act on a `verdict:` in a step file any
  more, but it still reads a step's `state:`, `## Questions`, `days/` and `project.md` as they are.
  `hub.toml` holds the command that opens a terminal, so `.stignore` keeps it off the sync.

### What hubd does with a file

In this order. "Dropped" is: logged, removed, no ack, because hubd cannot know that it came from Anis.

1. Not a normal file (a link, a folder), or over 32 KB: dropped.
2. No key on the laptop, not the two fields, or a wrong `sig`: dropped.
3. The `id` was done before: removed, the ack stays as it is. hubd remembers ids for 30 days, because Syncthing
   can bring a file back.
4. Refused with a reason: a newer `version`, a name that is not its `id`, an unknown `action`, a field missing, unknown or
   of the wrong type, `made_at` older than 7 days (30 or 5 minutes for some, → Taps on something old) or
   more than 1 hour ahead.
5. The same method as in the web app, with the same rules. What that refuses is refused here, with its reason.
6. The ack is written first, then the file is removed.

hubd notes the id before step 5. When it is stopped in the middle, it looks at the next start if the thing happened, and
does it only if it did not.

Files are read in the order of their names, so in the order of the taps. Syncthing can still bring a newer one first. An
older `plan` of the same day and project is then `done` and changes nothing, and messages that still wait are put in the
order they were written.

### What the app does

- It keeps a copy of each tap until the ack says `done` or `refused`, and shows "waiting for the laptop" until then.
- After 7 days with no ack it says that the tap never arrived, and drops it. A tap that counts for 30 minutes only can
  still arrive after that, and then its ack is `refused`.

## Where the values on the screens come from

The screens of the first draft, and the field behind each value that is not fixed text.

| Screen | Value | From |
|---|---|---|
| Now, Projects | Laptop seen 1 min ago | `written_at` |
| all | the coloured letter | `lane` (`short` when it is `null`), `color` |
| Now | notes 302 asks, 4 min ago, the question | `needs`: `project`, `step`, `kind`, `since`, `text` |
| Now | Yes, No | `questions`: `options` |
| Now | demo 101 is done; Report ready, 2 pictures | `needs` with `check`; the step's `report` |
| Now | 12 min, running | the step's `started_at`, `run` |
| Now, Step chat | checklist 2 of 3, and the bar | the step's `tasks` |
| Step chat | the messages | the chat file |
| Step chat | Claude got it, 14:32 | `acks`: `done` and `at`; "Waiting for the laptop" is a tap with no ack |
| Report | 101 Set up the repo; demo, sprint 1, took 24 min | the step's `step`, `title`, `project`, `sprint`, `minutes` |
| Report | the text and pictures | the md file at `report` |
| Review | 3 steps wait for you | `steps` that are `done` and not `checked` |
| Review | 2 of 3 checked, and the bar | `sprints`: `checked`, `total` |
| Review | 24 min, checked, to read | the step's `minutes`, `checked` |
| Plan | the project, with me, Goal: 104 Release notes | `plan`: `project`, `mode`, `goal`, `title` |
| Plan | Change goal | `plan`: `goals` |
| Plan | Saved here, waiting for the laptop | a `plan` tap with no ack |
| Plan | the deadlines, 2 days late, in 3 days | `deadlines`: `text`, `date` |
| Projects | sprint 1, 3 h left; needs you, running, quiet | `projects`: `sprint`, `hours_left`, `state` |
| Projects | the bar | `sprints`: `done`, `total` of the current sprint |
| Projects | 3 mails to check | `projects`: `mails` |
| Project | the finished sprints and their reports | `reports/<project>.json` |
| Project | 5 steps are done; it stopped at 304 and why | `bulk`: `steps`, `state`, `step`, `why` |
| all | the colours | `theme` |
| all | the project's icon | `projects`: `icon` |
| Step before it runs | what it will do | the step's `about` |
| Report | try it yourself, and what | the step's `test` |
| all | the laptop shows its screen, 30 min left | `screen`: `until` |
| Usage | the PC, who takes it | `resources`, of `resources.json` or `state.json` |
| Project | stop 302, go on 302, run 304 305 | the step's `run`; the sprint's `busy`, `bulk_no`, `needs`, `with_me` |

## Versions

`version` is a whole number and goes up only when an old reader would get it wrong: a field goes away or means something
else. A new field, a new `kind` or a new `action` does not change it.

| | The app reads | hubd reads a tap |
|---|---|---|
| Unknown field | skips it | refuses: better nothing than half of what Anis asked |
| Unknown word (a `kind`, `state`, `color`…) | shows it plainly, with no button | refuses |
| Newer `version` | keeps showing the last state it understood, says "update the app", writes nothing | refuses: "the app is newer than hubd" |
| Older `version` | reads it as long as it knows it, else says "update hubd" | the same, else refuses |
| Broken JSON | keeps showing the last state it understood | drops it |

So for a new field in a tap hubd learns it first, then the app sends it.
