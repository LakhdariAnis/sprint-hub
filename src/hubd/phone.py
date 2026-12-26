"""`phone/state.json`: all the Android app's lists show, in one file (docs/phone-format.md).

Built from what hubd computes for its own screens. Off unless `phone = true` in hub.toml.
"""

import asyncio
import json
import logging
import re
from collections import Counter, defaultdict
from collections.abc import Callable
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

from hubd import (
    bulk,
    close,
    days,
    phone_chats,
    phone_files,
    phone_inbox,
    resources,
    review,
    sprint_table,
    step_report,
)
from hubd.chats import Chats
from hubd.daemon import Hub, gone
from hubd.model import Run, State, TaskState, looks, pixels
from hubd.moves import Moves
from hubd.screen import Screen
from hubd.sprint_table import Sprint
from hubd.states import InvalidTransition
from hubd.theme import ThemeSource, for_phone
from hubd.vault import StepEntry, _write_atomic, split_sections, synced

log = logging.getLogger(__name__)

VERSION = 1
FOLDER = "phone"  # in the vault
DEADLINE_DAYS = 30
EVERY = 5.0  # seconds between two writes, at least
REFRESH = 300.0  # with no change `written_at` is written again: "laptop seen"
LOOK = 10  # seconds between two looks for the pictures of a tap that waits
TICK = 1.0
LIMIT = 250 * 1024  # bytes of the file; over it, `_fit` leaves out what matters least, never a chat
ABOUT, GOAL, LINE = 600, 240, 120  # characters of an `about`, its goal, one of its tasks
ROW = 80  # characters of the goal of a row of `all_sprints`

_RECOMMENDED = re.compile(r"\(?\brecommended:\s*(?P<answer>[^)]+)\)?", re.I)
# "`a`, `b` or `c`?": the answers a question names itself
_NAMED = re.compile(r"((?:`[^`]+`, )*`[^`]+`),? or (`[^`]+`)\?")
_YES_NO = re.compile(
    r"(?:is|are|do|does|did|can|could|should|shall|will|would|has|have|may|must)\b.*\?|OK\?", re.I
)


def state(hub: Hub) -> dict:
    """The whole file but `written_at`; `Writer` fills in the parts that are `None` or
    empty here: `key_check`, `theme`, `resources`, `screen`, `folders`, `apps`,
    `chats` and `acks`."""
    now = hub.now_view()
    index = hub.index
    # The internship project shows counts only: its steps and questions can name companies.
    counts = {p for p, s in index.projects.items() if s.type == "internship"}
    shown = {p for p, s in index.projects.items() if not s.archived}
    full = shown - counts
    entries = [e for p in sorted(full) for e in days.project_steps(index, p)]
    open_ = [e for e in entries if e.step.state != State.approved]
    tables, _ = hub.sprint_tables()
    sprints = _sprints(hub, entries, tables)
    needs = [
        {
            "kind": n["kind"],
            "project": n["project"],
            "step": n["step"],
            "sprint": hub.entry(n["project"], n["step"]).step.sprint if n["step"] else None,
            "text": n["why"],
            "since": _moment(datetime.fromisoformat(n["since"])),
        }
        for n in now["needs"]
        if n["project"] in full or (n["kind"] == "mail" and n["project"] in shown)
    ]
    plan = _plan(hub, now, full)
    wanted = {(n["project"], n["step"]) for n in needs}
    wanted |= {(p, s) for day in plan for p, goals in day["goals"].items() for s in goals}
    bulks = {p: hub.last_bulks(p) for p in sorted(full)}
    ran = {(p, s): run["sprint"] for p, runs in bulks.items() for run in runs for s in run["steps"]}
    closed = {(p, s.number) for p, rows in tables.items() for s in rows if s.status == "closed"}
    wanted |= {key for key, sprint in ran.items() if (key[0], sprint) not in closed}
    old = hidden(hub, open_, sprints, closed, wanted)
    open_ = [e for e in open_ if (e.project, e.step.step) not in old]
    left = {(e.project, e.step.sprint) for e in open_}
    return {
        "version": VERSION,
        "key_check": None,
        "theme": None,
        "profile": {k: v for k, v in hub.profile_view().items() if k in ("choice", "now")},
        "usage": hub.usage_view(),
        "resources": None,
        "screen": None,
        "projects": _projects(hub, now, sorted(shown), tables),
        "sprints": [s for s in sprints if (s["project"], s["sprint"]) in left],
        "steps": [_step(hub, e) for e in open_],
        "bulk": _bulk(bulks, {(e.project, e.step.step) for e in open_}),
        "needs": needs,
        "questions": [
            {"project": e.project, "step": e.step.step, "text": q.text, **answers(q.text)}
            for e in open_
            for q in e.questions
            if not q.answered
        ],
        "deadlines": _deadlines(hub, counts),
        "plan": plan,
        "places": [n for n, p in hub.limits.places.items() if Path(p).expanduser().is_dir()],
        "folders": [],
        "apps": [],
        "chats": [],
        "acks": {},
    }


def hidden(
    hub: Hub,
    entries: list[StepEntry],
    sprints: list[dict],
    closed: set[tuple[str, int]],
    wanted: set[tuple[str, str | None]],
) -> dict[tuple[str, str], str]:
    """The finished steps that only fill the phone's lists, and the rule that hides each: `closed`
    (its sprint is) or `no report` (and its sprint is over). Only the phone's file leaves them out.

    Never a step in `wanted`, which the file points at, nor one of a sprint that can be approved
    now: `approve_sprint` names every step."""
    going = {(p, days.current_sprint(hub.index, p)) for p in {e.project for e in entries}}
    going |= {(s["project"], s["sprint"]) for s in sprints if s["parallel"] or not s["why_not"]}
    out = {}
    for e in entries:
        key, sprint = (e.project, e.step.step), (e.project, e.step.sprint)
        if e.step.state != State.done or key in wanted:
            continue
        if sprint in closed:
            out[key] = "closed"
        elif (e.step.sprint is None or sprint not in going) and not _report(hub, e):
            out[key] = "no report"
    return out


def _bulk(bulks: dict[str, list[dict]], shown: set[tuple[str, str]]) -> list[dict]:
    """Each run with the steps the file has: an approved sprint has none, so its run goes."""
    out = []
    for project, runs in bulks.items():
        for run in runs:
            if steps := [s for s in run["steps"] if (project, s) in shown]:
                step = run["step"] if run["step"] in steps else None
                item = {"project": project, "sprint": run["sprint"], "state": run["state"]}
                out.append(
                    item
                    | {"steps": steps, "step": step, "why": run["why"]}
                    | {"waiting": _waiting(run.get("waiting"), steps)}
                )
    return out


def _waiting(waiting: dict | None, steps: list[str]) -> dict | None:
    """The step of a run that waits for room, with hubd's reason and since when."""
    if not waiting or waiting["step"] not in steps:
        return None
    since = _moment(datetime.fromisoformat(waiting["since"]))
    return {"step": waiting["step"], "reason": waiting["reason"], "since": since}


def _moment(at: datetime) -> str:
    """hubd keeps local times with no offset; the phone may be in another zone."""
    return at.astimezone().isoformat(timespec="seconds")


def _projects(hub: Hub, now: dict, shown: list[str], tables: dict[str, list[Sprint]]) -> list[dict]:
    look = looks(hub.index.projects)
    lanes = {x["project"]: x["lane"] for x in now["lanes"]}
    waiting = {n["project"] for n in now["needs"]}
    running = {e.project for e in hub.index.steps if _run(hub, e) in ("running", "asks")}
    mail = now["mail"] or {}
    out = []
    for p in shown:
        settings = hub.index.projects[p]
        internship = settings.type == "internship"
        eta = sprint_table.eta(p, tables, hub.index.steps)
        color, short = look[p]
        out.append(
            {
                "id": p,
                "name": settings.name,
                "short": short,
                "color": color,
                "icon": pixels(p, settings),
                "lane": "@" if internship else lanes.get(p),
                "sprint": None if internship else days.current_sprint(hub.index, p),
                "account": settings.account,
                "hours_left": eta["hours"] if eta["data"] else None,
                "state": "needs you" if p in waiting else "running" if p in running else "quiet",
                "mails": {k: mail.get(k, 0) for k in ("check", "send", "reply")}
                if internship
                else None,
                "new_chat": not internship and (r := hub.repo(p)) is not None and r.is_dir(),
                # goals can name companies
                "all_sprints": [] if internship else _rows(tables.get(p, [])),
            }
        )
    return out


def free_chats(
    hub: Hub, chats: Chats, opened: dict[str, str], reports: dict[str, dict]
) -> list[dict]:
    """The chats without a step. `opened`: chat -> the tap that opened it. `reports`: chat -> its
    report on the phone."""
    return [
        {
            "chat": c.id,
            "project": c.project,
            "place": c.place,
            "folder": hub.tilde(c.cwd) if c.folder else None,
            "title": _short(c.title, ROW),
            "model": c.model,
            "effort": c.effort,
            "account": chats.account_of(c),
            "was": c.was,
            "full": chats.full(chats.account_of(c), c.limited),
            "move": chats.move(c.id),
            "used_at": _moment(c.stamp),
            "open": c.open,
            "run": "asks" if c.asking else "running" if c.busy else None,
            "error": phone_chats.failed(c),
            "file": path if (hub.vault / path).is_file() else None,
            "action": opened.get(c.id),
            "report": reports.get(c.id),
        }
        for c in phone_chats.recent(hub, chats)
        for path in [f"{FOLDER}/{phone_chats.FREE}/{c.id}.json"]
    ]


def _resources(hub: Hub, view: dict | None) -> dict | None:
    """The numbers of `Monitor`, less the names of what runs in the internship project."""
    if view is None:
        return None
    shown = {None, *phone_chats.visible(hub)}
    projects = [
        p
        | {
            "items": [i | {"title": _short(i["title"], ROW)} for i in p["items"]]
            if p["project"] in shown
            else []
        }
        for p in view["projects"]
    ]
    return view | {"projects": projects}


def _rows(table: list[Sprint]) -> list[dict]:
    """The project's sprint table: also sprints with no open step, and with no step file yet."""
    return [
        {"sprint": s.number, "goal": _short(s.goal, ROW) or None, "closed": s.status == "closed"}
        for s in table
    ]


def _sprints(hub: Hub, entries: list[StepEntry], tables: dict[str, list[Sprint]]) -> list[dict]:
    groups: dict[tuple[str, int], list[StepEntry]] = defaultdict(list)
    for e in entries:
        if e.step.sprint is not None:
            groups[e.project, e.step.sprint].append(e)
    out = []
    for (project, number), mine in sorted(groups.items()):
        approved = sum(e.step.state == State.approved for e in mine)
        if approved == len(mine):
            continue
        done = [e for e in mine if e.step.state == State.done]
        settings = hub.index.projects[project]
        out.append(
            {
                "project": project,
                "sprint": number,
                "parallel": number in settings.parallel,
                "review": settings.review,
                "total": len(mine),
                "done": approved + len(done),
                "checked": approved + sum(e.step.checked is not None for e in done),
                "branch": hub.sprint_branch(mine[0]),
                "base": settings.base,
                "why_not": _why_not(hub, project, number, mine, tables),
                "busy": next((e.step.step for e in hub.doing_in(mine[0])), None),
                "bulk_no": hub.bulk_why_not(project, number),
                "needs": {e.step.step: n for e in mine if (n := hub.blocked_by(e))},
                "with_me": {e.step.step: why for e in mine if (why := _with_me(e))},
                "models": {e.step.step: _model(hub, e) for e in mine if _to_run(e)},
            }
        )
    return out


def _to_run(entry: StepEntry) -> bool:
    """Claude still has to start it or to go on with it."""
    open_ = entry.step.state in (State.todo, State.changes) or gone(entry)
    return open_ and entry.step.by != "me"


def _model(hub: Hub, entry: StepEntry) -> str:
    """The model a start would use, as `Hub.start` picks it: a stopped step keeps its chat's."""
    step = entry.step
    if step.runs and (step.state == State.changes or gone(entry)):
        return step.runs[-1].model
    settings = hub.index.projects[entry.project]
    return step.model or hub.command_model(entry) or settings.model


def _with_me(entry: StepEntry) -> str | None:
    """Why a bulk run cannot take a step that is still to start or to go on; None: it can."""
    if not _to_run(entry) or not entry.spec:
        return None
    return bulk.bulk_no(_text(entry.spec))


def _text(path: Path) -> str | None:
    """A file that is gone or not UTF-8 must not stop the whole state."""
    try:
        return path.read_text(errors="replace")
    except OSError:
        return None


def _why_not(
    hub: Hub, project: str, number: int, mine: list[StepEntry], tables: dict[str, list[Sprint]]
) -> str | None:
    """What `Hub.approve_sprint` would refuse now; only the merge itself is not tried."""
    if hub.index.projects[project].review != "sprint":
        return "review: step, approve each step"
    repo = hub.repo(project)
    if repo is None or hub.repo_missing(project):
        return "its repo is not there"
    if why := review.not_ready(mine):
        return why
    approving = {e.step.step: 0.0 for e in mine}
    try:
        close.plan(repo, project, number, None, hub.index.steps, tables, approving)
    except InvalidTransition as exc:
        return exc.reason
    return None


def _run(hub: Hub, entry: StepEntry) -> str | None:
    if entry.step.state != State.doing or not entry.step.runs:
        return None
    if entry.run_gone:
        return "gone"
    return "asks" if hub._asks(entry.project, entry.step.step) else "running"


def _ended(run: Run) -> str | None:
    if run.minutes is None:
        return None
    return _moment(run.started + timedelta(minutes=run.minutes))


def done_at(hub: Hub, entry: StepEntry) -> str | None:
    """When its last run ended; the app sends it back with a tap."""
    runs = entry.step.runs
    return _ended(runs[-1]) if runs and not _run(hub, entry) else None


def _step(hub: Hub, entry: StepEntry) -> dict:
    step, run = entry.step, _run(hub, entry)
    minutes = [r.minutes for r in step.runs if r.minutes is not None]
    chat = f"{FOLDER}/chats/{entry.project}/{step.step}.json"
    return {
        "project": entry.project,
        "step": step.step,
        "title": step.title,
        "sprint": step.sprint,
        "state": step.state.value,
        "by": step.by,
        "run": run,
        "started_at": _moment(step.runs[-1].started) if run else None,
        "done_at": done_at(hub, entry),
        "minutes": sum(minutes) if minutes else None,
        "checked": step.checked is not None,
        "tasks": _tasks(entry),
        "about": _about(entry),
        "blocked": hub.blocked_why(entry),
        "report": _report(hub, entry),
        "test": step_report.test(step_report.folder(hub.vault, entry.project, step.step)),
        "account": hub.account(entry),
        "full": hub.step_full(entry),
        "move": hub.move_of(project=entry.project, step=step.step),
        "chat": chat if (hub.vault / chat).is_file() else None,
    }


def old_reports(hub: Hub) -> dict[str, list[dict]]:
    """Per project the reports of its approved steps, newest first. Those of a closed sprint's
    finished steps too: `hidden` takes them off the other lists.

    Not the internship project: they can name companies. A project with none is not there."""
    tables, _ = hub.sprint_tables()
    closed = {(p, s.number) for p, rows in tables.items() for s in rows if s.status == "closed"}
    out = {}
    for p, settings in sorted(hub.index.projects.items()):
        if settings.archived or settings.type == "internship":
            continue
        rows = []
        for e in days.project_steps(hub.index, p):
            done = e.step.state == State.done and (p, e.step.sprint) in closed
            if (e.step.state == State.approved or done) and (report := _report(hub, e)):
                step = {"step": e.step.step, "title": e.step.title, "sprint": e.step.sprint}
                rows.append(step | {"done_at": done_at(hub, e), **report})
        # stable: with no moment the later step is first, and all of those come last
        rows.reverse()
        rows.sort(key=_when, reverse=True)
        if rows:
            out[p] = rows
    return out


def _when(row: dict) -> float:
    return datetime.fromisoformat(row["done_at"]).timestamp() if row["done_at"] else 0.0


def _tasks(entry: StepEntry) -> list[dict]:
    """Not of a finished step with all of it ticked: that says nothing, and hundreds of them can
    wait for a review."""
    ticked = all(t.state == TaskState.done for t in entry.tasks)
    if entry.step.state == State.todo or (entry.step.state == State.done and ticked):
        return []
    return [{"text": t.text, "state": t.state.name} for t in entry.tasks]


_ITEM = re.compile(r"(?:[-*]|\d+[.)])\s+(?:\[.\]\s+)?(?P<text>.+)")


def _about(entry: StepEntry) -> dict | None:
    """What a step that did not start will do, from its spec, else its own vault file."""
    if entry.step.state != State.todo:
        return None
    path = entry.spec if entry.spec and entry.spec.is_file() else entry.path
    if (text := _text(path)) is None:
        return None
    parts = split_sections(text)
    goal = _short(" ".join(parts.get("Goal", [])), GOAL)
    lists = (_items(parts.get(name, [])) for name in ("Tasks", "What to do", "Details"))
    tasks, left = [], ABOUT - len(goal) - 1  # 1: the last `…`
    for item in next(filter(None, lists), []):
        item = _short(item, LINE)
        if len(item) > left:
            tasks.append("…")
            break
        tasks.append(item)
        left -= len(item)
    return {"goal": goal or None, "tasks": tasks} if goal or tasks else None


def _items(lines: list[str]) -> list[str]:
    """The items of a md list, each with its wrapped lines; not the lists inside an item."""
    items, inside = [], False
    for line in lines:
        if m := _ITEM.match(line):
            items.append(m["text"])
            inside = True
        elif not line[:1].isspace() or _ITEM.match(line.strip()):
            inside = False
        elif inside:
            items[-1] += " " + line
    return items


def _short(text: str, limit: int) -> str:
    """One line of plain text; cut at a word, with `…`."""
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # a link: its text
    text = " ".join(re.sub(r"\*\*|`", "", text).split())
    if len(text) <= limit:
        return text
    cut = text[: limit - 1]
    return (cut.rpartition(" ")[0] or cut) + "…"


def _report(hub: Hub, entry: StepEntry) -> dict | None:
    where = step_report.folder(hub.vault, entry.project, entry.step.step)
    path = where / step_report.FILE
    if not path.is_file():
        return None
    media = step_report.media_names(where)
    videos = sum(Path(name).suffix.lower() in step_report.VIDEOS for name in media)
    return {
        "path": (
            step_report.folder(Path(), entry.project, entry.step.step) / step_report.FILE
        ).as_posix(),
        "pictures": len(media) - videos,
        "videos": videos,
    }


def answers(text: str) -> dict:
    """The answers a question names, as buttons: "`a` or `b`?", or Yes and No when it asks that."""
    m = _RECOMMENDED.search(text)
    wanted = m["answer"].strip().rstrip(".").lower() if m else ""
    asked = text[: m.start()].strip() if m else text.strip()
    last = re.split(r"(?<=[.:;?!])\s+", asked)[-1]
    if named := _NAMED.search(asked):
        options = [*re.findall(r"`[^`]+`", named[1]), named[2]]
    elif _YES_NO.fullmatch(last) and not re.search(r"\bor\b", last):
        options = ["Yes", "No"]
    else:
        options = []
    # "yes, with a note" recommends Yes
    fits = (o for o in options if re.match(rf"{re.escape(o.lower())}(?!\w)", wanted))
    return {"options": options, "recommended": next(fits, None)}


def _deadlines(hub: Hub, counts: set[str]) -> list[dict]:
    own = {id(d) for d in hub.index.deadlines}  # the others come from a step's `due:`
    return [
        {
            "date": d.date.isoformat(),
            "text": d.text,
            "tags": d.tags,
            "link": d.link,
            "tick": id(d) in own,
        }
        for d in hub.deadlines(DEADLINE_DAYS, hub.now().date())
        if id(d) in own or (d.link or "").partition("/")[0] not in counts
    ]


def _plan(hub: Hub, now: dict, full: set[str]) -> list[dict]:
    titles = {(e.project, e.step.step): e.step.title for e in hub.index.steps}
    out = []
    for n in (0, 1):
        day = hub.now().date() + timedelta(days=n)
        plan = hub.index.days.get(day)
        lanes = [x for x in plan.projects if x.project in full] if plan else []
        out.append(
            {
                "date": day.isoformat(),
                "started": now["day"]["started"] and now["day"]["date"] == day.isoformat(),
                "lanes": [
                    x.model_dump() | {"title": titles.get((x.project, x.goal))} for x in lanes
                ],
                "goals": {
                    c["project"]: [s["step"] for s in c["steps"]]
                    for c in hub.day_candidates(day)
                    if c["project"] in full and c["steps"]
                },
            }
        )
    return out


def _dump(data: object) -> bytes:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def _fit(steps: list[dict], over: int) -> list[dict]:
    """`steps` at least `over` bytes smaller, if they can be. `about` goes first: a project's last
    ones, what comes next stays longest. Then the checklist, the report and the start of finished
    steps, those done longest ago first."""
    place, ranked, out = Counter(), [], list(steps)
    for i, step in enumerate(steps):
        if step["about"]:
            place[step["project"]] += 1
            ranked.append((place[step["project"]], i))
    for _, i in sorted(ranked, reverse=True):
        if over <= 0:
            break
        out[i] = steps[i] | {"about": None}
        over -= len(_dump(steps[i]["about"])) - len("null")
    done = [i for i, step in enumerate(out) if step["state"] == "done"]
    for i in sorted(done, key=lambda i: _when(out[i])):
        if over <= 0:
            break
        less = out[i] | {"tasks": [], "report": None, "started_at": None}
        over -= len(_dump(out[i])) - len(_dump(less))
        out[i] = less
    return out


def _left_out(steps: list[dict], kept: list[dict], size: int) -> str:
    """What `_fit` took, for the log."""
    about = sum(a["about"] != b["about"] for a, b in zip(steps, kept, strict=True))
    fields = ("tasks", "report", "started_at")
    done = sum(any(a[f] != b[f] for f in fields) for a, b in zip(steps, kept, strict=True))
    text = f"left out `about` of {about} steps, checklist and report of {done} finished ones"
    return text + (", and it is still too big" if size >= LIMIT else "")


class Writer:
    """Keeps `phone/state.json` and the chat files up to date while `on()`, and acts on the taps in
    `phone/inbox/`: in one loop, so an ack is in the file before its tap is removed."""

    def __init__(
        self,
        hub: Hub,
        on: Callable[[], bool],
        key: Path | None = None,
        done: Path | None = None,
        sessions: Path | None = None,
        theme: ThemeSource | None = None,
        chats: Chats | None = None,
        monitor: resources.Monitor | None = None,
        screen: Screen | None = None,
        moves: Moves | None = None,
    ):
        """`key`: the file `hubd phone pair` writes (None, demo and tests: never paired).
        `done`: where the ids of the taps are kept (None: memory only).
        `sessions`: where Claude keeps its session files (None, demo and tests: no chats).
        `theme`: the PC's colours (None: the file has none).
        `chats`: the chats without a step (None: the phone sees and opens none).
        `monitor`: what takes the PC (None: not known).
        `screen`: the share of the PC's screen (None: it cannot be shared).
        `moves`: takes a chat to another Claude account (None: none can)."""
        self.hub, self.on, self.key, self.theme, self.free = hub, on, key, theme, chats
        self.monitor, self.screen = monitor, screen
        looks = {"looks": lambda: monitor.look(resources.PHONE)} if monitor else {}
        self.inbox = phone_inbox.Inbox(
            hub, done, lambda entry: done_at(hub, entry), chats, screen=screen, moves=moves, **looks
        )
        self.chats = phone_chats.ChatFiles(hub, sessions, chats, self.inbox.said)
        self.files = phone_files.PhoneFiles(hub, chats)
        self.path = hub.vault / FOLDER / "state.json"
        self.last: dict | None = None  # what the file says; None: not written since the start
        self.reports: dict[str, list[dict]] | None = None  # what `phone/reports/` says
        self.at = -REFRESH  # `hub.clock` of the last build, and of the last write
        self.wrote = -REFRESH
        self.live = -REFRESH  # `hub.clock` when `resources.json` was written last
        self.seen: int | None = None  # `hub.changes` of the last build
        self.pending = False
        self.error = ""
        self.left = ""  # what the last write left out: each change goes to the log once
        self.retry = -REFRESH  # `hub.clock`: the inbox is not read before this
        self.looked = -REFRESH  # and when it was read last

    async def tick(self) -> None:
        """Write if due. A change waits one tick, so what comes with it goes in the same write.
        An ack does not wait: Anis looks at his phone."""
        if not self.on() or not self.hub.vault.is_dir():
            return
        if await self.chats.tick():
            self.seen = None  # a step's `chat` changed
        if await self.files.tick():
            self.seen = None  # a chat's `report` changed
        key = phone_inbox.load_key(self.key)
        if self.inbox.waiting() and self.hub.clock() - self.looked >= LOOK:
            self.hub.tapped = True  # their 30 minutes can be over, and the watcher can miss one
        acked = await self._taps(key)
        await self._live()
        now, check = self.hub.clock(), phone_inbox.key_check(key)
        refresh = self.last is None or now - self.wrote >= REFRESH
        if refresh:
            try:
                await asyncio.to_thread(self.inbox.tidy)
            except Exception as exc:
                self._failed(exc, "old pictures were not removed", again=False)
        self.hub.tapped |= refresh  # in case the watcher missed one
        paired = self.last is not None and self.last["key_check"] != check
        changed, was = paired or self.hub.changes != self.seen, self.pending
        self.pending = changed
        if not acked:
            if not refresh and not (changed and was):
                return
            if now - self.at < EVERY:
                return
        self.at, seen = now, self.hub.changes
        try:
            # reads files: hubd goes on meanwhile
            new = await asyncio.to_thread(state, self.hub)
            new |= {"key_check": check, "acks": self.inbox.acks()}
            if self.free:
                new["chats"] = free_chats(
                    self.hub, self.free, self.inbox.opened(), self.files.reports
                )
                new["folders"] = phone_chats.recent_folders(self.hub, self.free)
            if self.theme:
                new["theme"] = await asyncio.to_thread(for_phone, self.theme)
            if self.monitor:
                new["resources"] = _resources(self.hub, self.monitor.view)
            if self.screen:
                new["screen"] = self.screen.for_phone()
                new["apps"] = await asyncio.to_thread(self.screen.apps)
            # New numbers alone are no reason: they are never the same.
            same = self.last and new == self.last | {"resources": new["resources"]}
            if refresh or acked or not same:
                await asyncio.to_thread(self._write, new)
                self.last, self.wrote = new, now
            await asyncio.to_thread(self._write_reports)
        except Exception as exc:  # the phone's file never stops hubd; tried again in `EVERY`
            self._failed(exc, f"{self.path.name} not written", again=bool(acked))
            return
        self.seen, self.pending, self.error = seen, False, ""
        for path in acked:  # their acks are in the file now
            phone_inbox.remove(path)

    async def _live(self) -> None:
        """`phone/resources.json`, about every 10 seconds while the phone's usage page is open."""
        now, m = self.hub.clock(), self.monitor
        if (
            not (m and m.view and m.open(resources.PHONE))
            or now - self.live < resources.PHONE - TICK
        ):
            return
        if now - m.sample[0] >= resources.PHONE + TICK:  # the last ones are old: new ones come
            return
        self.live = now
        data = {"version": VERSION, "resources": _resources(self.hub, m.view)}
        try:
            await asyncio.to_thread(
                _write_atomic, self.path.with_name("resources.json"), _dump(data)
            )
        except OSError as exc:
            self._failed(exc, "resources.json not written", again=False)

    async def _taps(self, key: str | None) -> list[Path]:
        """Act on the inbox if something came; the files to remove after the next write."""
        now = self.hub.clock()
        if not self.hub.tapped or now < self.retry:
            return []
        self.looked = now
        self.hub.tapped = False  # first: a file that comes from here on sets it again
        try:
            return await self.inbox.read(key)
        except Exception as exc:
            self._failed(exc, "the inbox was not read", again=True)
            return []

    def _failed(self, exc: Exception, what: str, again: bool) -> None:
        if repr(exc) != self.error:
            log.error("phone: %s", what, exc_info=exc)
        self.error = repr(exc)
        if again:
            self.hub.tapped, self.retry = True, self.hub.clock() + EVERY

    def _write(self, new: dict) -> None:
        data = {"version": VERSION, "written_at": _moment(self.hub.now())} | new
        self.path.parent.mkdir(exist_ok=True)
        text = _dump(data)
        left = ""
        if len(text) >= LIMIT:
            steps = data["steps"]
            data["steps"] = _fit(steps, len(text) - LIMIT + 1)
            text = _dump(data)
            left = _left_out(steps, data["steps"], len(text))
        _write_atomic(self.path, text)
        if left and left != self.left:
            log.warning("phone: %s over %d KB: %s", self.path.name, LIMIT // 1024, left)
        self.left = left

    def _write_reports(self) -> None:
        """`phone/reports/<project>.json`, each only when it changed."""
        new, folder = old_reports(self.hub), self.path.parent / "reports"
        if new == self.reports or folder.is_symlink():  # a link: hubd would empty another folder
            return
        for project, reports in new.items():
            path = folder / f"{project}.json"
            data = {"version": VERSION, "project": project, "reports": reports}
            if not path.is_file() or path.read_bytes() != _dump(data):  # by the hubd before
                path.parent.mkdir(parents=True, exist_ok=True)
                _write_atomic(path, _dump(data))
        for path in folder.glob("*.json"):
            if path.stem not in new and synced(path):
                path.unlink(missing_ok=True)
        self.reports = new

    async def loop(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            await self.tick()
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), TICK)
