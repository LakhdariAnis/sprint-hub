"""The Hub: owns the index and the runner. Every change goes through it, one at a time."""

import asyncio
import logging
import shlex
import subprocess
import tempfile
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Collection, Iterator
from contextlib import aclosing, contextmanager, suppress
from dataclasses import asdict
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from watchfiles import awatch

from hubd import (
    bulk,
    close,
    days,
    files,
    focus,
    folders,
    importer,
    init,
    messages,
    night,
    permits,
    pictures,
    review,
    room,
    session,
    sprint_table,
    step_report,
    usage,
    video,
    worktree,
)
from hubd.close import Closed
from hubd.context import Context, build, graph_block
from hubd.explainer import FILE as EXPLAINER_FILE
from hubd.explainer import refresh_weakspots, weakspots
from hubd.graph import Built, FakeGraph, GraphSource
from hubd.idle import Idle
from hubd.importer import git
from hubd.internship import CHECK_REPLIES, FolderInternship, InternshipSource
from hubd.model import (
    DayPlan,
    DayProject,
    Deadline,
    NotFound,
    Project,
    Review,
    Run,
    State,
    Step,
    TaskState,
    one_line,
)
from hubd.notify import Click, Notifier
from hubd.runners.base import CHANGES, GO_ON, RATE_LIMIT, AgentRunner, RunEnded
from hubd.settings import Settings
from hubd.sprint_table import Sprint, parse_sprints
from hubd.states import Actor, Event, InvalidTransition, transition
from hubd.vault import (
    FileError,
    StepEntry,
    _guard,
    _join,
    _load_project,
    _load_step,
    _write_atomic,
    answer_question,
    live_file,
    load_day,
    load_deadlines,
    load_vault,
    made_for,
    parse_questions,
    parse_tasks,
    planned_hours,
    save_account,
    save_archived,
    save_day,
    save_graph,
    save_look,
    save_parallel,
    save_sprint,
    save_step,
    save_time,
    save_type,
    save_workspace,
    step_tasks,
    synced,
    tick_deadline,
    tick_task,
    time_line,
    worktrees,
)

log = logging.getLogger(__name__)

COMMANDS = Path(".claude/commands")
END = ("at goal", "stopped", "needs you")  # a day lane in one of these starts nothing more
LOOK_MINUTES = 30  # a look at a lane's step counts as work on it this long, or until the next
NOW_EVENTS = (
    "step",
    "tasks",
    "day",
    "bulk",
    "removed",
    "internship",
    "profile",
)  # events that may change `/now`
WAIT_GAP = 30.0  # seconds between two "waits for you" popups of one session and kind
CLOSE_AFTER = 5.0  # seconds a finished step's terminal stays: its last hook still talks to hubd
MESSAGE_EVERY = 2.0  # seconds between two looks at the messages that wait (1214)
ACCOUNT_EVERY = 5.0  # seconds between two looks at the Claude accounts (1305)
CLOSED = 3.0  # seconds a chat's process is gone before it is resumed: its `SessionEnd` comes first
STARTING = timedelta(minutes=2)  # a new run may have no process yet
SETTLED = timedelta(minutes=10)  # from here a run counts with what it uses (`room.counts`)
MINUTE = 60.0  # seconds until the queues and the profile are looked at again; an event is sooner
TURN = timedelta(minutes=30)  # a step that had no RAM this long goes before all others
LAST = "~"  # sorts after every ISO time: a step that has not waited yet
HALT = (
    20.0  # seconds a stopped run gets to end; its fence kills what is left after 10 (`fence.RUN`)
)
BY_YOU = "stopped by you"  # why a queue stopped, when Anis did it
CHOICES = ("auto", "away", "laptop")  # who sets how much RAM the runs may take (1405)
MOVES = "its chat is moving to another account"
REFUSED = timedelta(hours=1)  # a move that was refused shows this long
HEARD = 10.0  # seconds since the listening hook of an open chat asked: longer ago, it is not there


# For Claude, when the chat of a finished step goes on in a folder of its own (1611b).
OWN_FOLDER = """\
This chat goes on in {own}, a git worktree with the work of branch {branch}: another step works in \
the folder it ran in before. Change files only in {own}, never in {before}, also when this chat \
named paths there. Commit what you change, in the worktree as it is: never switch its branch, and \
never merge into another one, sprint-hub merges it when the chat ends. A fixed port may be taken: \
use another one, and never stop a program you did not start."""


class MergeConflict(InvalidTransition):
    def __init__(self, reason: str, files: list[str]):
        super().__init__(reason)
        self.files = files


def step_json(entry: StepEntry) -> dict:
    """A step as clients see it: frontmatter, runs, review and checklist."""
    tasks = [
        {"text": t.text, "state": t.state.name}
        | ({"at": at.isoformat(timespec="seconds")} if (at := entry.seen.get(t.text)) else {})
        for t in entry.tasks
    ]
    questions = [q.model_dump() for q in entry.questions]
    return {
        "project": entry.project,
        **entry.step.model_dump(mode="json"),
        "tasks": tasks,
        "questions": questions,
        "run_gone": entry.run_gone,
        "planned": entry.planned,
    }


def remote_control(project: Project, step: Step) -> str:
    """`on`, `off (project)` or `off (step)`: the step's own `remote_control:` wins."""
    if step.remote_control is not None:
        return "on" if step.remote_control else "off (step)"
    return "on" if project.remote_control else "off (project)"


def spec_text(entry: StepEntry) -> str | None:
    """The repo spec of a step; None when it has none, or it was removed from the repo."""
    return entry.spec.read_text() if entry.spec and entry.spec.is_file() else None


def gone(entry: StepEntry) -> bool:
    """Its run stopped before the step was done (Anis, a closed terminal, an API error): it can go
    on in the same chat."""
    step = entry.step
    return step.state == State.doing and step.by == "claude" and entry.run_gone and bool(step.runs)


def _uses(entry: StepEntry) -> set[str]:
    return room.uses(spec_text(entry))


async def _any_of(*events: asyncio.Event) -> None:
    """Until one is set, a `MINUTE` at most."""
    waits = [asyncio.create_task(e.wait()) for e in events]
    await asyncio.wait(waits, timeout=MINUTE, return_when=asyncio.FIRST_COMPLETED)
    for wait in waits:
        wait.cancel()


class Hub:
    def __init__(
        self,
        vault: Path,
        runner: Callable[[RunEnded], AgentRunner],
        notifier: Notifier,
        projects: Path | None = None,
        graph: GraphSource | None = None,
        state: Path | None = None,
        internship: InternshipSource | None = None,
        folders: Path | None = None,
        ram: Callable[[Collection[str]], room.Ram] | None = None,
        disk: Callable[[Path], tuple[int, float] | None] | None = None,
        idle: Idle | None = None,
        weigh: Callable[[str], bool] | None = None,
        home: Path | None = None,
        limits_of: usage.Read | None = None,
    ):
        """`state`: the file the bulk queues are kept in (None: memory only).

        `ram`: reads the RAM of the PC and of these sessions' runs (`room.read`); None, demo and
        tests: no step waits for room. `disk`: the same for the free space (`room.disk`).

        `idle`: says whether somebody is at the PC; None: Auto is Laptop. `weigh`: gives the runs
        the CPU share of a profile (`fence.weigh`).

        `folders`: where parallel sprints get their folder (None, demo and tests: in the vault).
        `home`: new projects go in its `Projects` and `Work` (the same).

        `limits_of`: reads how much of a Claude account is used (`usage.read`); None: not known.
        """
        self.vault = vault = vault.resolve()  # watchfiles reports absolute paths
        self.folders = folders or vault / "worktrees"
        self.home = home or vault / "home"
        self.projects_file = projects.resolve() if projects else None  # `projects.toml`
        self.index = load_vault(vault)
        self.queues: set[asyncio.Queue[dict]] = set()
        self.runner = runner(self.run_ended)
        self.notifier = notifier
        self.left_out: dict[Path, str] = {}  # files too big for the phone, and why (`phone_files`)
        self.limits = Settings()  # hub.toml: how much RAM the runs may take (`create_app` sets it)
        self.ram = ram
        self.ram_error = False  # logged once
        self.disk = disk
        self.full: dict[int, Path] = {}  # disks Anis was told are almost full -> a folder on it
        self.starting: set[tuple[str, str]] = set()  # in `start`, not `doing` yet: they count
        self.freed = asyncio.Event()  # a run ended: `bulk_loop` looks who can start now
        self.clock = time.monotonic  # tests move it
        self.waited: dict[tuple[str, str], float] = {}  # (session, kind) -> last popup
        self.asking: set[str] = set()  # sessions whose permission prompt is open (903)
        self.permits = permits.RunPermits(lambda: self.clock())  # what they ask, for the phone
        # What each step's Claude account lacks (1305): of the running ones and the next to start.
        self.lacks: dict[tuple[str, str], dict[str, str]] = {}
        self.asked: set[tuple[str, str]] = set()  # to start, also when that was refused
        self.account_error = ""  # logged once
        self.limits_of = limits_of
        self.chat_accounts: Callable[[], set[str]] = set  # those of the app's chats (`create_app`)
        self.usage: dict[str, usage.Account] = {}  # Claude account -> how much of it is used (1601)
        self.rc_warned = False  # the "no --remote-control" popup is sent once
        # Now's needs (906): when each was first seen, so the list is oldest first.
        # shortcut: memory only, a restart dates them all anew; keep them in day.json if it matters
        self.since: dict[tuple[str, ...], str] = {}
        self.changes = 0  # one more per event: `phone.Writer` looks at it
        # Files may wait in `phone/inbox/`: `phone.Writer` reads them. At start they always may.
        self.tapped = True
        self.now_version = 0  # the `now` event's number, one more per change
        self.lock = asyncio.Lock()
        self.blocks: dict[Path, str | None] = {}  # why each step was blocked when last sent
        self.graph = graph or FakeGraph()  # `hubd serve` passes GraphifyGraph
        self.internship = internship  # None: the `type: internship` project's `path:` (1002)
        self.graphs: dict[str, dict] = {}  # project -> its graph's status, for its page
        self.builds: dict[str, asyncio.Task[None]] = {}  # the one build running per project
        self.setups: set[Path] = set()  # sprint folders whose `setup.sh` runs now (1202)
        self.launches = 0  # chats that open now: `tidy` leaves their folders alone
        self.kept: dict[tuple[str, str], str] = {}  # why a finished step's own folder stays (1611b)
        self.shrinks: set[asyncio.Task[None]] = set()  # report videos made smaller (1105)
        self.closing: set[asyncio.Task[None]] = set()  # terminals of steps that are done
        self.shrink_lock = asyncio.Lock()  # one ffmpeg at a time
        self.again: set[str] = set()  # projects asked for while their build ran
        self.bulk_path = state
        # What Anis sent from the phone (1513): out of the synced vault, but in demo and tests.
        self.pictures = state.with_name("pictures") if state else vault / "pictures"
        # project -> its bulk queue (803), `<project>/<n>` -> parallel sprint n's own (1203); kept
        # across restarts
        self.bulks = bulk.load(state)
        # id -> a message to a step chat (1214), in the order Anis wrote them; kept across restarts
        self.messages_path = state.with_name("messages.json") if state else None
        self.messages = bulk.load(self.messages_path)
        self.listeners: dict[str, tuple[float, float]] = {}  # session -> (its start, last asked)
        # Sessions in a turn: only a hook of that turn gives them a message. One that listens could
        # take it while the last words are written, and the turn end would close the step.
        self.working: set[str] = set()
        # Sessions Anis stopped, until their chat is resumed: what their hooks still say is no end.
        self.halted: set[str] = set()
        # The moves to another account (1706), as `Moves` keeps them; the sessions of the steps that
        # move right now, which nothing starts; those whose last answer was that it is full.
        self.moves: dict[str, dict] = {}
        self.moving: set[str] = set()
        self.limited: set[str] = set()
        self.short = asyncio.Event()  # an account needs a look now: it wakes `usage_loop`
        self.signed: dict[str, bool] = {}  # account -> logged in at the last `check_logins`
        self.logins: dict[
            str, tuple[float, bool]
        ] = {}  # account -> `clock` of the look, has it one
        self.closed: dict[str, float] = {}  # session -> `clock` when its process was first missed
        self.now = datetime.now  # tests move it: the day's shifts (902)
        self.idle, self.weigh = idle, weigh
        self.gone = False  # nobody is at the PC, as `idle` said last
        self.turned = asyncio.Event()  # the profile changed: `profile_loop` sets the CPU share
        self.weighed: str | None = None  # the profile whose CPU share the runs have
        self.profile_path = state.with_name("profile.json") if state else None
        kept = bulk.load(self.profile_path)  # Anis's choice and when he made it (1405)
        self.choice = c if (c := kept.get("choice")) in CHOICES else "auto"
        self.chosen: datetime | None = None
        with suppress(TypeError, ValueError):
            self.chosen = datetime.fromisoformat(kept.get("at")).astimezone()
        self.day_path = state.with_name("day.json") if state else None
        self.day_run = bulk.load(self.day_path)  # the day started: its date and lanes (902)
        for project, settings in self.index.projects.items():
            if settings.graph and (g := self.graph.load(project)):
                self.graphs[project] = {"state": "built", "nodes": len(g.nodes), "at": g.built_at}
        for entry in self.index.steps:  # a hook sent while hubd was down never arrived
            if entry.step.state == State.doing and entry.step.by == "claude":
                runs = entry.step.runs
                entry.run_gone = not (runs and self.runner.running(runs[-1].session))
                if (
                    entry.run_gone
                    and runs
                    and self.runner.api_error(runs[-1].session) == RATE_LIMIT
                ):
                    self.limited.add(runs[-1].session)
        for m in self.messages.values():  # hubd stopped while it resumed a chat with them
            if m["state"] == "sending":
                m["state"] = "got" if self.runner.running(m["session"]) else "waiting"

    async def focus(self, project: str) -> int:
        """Switch the desktop to the project's workspace; returns its number."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        if (workspace := self.index.projects[project].workspace) is None:
            raise NotFound(f"{project} has no workspace: set `workspace:` in its project.md")
        await self.runner.focus(workspace)
        return workspace

    async def set_workspace(self, project: str, workspace: int | None) -> None:
        """Write the project's Hyprland workspace (None = anywhere) to its project.md."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        path = self.vault / "projects" / project / "project.md"
        async with self.lock:
            await asyncio.to_thread(save_workspace, path, workspace)
            self._reload_all()

    async def set_account(self, project: str, account: str) -> None:
        """Write the Claude login of the project's runs and chats to its project.md."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        path = self.vault / "projects" / project / "project.md"
        async with self.lock:
            if why := session.unknown(account):
                raise InvalidTransition(why)
            await asyncio.to_thread(save_account, path, account)
            self._reload_all()
        self.usage_changed()  # which accounts are in use

    async def set_archived(self, project: str, archived: bool) -> None:
        """Archive or unarchive the project in its project.md."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        path = self.vault / "projects" / project / "project.md"
        async with self.lock:
            await asyncio.to_thread(save_archived, path, archived)
            self._reload_all()

    async def set_type(self, project: str, kind: str) -> None:
        """Write the project's type (what its explainer's stages follow) to its project.md."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        path = self.vault / "projects" / project / "project.md"
        async with self.lock:
            await asyncio.to_thread(save_type, path, kind)
            self._reload_all()

    async def set_look(self, project: str, name: str, value: str | None) -> None:
        """Write the project's `color:` or `short:` (None = the default) to its project.md."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        path = self.vault / "projects" / project / "project.md"
        async with self.lock:
            await asyncio.to_thread(save_look, path, name, value)
            self._reload_all()

    async def set_parallel(self, project: str, sprint: int, on: bool) -> None:
        """Mark a sprint parallel in its project.md, or not: only before any of it started."""
        async with self.lock:
            if (settings := self.index.projects.get(project)) is None:
                raise NotFound(f"no project {project}")
            if on == (sprint in settings.parallel):
                return
            if on and settings.review != "sprint":
                raise InvalidTransition("a parallel sprint needs `review: sprint`")
            steps = [e for e in self.index.steps if (e.project, e.step.sprint) == (project, sprint)]
            if not steps:
                raise NotFound(f"{project} has no sprint {sprint}")
            for e in steps:  # its branch is made and stacked (or not) when its first step starts
                if e.step.state != State.todo or e.step.runs:
                    how = e.step.state.value if e.step.state != State.todo else "run before"
                    raise InvalidTransition(
                        f"sprint {sprint} has started (step {e.step.step} is {how}): "
                        "parallel cannot change"
                    )
            if any(
                q.get("sprint") == sprint and (q.get("running") or q.get("queue"))
                for q in (self.bulks[k] for k in self._queues(project))
            ):
                raise InvalidTransition(f"sprint {sprint} has a bulk run going: empty it first")
            path = self.vault / "projects" / project / "project.md"
            marked = set(settings.parallel) ^ {sprint}
            await asyncio.to_thread(save_parallel, path, list(marked))
            self._reload_all()

    async def set_graph(self, project: str, on: bool) -> None:
        """Turn the project's code graph on (a first build starts now) or off."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        path = self.vault / "projects" / project / "project.md"
        async with self.lock:
            await asyncio.to_thread(save_graph, path, on)
            self._reload_all()
        self.rebuild(project)

    def rebuild(self, project: str) -> None:
        """Build the project's graph in the background if it has `graph: on`.

        One build per project at a time; asks while it runs queue one more, never more.
        """
        settings = self.index.projects.get(project)
        if not (settings and settings.graph):
            return
        if project in self.builds:
            self.again.add(project)
        else:
            self.builds[project] = asyncio.create_task(self._build(project))

    async def _build(self, project: str) -> None:
        try:
            while True:
                self.again.discard(project)
                self._graph_status(project, {"state": "building"})
                repo = self.repo(project)
                built = (
                    await asyncio.to_thread(self.graph.build, repo, project)
                    if repo
                    else Built(reason="no repo: set repo: in its project.md")
                )
                if built.reason:
                    self._graph_status(project, {"state": "failed", "reason": built.reason})
                else:
                    at = datetime.now(UTC).isoformat(timespec="seconds")
                    self._graph_status(project, {"state": "built", "nodes": built.nodes, "at": at})
                    with suppress(
                        OSError, ValueError
                    ):  # the page is Claude's: a build never fails on it
                        if await asyncio.to_thread(self.weakspots, project):
                            self.emit({"type": "explainer_weakspots", "project": project})
                settings = self.index.projects.get(project)
                if project not in self.again or not (settings and settings.graph):
                    return
        finally:
            del self.builds[project]

    def weakspots(self, project: str) -> bool:
        """Put the graph's weak spots in explainer.md, no Claude call. True: the file changed."""
        path = self.vault / "projects" / project / EXPLAINER_FILE
        if not path.is_file() or (graph := self.graph.load(project)) is None:
            return False
        return refresh_weakspots(path, weakspots(graph, self.graph.report(project)))

    def _graph_status(self, project: str, status: dict) -> None:
        self.graphs[project] = status
        self.emit({"type": f"graph_{status['state']}", "project": project, **status})

    def emit(self, event: dict) -> None:
        if (
            event.get("type") != "resources"
        ):  # the phone's file is not built again for these numbers
            self.changes += 1
        for queue in self.queues:
            queue.put_nowait(event)
        if event.get("type") in ("step", "tasks") and event.get("sprint_branch"):
            # A step of a `review: sprint` sprint merged or changed: its review (807) refreshes.
            self.emit({"type": "sprint", "project": event["project"], "sprint": event["sprint"]})
        if event.get("type") in ("step", "removed") and self.queues:
            for e in self.index.steps:  # a step that needs it: sent too when that changed
                if e.project == event["project"] and event["step"] in e.step.needs:
                    if self.blocks.get(e.path) != (why := self.blocked_why(e)):
                        self.blocks[e.path] = why
                        for queue in self.queues:
                            queue.put_nowait({"type": "step", **self.step_json(e)})
        if event.get("type") in NOW_EVENTS:
            self._now_changed()

    def _now_changed(self) -> None:
        """Now may have changed: a new version; the page refetches `/now` (906)."""
        self.now_version += 1
        with suppress(NotFound):  # a lane's step file just removed: dated on the next change
            self.now_view()  # dates the needs that just appeared
        self.emit({"type": "now", "version": self.now_version})

    @contextmanager
    def subscribe(self) -> Iterator[asyncio.Queue[dict]]:
        queue: asyncio.Queue[dict] = asyncio.Queue()
        self.blocks = {e.path: self.blocked_why(e) for e in self.index.steps if e.step.needs}
        self.queues.add(queue)
        try:
            yield queue
        finally:
            self.queues.discard(queue)

    def repo(self, project: str) -> Path | None:
        settings = self.index.projects.get(project)
        return self.vault / settings.repo if settings and settings.repo else None

    def chat_dir(self, project: str) -> Path | None:
        """Where a chat about the project runs: its repo, or the Internship project's folder."""
        settings = self.index.projects.get(project)
        if settings and settings.type == "internship" and settings.path:
            return self.vault / settings.path.expanduser()
        return self.repo(project)

    def chat_folder(self, typed: str) -> tuple[Path, str | None]:
        """The folder of a chat that names one (1611c), and the project when it is its repo: that
        opens as the project's chat. NotFound: why no chat runs there."""
        real = folders.check(typed, self.home, self.vault)
        for project in self.index.projects:
            if (own := self.chat_dir(project)) and own.is_dir() and own.resolve() == real:
                return own, project
        if why := folders.untrusted(real, self.home):
            raise NotFound(why)
        return real, None

    def of_internship(self, folder: Path) -> bool:
        """Is `folder` the internship project's, or inside it? Its chats stay on the laptop."""
        return any(
            folder.resolve().is_relative_to(own.resolve())
            for project, s in self.index.projects.items()
            if s.type == "internship"
            for own in (self.chat_dir(project), self.repo(project))
            if own
        )

    def new_chat_dir(self, project: str | None, place: str | None) -> Path:
        """Where a new chat from the phone runs. NotFound: why it cannot."""
        if place is not None:
            if (folder := self.limits.places.get(place)) is None:
                raise NotFound(f"no place {place}: the places are in hub.toml on the laptop")
            if not (path := Path(folder).expanduser()).is_dir():
                raise NotFound(f"the folder of {place} is not on the laptop any more")
            return path
        settings = self.index.projects.get(project)
        if settings is None:
            raise NotFound(f"no project {project}")
        if settings.type == "internship":  # its chats can name companies and hold mails
            raise NotFound(f"the chats of {settings.name} stay on the laptop")
        if settings.archived:
            raise NotFound(f"project {settings.name} is archived")
        if (repo := self.repo(project)) is None or not repo.is_dir():
            raise NotFound(f"project {settings.name} has no repo on the laptop")
        return repo

    def new_project_dir(self, name: str, kind: str) -> Path:
        """Make the empty folder of a new project; its name is the project's id too.
        InvalidTransition: why it cannot be, and nothing was made."""
        folder = init.safe_folder(name)
        if not folder:
            raise InvalidTransition(
                f"{name} gives no folder name: use at least one letter from a to z, or a digit"
            )
        for project, settings in self.index.projects.items():
            if folder in (init.safe_folder(project), init.safe_folder(settings.name)):
                raise InvalidTransition(f"there is already a project {settings.name}")
        if (self.vault / "projects" / folder).exists():  # one hubd cannot read
            raise InvalidTransition(f"the vault already has a folder projects/{folder}")
        parent = self.home / init.KINDS[kind]
        parent.mkdir(parents=True, exist_ok=True)
        for there in parent.iterdir():  # `FreeRtos` too, next to it `freertos` is a trap
            if init.safe_folder(there.name) == folder:
                raise InvalidTransition(f"there is already a folder {self.tilde(there)}")
        (parent / folder).mkdir()
        return parent / folder

    async def new_project(self, name: str, repo: Path) -> None:
        """Make the empty folder `repo` a git repo and a project of the vault."""
        await asyncio.to_thread(_git, repo, "init", "-q", "-b", "main")
        async with self.lock:
            folder = self.vault / "projects" / repo.name
            await asyncio.to_thread(init.create, folder, name, repo)
            self._reload_all()

    def tilde(self, path: Path) -> str:
        return f"~/{path.relative_to(self.home)}"

    def repo_missing(self, project: str) -> bool:
        repo = self.repo(project)
        return repo is not None and not repo.is_dir()

    def _repo_dirs(self) -> set[Path]:
        """Every repo folder to watch: `sprint/` of each repo and worktree, each repo's commands.

        Not a worktree's link to its repo's `sprint/` (1201): each change would come twice.
        """
        repos = [r for p in self.index.projects if (r := self.repo(p))]
        trees = repos + [t for r in repos for t in worktrees(r) if not (t / "sprint").is_symlink()]
        sprints = {s for t in trees if (s := t / "sprint").is_dir()}
        return sprints | {c for r in repos if (c := r / COMMANDS).is_dir()}

    def _watchable(self, _: object, path: str) -> bool:
        if Path(path).is_relative_to(self.vault / "phone"):  # the rest are hubd's own files
            inbox, images = (self.vault / "phone" / f for f in ("inbox", "pictures"))
            tap = Path(path).parent == inbox and path.endswith(".json") and synced(Path(path))
            image = Path(path).parent == images and path.endswith((".jpg", ".png", ".webp"))
            return tap or image or Path(path) in (inbox, images)
        if not synced(Path(path)):
            return ".sync-conflict-" in path  # never loaded, but Today counts them
        if self._chat_of(Path(path)):  # its new folder too: a file in it may have had no event
            return True
        if Path(path).is_dir():  # a new project or steps folder: reload reads the vault again
            return Path(path).is_relative_to(self.vault / "projects")
        shown = Path(path).suffix.lower() in step_report.MEDIA
        if (shown or Path(path).parent.name == files.FOLDER) and self._reported(Path(path)):
            return True
        return path.endswith(".md") or Path(path) == self.projects_file  # `.md` skips `.tmp` too

    async def watch(self, stop: asyncio.Event) -> None:
        """Reload each changed file of the vault, the repos' `sprint/` and `projects.toml`.

        Runs until `stop`. When a repo's or worktree's `sprint/` appears or goes, watching restarts.
        """
        known = self._repo_dirs()
        loaded = self.vault.is_dir()
        fresh = True  # read at start, before any watch: what came since has no event
        since: float | None = None  # the last watch's last round: later changes had no event
        while not stop.is_set():
            if not loaded and self.vault.is_dir():
                # `hubd init` made the vault: read it. Nothing is imported, `hubd import` does that.
                async with self.lock:
                    self._reload_all()
                known, loaded = self._repo_dirs(), True
            roots = self._roots(known)
            if not roots:  # nothing to watch yet: the vault is not there
                await asyncio.sleep(1)
                continue
            # The timeout also yields: a `sprint/` that appears has no event, this check finds it.
            watching = awatch(
                *roots,
                watch_filter=self._watchable,
                debounce=50,
                stop_event=stop,
                rust_timeout=1000,
                yield_on_timeout=True,
            )
            try:
                async with aclosing(watching):
                    async for changes in watching:
                        if fresh:  # a file written while watching (re)started had no event
                            fresh = False
                            self.tapped = True
                            async with self.lock:
                                self._reload_all()
                            if since is not None:  # the vault alone does not hold the repos' files
                                for path in await asyncio.to_thread(_changed, known, since):
                                    await self.reload(path)
                        since = time.time()
                        for path in sorted({p for _, p in changes}):
                            await self.reload(Path(path))
                        if (now := self._repo_dirs()) != known:
                            await self._import_projects(now - known)
                            known = now
                            break
                        if (
                            self._roots(known) != roots
                        ):  # the vault or projects.toml's folder appeared
                            break
            except OSError:  # a watched folder vanished between the check and the watch
                known = self._repo_dirs()
                await asyncio.sleep(1)
            fresh = True

    def _roots(self, sprints: set[Path]) -> list[Path]:
        """The folders to watch that exist now; a missing vault is watched once it appears."""
        config = self.projects_file.parent if self.projects_file else None
        return [p for p in (self.vault, *sprints, config) if p and p.is_dir()]

    async def _import_projects(self, sprints: set[Path]) -> None:
        """Import the projects whose `sprint/` just appeared: its specs may be there already.

        Always reads the vault again: a worktree's `sprint/` has no specs but may hold a checklist.
        """
        async with self.lock:
            for project, settings in self.index.projects.items():
                repo = self.repo(project)
                if repo and {repo / "sprint", repo / COMMANDS} & sprints:
                    folder = self.vault / "projects" / project
                    await asyncio.to_thread(importer.import_project, folder, settings, repo)
            self._reload_all()

    async def reload(self, path: Path) -> None:
        """Bring one changed file into the index and tell subscribers what changed."""
        if path.is_relative_to(self.vault / "phone"):
            self.tapped = True  # `phone.Writer` acts on it
            return
        if ".sync-conflict-" in path.name:
            self.emit({"type": "reload"})  # a copy appeared or went: Today recounts them
            return
        if steps := self._reported(path):
            for project, step in steps:
                self.emit({"type": "step_report", "project": project, "step": step})
            return
        if chat := self._chat_of(path):
            self.emit({"type": "chat_files", "chat": chat})
            return
        if path.is_dir():  # a file written into a new folder before its watch existed has no event
            async with self.lock:
                self._reload_all()
            return
        async with self.lock:
            parts = path.relative_to(self.vault).parts if path.is_relative_to(self.vault) else ()
            if len(parts) == 4 and parts[0] == "projects" and parts[2] == "steps":
                old = next((e.step.review for e in self.index.steps if e.path == path), False)
                self._reload_step(parts[1], path)
                new = next((e for e in self.index.steps if e.path == path), None)
                if old is not False and new:
                    _log_verdict(old, new)
            elif len(parts) == 3 and parts[0] == "projects" and parts[2] == "project.md":
                self._reload_all()
            elif len(parts) == 2 and parts[0] == "days":
                self._reload_day(path)
            elif parts == ("deadlines.md",):
                self._reload_deadlines(path)
            elif path == self.projects_file:
                await self._sync_projects()
            elif path.parent.parts[-2:] == COMMANDS.parts:
                self._reload_command(path)
            elif self._readme_project(path):
                self.emit({"type": "sprints"})
            elif project := self._spec_project(path):
                await self._reload_spec(project, path)
            else:
                self._reload_tasks(path)

    def _chat_of(self, path: Path) -> str | None:
        """The chat whose report or files `path` is one of (1705)."""
        root = files.of_chat(self.vault, "")
        return path.relative_to(root).parts[0] if root in path.parents else None

    def _reported(self, path: Path) -> list[tuple[str, str]]:
        """(project, step) of the report `path` is in; a new `reports/` has all of its folders:
        a file written into a folder before its watch existed has no event."""
        parts = path.relative_to(self.vault).parts if path.is_relative_to(self.vault) else ()
        if len(parts) < 3 or (parts[0], parts[2]) != ("projects", step_report.FOLDER):
            return []
        if len(parts) == 3:
            return [(parts[1], d.name) for d in sorted(path.glob("*")) if d.is_dir()]
        if len(parts) == 4 and not path.is_dir():
            return []  # `reports/sprint-<n>.md`, the client report: its own events
        return [(parts[1], parts[3])]

    def _reload_all(self) -> None:
        # shortcut: the whole vault is read again; fine for a few projects.
        old = {e.path: e for e in self.index.steps}
        self.index = load_vault(self.vault)
        for entry in self.index.steps:
            if was := old.get(entry.path):
                entry.seen, entry.run_gone = was.seen, was.run_gone
                _log_verdict(was.step.review, entry)  # its own event would find nothing new
        self.emit({"type": "reload"})
        for entry in self.index.steps:  # a spec that came or went with no event: the lists lack it
            if (was := old.get(entry.path)) and was.spec != entry.spec:
                self.emit({"type": "step", **self.step_json(entry), "spec": spec_text(entry)})

    async def _sync_projects(self) -> None:
        """`projects.toml` changed: a project the vault lacks gets its folder and its steps."""
        path = self.projects_file
        self.index.errors = [e for e in self.index.errors if e.path != path]
        try:
            wanted = await asyncio.to_thread(init.load_projects, path)
        except ValueError as exc:
            self.index.errors.append(FileError(path, None, str(exc)))
            self.emit({"type": "error", "path": str(path), "line": None, "message": str(exc)})
            return
        created = False
        for name, repo in wanted:
            folder = self.vault / "projects" / init.slug(name)
            if (folder / "project.md").exists() or not repo.is_dir():
                continue
            try:
                await asyncio.to_thread(init.create, folder, name, repo)
                project = _load_project(folder / "project.md")
                await asyncio.to_thread(importer.import_project, folder, project, repo)
            except (OSError, ValueError) as exc:
                self.index.errors.append(FileError(folder, None, str(exc)))
                continue
            created = True
        if created:
            self._reload_all()

    def _reload_day(self, path: Path) -> None:
        """A day file written outside hubd (Obsidian, Syncthing): `day` when its plan changed."""
        try:
            old = self.index.days.pop(date.fromisoformat(path.stem), None)
        except ValueError:  # not a date: load_day lists it as a broken file
            old = None
        was = [e for e in self.index.errors if e.path == path]
        self.index.errors = [e for e in self.index.errors if e.path != path]
        plan = _guard(self.index, path, load_day) if path.is_file() else None
        if plan:
            self.index.days[plan.date] = plan
        if plan != old or was != [e for e in self.index.errors if e.path == path]:
            self.emit({"type": "day", "date": path.stem})

    def _readme_project(self, path: Path) -> str | None:
        """The project whose repo has `path` as its `sprint/README.md`."""
        return next(
            (
                p
                for p in self.index.projects
                if (r := self.repo(p)) and path == r / "sprint/README.md"
            ),
            None,
        )

    def sprint_tables(self) -> tuple[dict[str, list[Sprint]], list[FileError]]:
        """The sprint table of each project, read now; what a file got wrong comes back as errors.

        Read per request, not kept: a few small files, and the answer is never stale.
        """
        tables: dict[str, list[Sprint]] = {}
        problems: list[FileError] = []
        for project in self.index.projects:
            repo = self.repo(project)
            path = repo / "sprint/README.md" if repo else None
            if path is None or not path.is_file():
                continue  # a project without sprints has nothing to say
            try:
                tables[project], found = parse_sprints(project, path.read_text())
            except (OSError, ValueError) as exc:
                problems.append(FileError(path, None, f"cannot read the sprint table: {exc}"))
                continue
            problems += [FileError(path, line, message) for line, message in found]
        return tables, problems

    def day(self, day: date) -> dict:
        """The plan of `day` (none saved: the default day, no lane) with its lanes' steps.

        A broken day file: the default day, and `error` says what is wrong with the file.
        """
        out = days.view(self.index, self.index.days.get(day) or DayPlan(date=day))
        if day == self.now().date():  # today: each lane, A, B, C…, with its state (903)
            started = self.day_run.get("date") == day.isoformat()
            for i, lane in enumerate(out["projects"]):
                state = self.lane_state(lane["project"]) if started else {"state": "idle"}
                lane |= {"lane": chr(ord("A") + i)} | state
        path = self.vault / "days" / f"{day}.md"
        if error := next((e for e in self.index.errors if e.path == path), None):
            out["error"] = error.message
        return out

    async def answer_question(self, project: str, step_id: str, question: str, answer: str) -> None:
        """Answer an open question in the step's `sprint/questions` file (409: not open)."""
        if not (answer := one_line(answer)):
            raise InvalidTransition("the answer is empty")
        async with self.lock:
            entry = self.entry(project, step_id)
            repo = self.repo(project)
            path = live_file(repo, "questions", step_id) if repo else None
            if path is None:
                raise NotFound(f"step {step_id} has no questions file")
            try:
                await asyncio.to_thread(answer_question, path, question, answer)
            except ValueError as exc:
                raise InvalidTransition(str(exc)) from None
            entry.questions = parse_questions(path.read_text())
            self.emit({"type": "tasks", **self.step_json(entry)})

    async def tick_deadline(self, when: date, text: str) -> None:
        """Tick one line of `deadlines.md` (409: it is not there as sent)."""
        path = self.vault / "deadlines.md"
        async with self.lock:
            try:
                await asyncio.to_thread(tick_deadline, path, when, text)
            except ValueError as exc:
                raise InvalidTransition(str(exc)) from None
            self._reload_deadlines(path)

    def _reload_deadlines(self, path: Path) -> None:
        deadlines, errors = load_deadlines(path)
        kept = [e for e in self.index.errors if e.path != path]
        self.index.deadlines, self.index.errors = deadlines, kept + errors
        self.emit({"type": "reload"})

    async def save_day(self, plan: DayPlan) -> dict:
        """Check each lane's goal (409 with the reason), write `days/<date>.md`, emit `day`."""
        async with self.lock:
            await self._save_day(plan)
        return self.day(plan.date)

    async def _save_day(self, plan: DayPlan) -> None:
        days.check(self.index, plan, date.today())
        path = await asyncio.to_thread(save_day, self.vault, plan)
        self.index.days[plan.date] = plan
        self.index.errors = [e for e in self.index.errors if e.path != path]
        self.emit({"type": "day", "date": plan.date.isoformat()})

    async def plan_lane(self, day: date, project: str, lane: DayProject | None) -> None:
        """Set one project's lane of today or tomorrow, or add it at the end (the phone, 1212).
        None: take it out (1304); as on the laptop, what already runs goes on.

        As Save on the plan page: a lane whose goal is not listed any more is left out.
        """
        async with self.lock:
            if (day - self.now().date()).days not in (0, 1):
                raise InvalidTransition(f"{day} is not today or tomorrow")
            path = self.vault / "days" / f"{day}.md"
            if any(e.path == path for e in self.index.errors):
                raise InvalidTransition(f"the day file of {day} is broken: fix it on the laptop")
            plan = self.index.days.get(day) or DayPlan(date=day)
            listed = {
                c["project"]: [s["step"] for s in c["steps"]]
                for c in days.candidates(self.index, day)
            }
            if lane is None and not any(x.project == project for x in plan.projects):
                return  # no day file only to say that
            lanes = [
                lane if x.project == project else x
                for x in plan.projects
                if x.project == project or x.goal in listed.get(x.project, [])
            ]
            if lane not in lanes:
                lanes.append(lane)
            lanes = [x for x in lanes if x]
            await self._save_day(plan.model_copy(update={"projects": lanes}))

    def day_strip(self, day: date) -> list[dict]:
        return days.strip(self.index, self.index.days.get(day) or DayPlan(date=day))

    async def set_own_time(self, day: date, project: str, hours: float) -> list[dict]:
        """One project's own time of `day`, written at once (905); the rest of the file stays."""
        async with self.lock:
            if project not in self.index.projects:
                raise NotFound(f"no project {project}")
            old = self.index.days.get(day) or DayPlan(date=day)
            plan = DayPlan.model_validate(  # the model refuses a time that is not a pill
                old.model_dump() | {"own_time": {**old.own_time, project: hours}}
            )
            path = await asyncio.to_thread(save_day, self.vault, plan)
            self.index.days[day] = plan
            self.index.errors = [e for e in self.index.errors if e.path != path]
            self.emit({"type": "day", "date": day.isoformat()})
        return self.day_strip(day)

    def day_candidates(self, day: date) -> list[dict]:
        """Each open step also says why a run up to it stops there (`blocked`, else None)."""
        out = days.candidates(self.index, day)
        for c in out:
            # `review: sprint`: a step the lane runs first is merged by then, so it is no wait.
            merges = self.index.projects[c["project"]].review == "sprint"
            ahead: list[str] = []
            for s in c["steps"]:
                entry = self.entry(c["project"], s["step"])
                s["blocked"] = self.blocked_why(entry, ahead)
                if merges and entry.step.state != State.done:
                    ahead.append(s["step"])
        return out

    async def start_day(self, day: date) -> dict:
        """Start today's lanes: an alone lane's bulk queue holds its steps up to the goal, a
        with-me lane's first step starts as a normal run. A lane already going is left alone."""
        async with self.lock:
            if day != self.now().date():
                raise InvalidTransition(f"{day} is not today: only today's plan starts")
            plan = self.index.days.get(day)
            if plan is None or not plan.projects:
                raise InvalidTransition(f"{day} has no lane: plan it on Tomorrow first")
            if not plan.shifts:
                raise InvalidTransition(f"{day} is a day off")
            if self.day_run.get("date") != day.isoformat():
                self.day_run = {"date": day.isoformat(), "lanes": {}}
            lanes, started = self.day_run["lanes"], []
            for lane in plan.projects:
                p = lane.project
                if p in lanes and self.lane_state(p)["state"] != "stopped":
                    continue  # going, waiting, at its goal or waiting for Anis
                paused = p in lanes and lanes[p]["stopped"] == "paused"
                if (q := self.bulks.get(p)) and (q.get("running") or q.get("queue")) and not paused:
                    continue  # a bulk run of the project goes on
                lanes[p] = {"mode": lane.mode, "goal": lane.goal, "next": None, "stopped": None}
                if lane.mode == "with-me":
                    lanes[p] |= self._lane_at(lane)
                    started.append(p)
                    continue
                steps = [
                    e
                    for e in days.lane_steps(self.index, lane)
                    if e.step.state != State.doing or gone(e)
                ]
                if self.index.projects[p].review != "sprint":
                    lanes[p]["stopped"] = "alone needs review: sprint"
                    continue
                else:
                    # A rerun resumes its chat without the bulk rules: it waits for Anis.
                    if fix := next((e for e in steps if e.step.state == State.changes), None):
                        steps = steps[: steps.index(fix)]
                    old = self.bulks.get(p) or {}
                    running = old.get("running") if paused else None
                    queued, ended = self._bulk_list(steps, running)
                    if fix and ended is None:
                        ended = {"step": fix.step.step, "reason": "changes: rerun it with Anis"}
                    if queued:
                        await asyncio.to_thread(bulk.prepare, self._run_repo(p))
                    self.bulks[p] = {
                        "sprint": days.current_sprint(self.index, p),
                        "queue": queued,
                        "done": 0,
                        "day": day.isoformat(),
                        "needs": ended,
                        "past": bulk.past(old),
                    } | (
                        {k: old[k] for k in ("running", "started", "wait", "ran") if k in old}
                        if running
                        else {}
                    )
                started.append(p)
            out: dict = {"started": started}
            now = self.now()
            if not days.in_shift(plan, now):
                at = days.next_shift(plan, now)
                out["next_shift"] = at.isoformat(timespec="minutes") if at else None
                out["wait"] = f"the next shift opens at {at:%H:%M}" if at else "no shift left today"
            if started:
                n = len(started)
                wait = f"; {out['wait']}" if "wait" in out else ""
                self.notifier.notify("Day started", f"Day started: {n} lane{'s' * (n > 1)}{wait}")
                self.day_run.pop("done", None)
            for p in started:  # after "Day started": a lane done at once may end the day
                if p in self.bulks and self.bulks[p].get("day") == day.isoformat():
                    self._bulk_changed(p)
            self._day_changed()
        for p in started:
            await self._lane_go(p)
        return self.day_status() | out

    async def stop_day(self, day: date) -> dict:
        """Empty every lane's queue; the steps running go on. Lanes at their goal or waiting for
        Anis stay so; the others are stopped."""
        async with self.lock:
            if self.day_run.get("date") != day.isoformat():
                raise InvalidTransition(f"{day} was not started")
            stop = {p for p in self.day_run["lanes"] if self.lane_state(p)["state"] not in END}
            for p, lane in self.day_run["lanes"].items():
                lane["next"] = None
                if p in stop:
                    lane["stopped"] = "the day was stopped"
                if (q := self.bulks.get(p)) and q.get("day") == day.isoformat():
                    q["queue"] = []
                    q.pop("retry_at", None)
                    self._bulk_changed(p)
            self._day_changed()
        return self.day_status()

    async def pause_lane(self, day: date, project: str) -> dict:
        """Pause one lane (Now's `p`): its queue empties, the step running goes on, the lane is
        `stopped`. Start the day starts it again."""
        async with self.lock:
            lane = self.day_run.get("lanes", {}).get(project)
            if self.day_run.get("date") != day.isoformat() or lane is None:
                raise InvalidTransition(f"{project} is not a lane of {day}")
            if self.lane_state(project)["state"] in END:
                raise InvalidTransition(f"{project} has nothing left to pause")
            lane["next"] = None
            lane["stopped"] = "paused"
            if (q := self.bulks.get(project)) and q.get("day") == day.isoformat():
                q["queue"] = []
                q.pop("retry_at", None)
                self._bulk_changed(project)
            self._day_changed()
        return self.day_status()

    def _shift_open(self, day: str | None) -> bool:
        """Now in a shift of `day`; always for a bulk run that is not a day's lane."""
        plan = self.index.days.get(date.fromisoformat(day)) if day else None
        return plan is None or days.in_shift(plan, self.now())

    async def _lane_go(self, project: str) -> None:
        """Start the lane's next step: from the bulk queue, or the with-me one due."""
        lane = self.day_run["lanes"][project]
        if lane["stopped"] or not self._shift_open(self.day_run["date"]):
            if lane.pop("waiting", None):
                self._day_changed()
            return  # it waits for the next shift
        if lane["mode"] == "alone":
            q = self.bulks[project]
            if q["queue"] and not q.get("running") and not q.get("retry_at"):
                await self._bulk_next(project)
            return
        if not (step_id := lane["next"]):
            return
        entry = self.entry(project, step_id)
        if self.blocked_by(entry):  # it waits for its needs, `check_bulk` asks again each minute
            if lane.pop("waiting", None):  # not for room: nobody waits for it
                self._day_changed()
            return
        due = entry.step.state in (State.todo, State.changes)
        never = self._too_big(entry) if due else None
        if due and not never and (why := self._hold(entry, lane)):
            if self._wait(lane, step_id, why):  # as in `_bulk_next`
                self._day_changed()
            return
        lane.pop("waiting", None)
        lane["next"] = None
        if not due:
            self._day_changed()  # done outside hubd (`D`) while it waited: it waits for checked
            return
        try:
            if never:
                raise InvalidTransition(never)
            await self.start(project, step_id)
        except (InvalidTransition, NotFound) as exc:
            lane["stopped"] = getattr(exc, "reason", str(exc))
        self._day_changed()

    def _lane_at(self, lane: DayProject) -> dict:
        """A with-me lane's step now (`at`) and the one to start (`next`): the first open step up
        to the goal. A running one goes on; a `by: me` one is Anis's to do, nothing starts."""
        steps = days.lane_steps(self.index, lane)
        if not steps:
            return {"at": None, "next": None}
        step = steps[0].step
        go = step.state in (State.todo, State.changes) and step.by != "me"
        return {"at": step.step, "next": step.step if go else None}

    async def checked(self, project: str, step_id: str) -> Step:
        """Anis looked at a done step, it is OK: the flag, not approve. In a with-me lane of
        today it was the lane's step: the next one starts (inside a shift, else it waits)."""
        await self.checked_steps(project, [step_id])
        return self.entry(project, step_id).step

    async def checked_steps(self, project: str, step_ids: Collection[str]) -> None:
        """`checked` for several steps, a whole bulk run: one that is not done refuses them all."""
        async with self.lock:
            entries = [self.entry(project, s) for s in step_ids]
            for entry in entries:
                if entry.step.state != State.done:
                    raise InvalidTransition(
                        f"step {entry.step.step} is {entry.step.state}: only a done step is checked"
                    )
            for entry in entries:
                at = self.now().replace(microsecond=0)
                new = entry.step.model_copy(update={"checked": at})
                await asyncio.to_thread(save_step, entry.path, new)
                entry.step = new
                self.emit({"type": "step", **self.step_json(entry)})
            self.look(project)
            lane = self.day_run.get("lanes", {}).get(project)
            today = self.day_run.get("date") == self.now().date().isoformat()
            go = (
                today
                and lane is not None
                and lane["mode"] == "with-me"
                and not lane["stopped"]
                and lane.get("at") in step_ids
            )
            if go:
                step_id = lane["at"]
                goal = DayProject(project=project, mode="with-me", goal=lane["goal"])
                lane |= self._lane_at(goal)
                lane["from"] = {"step": step_id, "next": lane["at"], "runs": 0}
                if lane["at"]:  # what `unchecked` compares: a new run = it started
                    lane["from"]["runs"] = len(self.entry(project, lane["at"]).step.runs)
                self._day_changed()
        if go:
            await self._lane_go(project)

    async def unchecked(self, project: str, step_id: str) -> Step:
        """Undo `checked` (the Review page's `u`); refused once the lane started its next step."""
        async with self.lock:
            entry = self.entry(project, step_id)
            if entry.step.state != State.done or not entry.step.checked:
                raise InvalidTransition(f"step {step_id} is not a checked step: nothing to undo")
            lane = self.day_run.get("lanes", {}).get(project)
            moved = lane.get("from") if lane else None
            if moved and moved["step"] == step_id:
                if moved["next"]:
                    after = self.entry(project, moved["next"]).step
                    if after.state == State.doing or len(after.runs) > moved["runs"]:
                        raise InvalidTransition(
                            f"step {step_id}: {after.step} has started, too late to undo"
                        )
                lane |= {"at": step_id, "next": None}
                del lane["from"]
            new = entry.step.model_copy(update={"checked": None})
            await asyncio.to_thread(save_step, entry.path, new)
            entry.step = new
            self.emit({"type": "step", **self.step_json(entry)})
            if moved:
                self._day_changed()
            return new

    def look(self, project: str) -> None:
        """Anis looked at or acted on a step of a lane of the started day: a mark on Now's strip."""
        if project in self.day_run.get("lanes", {}):
            at = self.now().isoformat(timespec="seconds")
            self.day_run.setdefault("looks", []).append([at, project])
            self._day_changed()

    def _strip(self, letters: dict[str, str], now: datetime) -> list[dict]:
        """Who Anis worked on: each look lasts until the next one, `LOOK_MINUTES` at most, or
        now; side by side looks at one lane are one span."""
        looks = [(datetime.fromisoformat(t), p) for t, p in self.day_run.get("looks", [])]
        looks = [(t, p) for t, p in sorted(looks) if p in letters]
        spans: list[dict] = []
        for i, (t, p) in enumerate(looks):
            end = min(t + timedelta(minutes=LOOK_MINUTES), now)
            if i + 1 < len(looks):
                end = min(end, looks[i + 1][0])
            last = spans[-1] if spans else None
            if last and last["project"] == p and last["to"] == t:
                last["to"] = end
            else:
                spans.append({"lane": letters[p], "project": p, "from": t, "to": end})
        return [s | {"from": f"{s['from']:%H:%M}", "to": f"{s['to']:%H:%M}"} for s in spans]

    def lane_state(self, project: str) -> dict:
        """`idle`, `outside shift` (its next step waits for a shift), `running`, `asks` (its step
        has a question or a permission open), `waits` (done, not checked), `needs you`, `stopped`
        (with the reason) or `at goal`."""
        out = self._lane_state(project)
        if out["state"] == "waiting":
            shut = not self._shift_open(self.day_run.get("date"))
            out["state"] = "outside shift" if shut else "idle"
        elif out["state"] == "running" and self._asks(project, out["step"]):
            out["state"] = "asks"
        return out

    def _asks(self, project: str, step_id: str) -> bool:
        entry = self.entry(project, step_id)
        runs = entry.step.runs
        return any(not q.answered for q in entry.questions) or (
            bool(runs) and runs[-1].session in self.asking
        )

    def _lane_state(self, project: str) -> dict:
        lane = self.day_run.get("lanes", {}).get(project)
        if lane is None:
            return {"state": "idle"}  # not started
        if lane["stopped"]:
            return {"state": "stopped", "reason": lane["stopped"]}
        if lane["mode"] == "alone":
            q = self.bulks.get(project, {})
            if q.get("running"):  # also the last step of a queue Anis stopped
                return {"state": "running", "step": q["running"], "queue": q["queue"]}
            if stopped := q.get("stopped"):
                return {"state": "stopped", **stopped}
            if q.get("queue"):
                why = {"reason": w["reason"]} if (w := q.get("waiting")) else {}
                return {"state": "waiting", "step": q["queue"][0], "queue": q["queue"]} | why
            if needs := q.get("needs"):
                return {"state": "needs you", **needs}
            return {"state": "at goal"}
        if lane["next"]:
            due = (project, lane["next"])
            entry = next((e for e in self.index.steps if (e.project, e.step.step) == due), None)
            why = self.blocked_why(entry) if entry else None
            why = why or lane.get("waiting", {}).get("reason")
            return {"state": "waiting", "step": lane["next"]} | ({"reason": why} if why else {})
        at = lane.get("at")  # None: at its goal, or a lane started before 903
        step = next(
            (e.step for e in self.index.steps if (e.project, e.step.step) == (project, at)), None
        )
        if step is None or step.state == State.approved or step.checked:
            goal = DayProject(project=project, mode="with-me", goal=lane["goal"])
            if not (steps := days.lane_steps(self.index, goal)):
                return {"state": "at goal"}
            step = steps[0].step
        if step.state == State.doing:
            return {"state": "running", "step": step.step}
        if step.state == State.done:
            return {"state": "waits", "step": step.step}  # for Anis's "checked"
        if step.by == "me":
            return {"state": "needs you", "step": step.step, "reason": "by: me, Anis ticks it"}
        if step.state == State.changes:
            return {"state": "idle", "step": step.step, "reason": "changes requested: s reruns it"}
        return {"state": "idle", "step": step.step}

    def day_status(self) -> dict:
        """The started day: each lane of its plan, A, B, C…, with its state."""
        day = self.day_run.get("date")
        plan = self.index.days.get(date.fromisoformat(day)) if day else None
        lanes = [
            {"lane": chr(ord("A") + i), "project": p.project, "mode": p.mode, "goal": p.goal}
            | self.lane_state(p.project)
            for i, p in enumerate(plan.projects if plan else [])
        ]
        return {"date": day, "lanes": lanes}

    def now_view(self) -> dict:
        """All the Now screen shows (906): the day and its shift, its steps, and each lane."""
        now = self.now()
        day = now.date()
        if (run := self.day_run.get("date")) and run != day.isoformat():
            # a night shift past midnight is still the day it started on
            plan = self.index.days.get(date.fromisoformat(run))
            day = plan.date if plan and days.in_shift(plan, now) else day
        plan = self.index.days.get(day) or DayPlan(date=day)
        plan_lanes = [p for p in plan.projects if p.project in self.index.projects]
        # started: a lane of this plan was; a plan made new after the start starts again
        started = self.day_run.get("date") == day.isoformat() and any(
            p.project in self.day_run["lanes"] for p in plan_lanes
        )
        lanes = [
            self._now_lane(chr(ord("A") + i), p, started, now) for i, p in enumerate(plan_lanes)
        ]
        shift, at = days.shift_at(plan, now), days.next_shift(plan, now)
        squares = []
        for lane, p in zip(lanes, plan_lanes, strict=True):
            current = (lane["current"] or {}).get("step")  # done, not checked: maybe no run
            today = [
                e
                for e in days.project_steps(self.index, p.project)
                if days.done_on(e.step, day, (State.done, State.approved))
                or (e.step.checked and e.step.checked.date() == day)  # a `by: me` one has no run
                or (e.step.step == current and e.step.state == State.done)
            ]
            squares += [
                {"lane": lane["lane"], "project": p.project, "step": e.step.step}
                | {"state": e.step.state, "checked": e.step.checked is not None}
                for e in today + days.lane_steps(self.index, p)
            ]
        letters = {x["project"]: x["lane"] for x in lanes}
        parallel, two = self._parallel_cards(letters), self._two_sprints()
        return {
            "version": self.now_version,
            "day": {
                "date": day.isoformat(),
                "started": started,
                "shift": shift[0] if shift else None,
                "ends": f"{shift[1]:%H:%M}" if shift else None,
                "left": int((shift[1] - now).total_seconds() // 60) if shift else None,
                "next_shift": f"{at:%H:%M}" if at else None,
                "shifts": [[f"{a:%H:%M}", f"{b:%H:%M}"] for a, b, _ in days.shifts(plan)],
            },
            # Start the day does something: lanes not started yet (one added to the plan after
            # the start too), or stopped ones
            "start": bool(lanes)
            and bool(plan.shifts)
            and (
                not started
                or any(x["state"] == "stopped" for x in lanes)
                or any(p.project not in self.day_run["lanes"] for p in plan_lanes)
            ),
            "steps": {
                "done": sum(s["state"] in (State.done, State.approved) for s in squares),
                "planned": len(squares),
                "items": squares,
            },
            "strip": self._strip({x["project"]: x["lane"] for x in lanes}, now) if started else [],
            "lanes": lanes,
            "parallel": parallel,
            "two": sorted(two),
            "needs": self._needs(lanes, mail := self._mail(), parallel, two),
            "mail": mail,
            "profile": self.profile_view(),
            "room": self.room_view(),
        }

    def _mail(self) -> dict | None:
        """The @ lane (1010): what waits in the Internship project, None when nothing does.
        It has no shift time and starts nothing; `folder` is where Enter opens Mails."""
        found = [p for p, s in self.index.projects.items() if s.type == "internship"]
        folder = self.chat_dir(found[0]) if found else None
        source = self.internship or (FolderInternship(folder) if folder else None)
        if not source:
            return None
        try:
            mails, replies = source.mails(), source.replies().replies
        except OSError:
            return None
        check = [m for m in mails if m.folder == "to-check"]
        send = [m for m in mails if m.folder == "to-send"]
        reply = [r for r in replies if r.state == "open"]
        if not (check or send or reply):
            return None
        parts = [(len(check), "to check"), (len(send), "to send"), (len(reply), "reply")]
        if len(reply) > 1:
            parts[2] = (len(reply), "replies")
        return {
            "project": found[0],
            "check": len(check),
            "send": len(send),
            "reply": len(reply),
            "why": ", ".join(f"{n} {w}" for n, w in parts if n),
            "folder": "to-check" if check else "to-send" if send else "replies",
            "command": send[0].command if send else None,
            "file": send[0].file if send else None,
        }

    def _needs(
        self,
        lanes: list[dict],
        mail: dict | None = None,
        parallel: list[dict] = [],  # noqa: B006 (only read)
        two: set[str] = set(),  # noqa: B006
    ) -> list[dict]:
        """What waits for Anis, oldest first: a with-me step done (check it), an open question
        or permission prompt of a running step, a Claude account that cannot start (1305), a lane
        that needs him or stopped, the @ mails."""
        letters = {x["project"]: x["lane"] for x in lanes}
        found: list[tuple[tuple[str, ...], dict]] = []

        def need(kind: str, project: str, step: str | None, why: str, action: str) -> None:
            entry = self.entry(project, step) if step else None
            title = entry.step.title if entry else None
            sprint = entry.step.sprint if entry and project in two else None
            item = {"kind": kind, "lane": letters.get(project), "project": project}
            item |= {"step": step, "title": title, "why": why, "action": action, "sprint": sprint}
            found.append(((kind, project, step or "", why), item))

        for x in lanes:
            p, step = x["project"], x.get("step")
            if x["state"] == "waits":
                need("check", p, step, "done: look at it, then check it", "check")
            elif x["state"] == "needs you":
                need("needs you", p, step, x.get("reason") or "waits for you", "open")
            elif x["state"] == "stopped" and x.get("reason") != BY_YOU:  # he knows
                need("stopped", p, step, x.get("reason") or "stopped", "start")
        for x in parallel:
            if x["state"] == "stopped" and x["current"] and x["reason"] != BY_YOU:
                need("stopped", x["project"], x["step"], x["reason"], "open")
        for e in self.index.steps:
            if e.step.state != State.doing:
                continue
            for q in e.questions:
                if not q.answered:
                    need("question", e.project, e.step.step, q.text, "answer")
            if e.step.runs and e.step.runs[-1].session in self.asking:
                need("permission", e.project, e.step.step, "Claude asks for a permission", "open")
        said = set()
        for (p, step), lacks in self.lacks.items():  # those that run come first
            entry = next(
                (e for e in self.index.steps if (e.project, e.step.step) == (p, step)), None
            )
            if entry is None or entry.step.state in (State.done, State.approved):
                continue  # until the next look
            why = ". ".join(lacks.values())
            if entry.step.state == State.doing or (p, why) not in said:
                need("account", p, step, why, "open")
            said.add((p, why))
        if mail:  # one item while mails wait: its text changes, its age does not
            item = {"kind": "mail", "lane": "@", "project": mail["project"], "step": None}
            item |= {"title": "Mails", "why": mail["why"], "action": "open", "mail": mail}
            found.append((("mail", mail["project"], "", ""), item))
        at = self.now().isoformat(timespec="seconds")
        self.since = {key: self.since.get(key, at) for key, _ in found}  # a need gone is forgotten
        out = [item | {"since": self.since[key]} for key, item in found]
        return sorted(out, key=lambda item: item["since"])

    def _now_lane(self, letter: str, lane: DayProject, started: bool, now: datetime) -> dict:
        """A lane on Now: its state, its step now with the ring's minutes, and how the next ones
        start: `after <id>`, `needs <id>`, `after you check`, `auto` or `needs you`."""
        p, settings = lane.project, self.index.projects[lane.project]
        state = self.lane_state(p) if started else {"state": "idle"}
        steps = days.lane_steps(self.index, lane)
        doing = [e for e in steps if e.step.state == State.doing]  # one may run by hand
        at = state.get("step") or next((e.step.step for e in doing + steps), None)
        if state["state"] == "at goal":
            at = None
        current = self._current(p, at) if at else None
        nxt, prev, stop = [], at, None
        # `review: sprint`: a step before this one in the lane is merged by then, so it is no wait.
        ahead = [at] if at and settings.review == "sprint" else []
        for e in steps:
            if e.step.step == at:
                continue
            waits = e.step.by == "me" or (
                lane.mode == "alone"
                and (e.step.state == State.changes or bulk.bulk_no(spec_text(e)))
            )
            blocked = self.blocked_by(e, ahead)
            if e.step.state == State.doing:
                how = "running"  # started by hand, outside the lane
            elif waits:
                how = "needs you"
            elif stop:
                how = f"after {stop}"
            elif blocked:
                how = f"needs {blocked[0]}"
            elif lane.mode == "alone":
                how = "auto"
            elif prev == at and current and current["state"] == State.done:
                how = "after you check"
            else:
                how = f"after {prev}"
            nxt.append({"step": e.step.step, "title": e.step.title, "how": how})
            stop = stop or (e.step.step if waits or blocked else None)
            prev = e.step.step
            if settings.review == "sprint":
                ahead.append(prev)
        return {
            "lane": letter,
            "project": p,
            "name": settings.name,
            "mode": lane.mode,
            "goal": lane.goal,
            "workspace": settings.workspace,
            **state,
            "waiting": self._why(self._holder(p, lane.mode)) if started else None,
            "current": current,
            "next": nxt,
        }

    def _holder(self, project: str, mode: str) -> dict:
        """What waits for a lane: its bulk queue (alone), else the lane of the day."""
        if mode == "alone":
            return self.bulks.get(project, {})
        return self.day_run.get("lanes", {}).get(project, {})

    def _current(self, project: str, step_id: str) -> dict:
        """The step a card on Now is on, with the ring's minutes."""
        entry = self.entry(project, step_id)
        step, runs = entry.step, entry.step.runs
        running = step.state == State.doing and runs
        return {
            "step": step_id,
            "title": step.title,
            "state": step.state,
            "tasks": [sum(t.state == TaskState.done for t in entry.tasks), len(entry.tasks)],
            # running: minutes since the run started (runs keep the wall clock, not `now`);
            # else the last run's minutes
            "minutes": int((datetime.now() - runs[-1].started).total_seconds() // 60)
            if running
            else (runs[-1].minutes if runs else None),
            "median": round(days.step_minutes(self.index, project)),
            "needs": self.blocked_why(entry),  # None: nothing keeps it from starting
        }

    def _parallel_cards(self, letters: dict[str, str]) -> list[dict]:
        """A card per parallel sprint whose own queue goes or stopped (1205), shaped like a lane.
        Not part of the day plan: no goal; its letter is None when the project has no lane.
        """
        cards = []
        for key, q in self.bulks.items():
            project, _, number = key.partition("/")
            settings = self.index.projects.get(project)
            running, queue = q.get("running"), q.get("queue", [])
            stopped = q.get("stopped")
            if not (number and settings and (running or queue or stopped or q.get("retry_at"))):
                continue
            known = {e.step.step: e for e in self.index.steps if e.project == project}
            reason = None
            if running:
                asks = running in known and self._asks(project, running)
                state, at = "asks" if asks else "running", running
            elif stopped:
                state, at, reason = "stopped", stopped["step"], stopped["reason"]
            else:
                state, at = "idle", queue[0] if queue else None
                reason = "goes on in a moment" if q.get("retry_at") else None
            card = {"lane": letters.get(project), "project": project, "name": settings.name}
            card |= {"sprint": int(number), "mode": "alone", "goal": ""}
            card |= {"workspace": settings.workspace, "state": state}
            card |= {"step": at} if at else {}
            card |= {"reason": reason} if reason else {}
            card["waiting"] = self._why(q)
            card["current"] = self._current(project, at) if at in known else None
            card["next"] = [
                {"step": n, "title": known[n].step.title, "how": "auto"}
                for n in queue
                if n != at and n in known
            ]
            cards.append(card)
        return sorted(cards, key=lambda c: (c["project"], c["sprint"]))

    def _two_sprints(self) -> set[str]:
        """The projects with two sprints running (or with a queue) at once: Now names the sprint."""
        found = {
            (e.project, e.step.sprint)
            for e in self.index.steps
            if e.step.state == State.doing and e.step.sprint
        }
        for key, q in self.bulks.items():
            if q.get("sprint") and (q.get("running") or q.get("queue") or q.get("stopped")):
                found.add((key.partition("/")[0], q["sprint"]))
        return {p for p, n in Counter(p for p, _ in found).items() if n > 1}

    def _day_changed(self) -> None:
        self._day_check()
        bulk.save(self.day_path, self.day_run)
        if day := self.day_run.get("date"):
            self.emit({"type": "day", "date": day})

    def _day_check(self) -> None:
        """Every lane at its goal, stopped or waiting for Anis: tell Anis, once a day."""
        lanes = self.day_status()["lanes"]
        if self.day_run.get("done") or not lanes or any(x["state"] not in END for x in lanes):
            return
        self.day_run["done"] = True
        bulk.save(self.day_path, self.day_run)
        n = {s: sum(x["state"] == s for x in lanes) for s in END}
        said = ", ".join(f"{v} {s}" for s, v in n.items() if v)
        self.notifier.notify("Day done", f"Day done: {said}")

    def eta(self, project: str) -> dict:
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        tables, _ = self.sprint_tables()
        return sprint_table.eta(project, tables, self.index.steps)

    async def close_sprint(
        self, project: str, number: int, own_hours: float | None = None, write: bool = False
    ) -> Closed:
        """Flow E of the `new-sprint` skill; `write=False` is the preview and changes nothing."""
        async with self.lock:
            repo = self.repo(project)
            if project not in self.index.projects or repo is None:
                raise NotFound(f"no project {project} with a repo")
            return await self._close(project, repo, number, own_hours, write)

    async def _close(
        self,
        project: str,
        repo: Path,
        number: int,
        own_hours: float | None,
        write: bool,
        approving: dict[str, float] | None = None,
    ) -> Closed:
        """`close_sprint` under the lock already held."""
        tables, _ = self.sprint_tables()
        steps = self.index.steps
        closed = await asyncio.to_thread(
            close.plan,
            repo,
            project,
            number,
            own_hours,
            steps,
            tables,
            approving,
            self.index.days,
        )
        if not write:
            return closed
        await asyncio.to_thread(close.write, repo, closed, date.today())
        for entry in steps:
            if entry.project == project and entry.step.step in closed.moved:
                save_sprint(entry.path, closed.next)
                entry.step.sprint = closed.next
                self.emit({"type": "step", **self.step_json(entry)})
        await self._archive_videos(project, repo, number)
        return closed

    async def _archive_videos(self, project: str, repo: Path, number: int) -> None:
        """The closed sprint's report videos leave the vault; a failure never undoes the close."""
        for entry in self.index.steps:
            if entry.project != project or entry.step.sprint != number:
                continue
            args = (self._report_dir(entry), repo, number, entry.step.step)
            for why in await asyncio.to_thread(step_report.to_laptop, *args):
                log.warning("%s %s: video not moved: %s", project, entry.step.step, why)
                self.notifier.notify(
                    "Video not moved", f"{project} {entry.step.step}, still in the vault: {why}"
                )

    async def approve_sprint(
        self, project: str, number: int, own_hours: float | None = None, write: bool = False
    ) -> dict:
        """Merge `sprint/<n>` into base (locally, never pushed), approve every step, close (701).

        `write=False` is the preview: base, the commits to merge, the close preview: no change.
        Refused unless the sprint review is ready (805). A refused close or merge changes nothing;
        `sprint/<n>` and the step branches are kept.
        """
        async with self.lock:
            settings, repo = self.index.projects.get(project), self.repo(project)
            if settings is None or repo is None:
                raise NotFound(f"no project {project} with a repo")
            if settings.review != "sprint":
                raise InvalidTransition(f"project {project} has review: step, approve each step")
            entries = [
                e for e in self.index.steps if e.project == project and e.step.sprint == number
            ]
            if not entries:
                raise NotFound(f"project {project}: no step in sprint {number}")
            why = review.not_ready(entries)
            base, branch = settings.base, f"sprint/{number}"
            hours = {e.step.step: _hours(e.step) for e in entries}
            # The close's own refusals (no row, closed, tracked sprint/) come before the merge.
            closed = await self._close(project, repo, number, own_hours, False, hours)
            if not write:
                log = await asyncio.to_thread(
                    git, repo, "log", "--format=%h %s", f"{base}..{branch}"
                )
                commits = log.splitlines()
                return {
                    "base": base,
                    "branch": branch,
                    "ready": not why,
                    "why": why,
                    "commits": commits,
                    "close": asdict(closed),
                }
            if why:
                raise InvalidTransition(f"sprint {number} is not ready: {why}")
            folder = worktree.path(self.folders, project, number)
            if folder in self.setups:  # a chat of it is opening
                raise InvalidTransition(f"{folder} is still being set up, try again after that")
            try:
                commit = await asyncio.to_thread(_merge, repo, base, branch)
            except MergeConflict as exc:
                where = shlex.quote(str(folder if folder.is_dir() else repo))
                why = (
                    f"{branch} into {base}: conflict in {', '.join(exc.files)}; nothing merged. "
                    f"Fix: cd {where} && git switch {branch} && git merge {base}, resolve, "
                    "git commit, then approve again"
                )
                self.notifier.notify("Merge conflict", f"{project}: {why}")
                raise MergeConflict(why, exc.files) from exc
            for entry in entries:
                new = transition(entry.step, Event.approve, Actor.me)
                save_step(entry.path, new)
                entry.step = new
                self.emit({"type": "step", **self.step_json(entry)})
                await asyncio.to_thread(self._write_time, project, repo, new, commit)
            self.rebuild(project)
            if kept := await asyncio.to_thread(worktree.remove, repo, folder):
                self.notifier.notify("Folder kept", f"{project} {branch}: {folder}: {kept}")
            if self.bulks.pop(f"{project}/{number}", None):  # its queue goes with the sprint
                bulk.save(self.bulk_path, self.bulks)
                event = {"type": "bulk", "project": project, "changed": number}
                self.emit(event | self.bulk_status(project))
            closed = await self._close(project, repo, number, own_hours, True)
            return {"base": base, "branch": branch, "commit": commit, "close": asdict(closed)}

    def _spec_project(self, path: Path) -> str | None:
        """The project whose repo has `path` as a `sprint/<id>-*.md` spec."""
        if not importer.step_id(path):
            return None
        return next(
            (p for p in self.index.projects if (r := self.repo(p)) and path.parent == r / "sprint"),
            None,
        )

    async def _reload_spec(self, project: str, path: Path) -> None:
        """A new spec makes its vault step; an existing vault step is left alone."""
        step_id = importer.step_id(path) or ""
        folder = self.vault / "projects" / project
        target = folder / "steps" / f"{step_id}.md"
        repo = self.repo(project)
        if path.exists() and not target.exists() and repo:
            args = (folder, self.index.projects[project], repo, path)
            await asyncio.to_thread(importer.import_project, *args)
            self._reload_step(project, target)
            return
        entry = next((e for e in self.index.steps if e.path == target), None)
        if entry is None:
            return
        spec = _join(project, entry.path, entry.step, repo).spec
        if spec != entry.spec:
            entry.spec = spec
            self.emit({"type": "step", **self.step_json(entry), "spec": spec_text(entry)})

    def _reload_step(self, project: str, path: Path) -> None:
        old = next((e for e in self.index.steps if e.path == path), None)
        # API reads run in other threads: they see the whole old list or the whole new one.
        others = [e for e in self.index.steps if e is not old]
        broken = any(e.path == path for e in self.index.errors)
        self.index.errors = [e for e in self.index.errors if e.path != path]
        if not path.exists():
            self.index.steps = others
            if old:
                self.emit({"type": "removed", "project": project, "step": old.step.step})
            elif broken:  # a broken file deleted: its error leaves the list
                self.emit({"type": "error", "path": str(path), "removed": True})
            return
        step = _guard(self.index, path, _load_step)
        if step is None:
            self.index.steps = others
            error = self.index.errors[-1]
            line, message = error.line, error.message
            self.emit({"type": "error", "path": str(path), "line": line, "message": message})
            return
        entry = _join(project, path, step, self.repo(project))
        if old:
            entry.seen, entry.run_gone = old.seen, old.run_gone
        self.index.steps = sorted([*others, entry], key=lambda e: (e.project, e.path))
        if old is None or old.step != step or old.tasks != entry.tasks:
            self.emit({"type": "step", **self.step_json(entry)})

    def _reload_command(self, path: Path) -> None:
        """A command file changed or came after its spec: hours, `needs` or `model` may have."""
        for entry in self.index.steps:
            repo = self.repo(entry.project)
            if repo and path == repo / COMMANDS / f"sprint-{entry.step.step}.md":
                planned = planned_hours(repo, entry.step.step)
                new = importer.update_late(entry.path, repo, entry.step.step)
                if planned != entry.planned or new:
                    entry.planned = planned
                    if new:  # the vault's step has no derived sprint: keep the one shown
                        new.sprint = new.sprint or entry.step.sprint
                        entry.step = new
                    self.emit({"type": "step", **self.step_json(entry)})

    def _reload_tasks(self, path: Path) -> None:
        for entry in self.index.steps:
            repo = self.repo(entry.project)
            if repo is None or path.name != f"{entry.step.step}.md":
                continue
            trees = (repo, *worktrees(repo))
            if path.parent in [t / "sprint" / "questions" for t in trees]:
                file = live_file(repo, "questions", entry.step.step)
                questions = parse_questions(file.read_text()) if file else []
                if questions != entry.questions:
                    entry.questions = questions
                    self.emit({"type": "tasks", **self.step_json(entry)})
            if entry.step.by == "me":
                continue  # a `by: me` checklist is in the step file, reloaded with it
            if path.parent in [t / "sprint" / "progress" for t in trees]:
                file = live_file(repo, "progress", entry.step.step)
                tasks = parse_tasks(file.read_text()) if file else []
                if tasks != entry.tasks:
                    before, now = {t.text: t.state for t in entry.tasks}, datetime.now()
                    entry.seen = {
                        t.text: now if before.get(t.text) != t.state else entry.seen.get(t.text)
                        for t in tasks
                    }
                    entry.tasks = tasks
                    self.emit({"type": "tasks", **self.step_json(entry)})

    def entry(self, project: str, step_id: str) -> StepEntry:
        for entry in self.index.steps:
            if entry.project == project and entry.step.step == step_id:
                return entry
        raise NotFound(f"no step {project}/{step_id}")

    def _report_dir(self, entry: StepEntry) -> Path:
        return step_report.folder(self.vault, entry.project, entry.step.step)

    async def report(self, project: str, step_id: str) -> dict:
        """The step's report, or what stands in for it (1105)."""
        entry = self.entry(project, step_id)
        found = await asyncio.to_thread(
            step_report.read, self._report_dir(entry), self.repo(project), step_id
        )
        if found is None:
            raise NotFound(f"no report of {project} {step_id}")
        return found

    def report_media(self, project: str, step_id: str, name: str) -> Path:
        path = step_report.media_file(self._report_dir(self.entry(project, step_id)), name)
        if path is None:
            raise NotFound(f"no media {name} in the report of {project} {step_id}")
        return path

    def sprint_branch(self, entry: StepEntry) -> str | None:
        """`sprint/<n>` of a step of a `review: sprint` project; else None, or with no sprint."""
        project = self.index.projects.get(entry.project)
        if project is None or project.review != "sprint" or entry.step.sprint is None:
            return None
        return f"sprint/{entry.step.sprint}"

    def step_json(self, entry: StepEntry) -> dict:
        spec = spec_text(entry)
        return {
            **step_json(entry),
            "account": self.account(entry),
            "full": self.step_full(entry),
            "move": self.move_of(project=entry.project, step=entry.step.step),
            "ram_notes": room.notes(
                entry.step.step,
                spec,
                [(r.peak, r.stopped) for r in entry.step.runs],
                entry.step.state == State.doing,
            ),
            "sprint_branch": self.sprint_branch(entry),
            "bulk_no": bulk.bulk_no(spec),
            "blocked_by": self.blocked_by(entry),
            "blocked_why": self.blocked_why(entry),
            "folder": self._own_folder(entry),
            "own_folder": self._talk(entry) is not None,
            "folder_kept": self.kept.get((entry.project, entry.step.step)),
            "messages": [
                {k: m[k] for k in ("id", "text", "at", "reason")}
                | {"pictures": [pictures.url(p) for p in m.get("pictures", [])]}
                for m in self._waiting(entry.project, entry.step.step)
            ],
        }

    def _own_folder(self, entry: StepEntry) -> str | None:
        """The parallel sprint's folder, or the step's own (1611b), when it is on disk: a conflict
        is fixed there."""
        where = self.run_dir(entry)
        own = where and where.is_relative_to(self.folders) and where.is_dir()
        return str(where) if own else None

    def blocked_by(self, entry: StepEntry, ahead: Collection[str] = ()) -> list[str]:
        """The `needs` still open (1112), computed, never stored; none once the step has started.

        `ahead`: steps a queue runs, and merges, before this one: they count as in.
        """
        if not entry.step.needs or entry.step.state not in (State.todo, State.changes):
            return []
        steps = {e.step.step: e for e in self.index.steps if e.project == entry.project}
        sprint = self.sprint_branch(entry)
        return [
            n
            for n in entry.step.needs
            if n not in ahead and not (n in steps and self._is_in(steps[n], sprint))
        ]

    def _is_in(self, need: StepEntry, sprint: str | None) -> bool:
        """The step is approved, or done and in `sprint`: merged into it, or into an older sprint
        it starts from."""
        s = need.step
        if s.state == State.approved:
            return True
        theirs = self.sprint_branch(need)
        # Talked to again beside the step that runs: it was done.
        done = s.state == State.done or (s.state != State.todo and self._talk(need) is not None)
        if not done or sprint is None or theirs is None:
            return False
        if review.merged(need) and (theirs == sprint or not s.sprint_commit):
            return True
        if theirs != sprint:
            return self._starts_with(need, sprint)
        # Not merged when its run ended (a conflict): by hand since?
        repo = self.repo(need.project)
        ahead = git(repo, "rev-list", "--count", f"{sprint}..{self._work(need)}") if repo else ""
        return ahead == "0"

    def _work(self, entry: StepEntry) -> str | None:
        """What other steps need of it: its branch; without what a chat beside the running step
        added since (1611b), or a queue would wait for that chat."""
        own = self._talk(entry)
        return made[1] if own and (made := made_for(own)) else entry.step.branch

    def _starts_with(self, need: StepEntry, sprint: str) -> bool:
        """The work of `need`, a step of another sprint, is in `sprint`, or will be once made."""
        repo, settings = self.repo(need.project), self.index.projects[need.project]
        if not repo:
            return False
        if not git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{sprint}"):
            sprint = _stack_on(repo, settings.base, sprint, settings.parallel)
        return git(repo, "rev-list", "--count", f"{sprint}..{self._work(need)}") == "0"

    def blocked_why(self, entry: StepEntry, ahead: Collection[str] = ()) -> str | None:
        """`needs 1105 (todo)`: why the step cannot start; None when it can."""
        if not (needs := self.blocked_by(entry, ahead)):
            return None
        steps = {e.step.step: e for e in self.index.steps if e.project == entry.project}
        why = []
        for n in needs:
            if n not in steps:
                why.append(f"needs {n}, which does not exist")
            elif circle := _circle(steps, entry.step.step, n):
                why.append(
                    f"{', '.join(circle)} need each other" if len(circle) > 1 else "needs itself"
                )
            else:
                state = steps[n].step.state
                left = ", not approved"
                if (sprint := self.sprint_branch(entry)) == self.sprint_branch(steps[n]) and sprint:
                    left = f", not merged into {sprint}"
                why.append(f"needs {n} ({state}{left if state == State.done else ''})")
        return "; ".join(why) or None

    def today(self) -> dict[str, list[StepEntry]]:
        steps = self.index.steps
        ready = [
            e
            for e in steps
            if e.step.state in (State.todo, State.changes) and not self.blocked_by(e)
        ]
        ready.sort(key=lambda e: (e.step.due is None, e.step.due or "", e.project, e.step.step))
        return {
            "running": [e for e in steps if e.step.state == State.doing],
            # A `review: sprint` step waits in its sprint's review, not this queue.
            "review": [
                e for e in steps if e.step.state == State.done and not self.sprint_branch(e)
            ],
            "next": ready,
        }

    def deadlines(self, days: int, today: date | None = None) -> list[Deadline]:
        """Open deadlines up to `today + days`, overdue ones included, by date.

        A step's `due:` counts too, linked to the step, until the step is approved.
        """
        today = today or date.today()
        steps = [
            Deadline(date=e.step.due, text=e.step.title, link=f"{e.project}/{e.step.step}")
            for e in self.index.steps
            if e.step.due and e.step.state != State.approved
        ]
        end = today + timedelta(days=days)
        due = [d for d in [*self.index.deadlines, *steps] if not d.done and d.date <= end]
        return sorted(due, key=lambda d: (d.date, d.text))

    def command_model(self, entry: StepEntry) -> str | None:
        """The `model:` of the step's `.claude/commands/sprint-<id>.md`."""
        repo = self.repo(entry.project)
        return importer.model_of(repo, entry.step.step) if repo else None

    async def start(
        self, project: str, step_id: str, fresh: bool = False, in_bulk: bool = False
    ) -> Step:
        """Start a run. From `changes` it resumes the last chat; `fresh` opens a new one. A step
        whose run stopped before it was done (`gone`) goes on in its chat.

        `in_bulk`: a bulk run (803), with the bulk rules and no permission prompts.
        """
        self.asked.add((project, step_id))
        self.starting.add((project, step_id))
        try:
            await self.check_accounts()
            return await self._set_up(lambda: self._start(project, step_id, fresh, in_bulk))
        finally:
            self.starting.discard((project, step_id))

    async def _set_up(self, launch: Callable[[], Awaitable[Step]]) -> Step:
        """`launch`; when its folder needs its setup first (1202), again after that, so what
        changed meanwhile counts. The lock is free while the setup runs."""
        self.launches += 1
        try:
            while True:
                try:
                    return await launch()
                except worktree.NeedsSetup as need:
                    repo, folder = need.repo, need.folder
                if folder in self.setups:
                    raise InvalidTransition(f"{folder} is still being set up, try again after that")
                self.setups.add(folder)
                self.notifier.notify(
                    "Setting up a folder",
                    f"{folder}: {worktree.SETUP} runs, the chat opens after it",
                )
                try:
                    await worktree.setup(repo, folder)
                finally:
                    self.setups.discard(folder)
        finally:
            self.launches -= 1

    async def _start(self, project: str, step_id: str, fresh: bool, in_bulk: bool) -> Step:
        async with self.lock:
            entry = self.entry(project, step_id)
            if entry.step.by == "me":
                raise InvalidTransition(f"step {step_id}: manual step, tick its tasks")
            settings = self.index.projects[project]
            repo = self._run_repo(project)
            self._not_moving(entry)
            goes_on = gone(entry)
            if goes_on:
                new = entry.step.model_copy()
                if self.runner.running(new.runs[-1].session):  # cut off, its terminal is there
                    raise InvalidTransition(f"step {step_id}: the chat is still open")
            else:
                new = transition(entry.step, Event.start, Actor.daemon)
            # Changes requested: continue the last run's chat, the review comment is the prompt.
            changes = entry.step.state == State.changes
            if fresh and not changes:
                raise InvalidTransition(f"step {step_id}: a new chat is for a step in changes")
            if why := self.blocked_why(entry):
                raise InvalidTransition(f"step {step_id}: {why}")
            last = new.runs[-1] if (changes or goes_on) and new.runs else None
            comment = new.review.comment if changes and new.review else ""
            if goes_on:
                comment = GO_ON.format(step=step_id)
            resume = last if last and comment and not fresh else None
            if resume:
                model, session = resume.model, resume.session
            else:
                model = new.model or self.command_model(entry) or settings.model
                session = str(uuid4())
            beside = not in_bulk and self._beside_busy(entry)
            running = None if beside else self._running_in(entry)
            if reason := self.runner.refusal(
                step_id, repo, resume is None, running, self.account(entry)
            ):
                raise InvalidTransition(f"step {step_id}: {reason}")
            if not new.branch and entry.spec:
                new.branch = f"step/{entry.spec.stem}"
            note = ""
            if settings.review == "sprint":
                if (sprint := self.sprint_branch(entry)) is None:
                    raise InvalidTransition(
                        f"step {step_id}: no sprint; with review: sprint, add `sprint: <n>` to it"
                    )
                if not new.branch:
                    raise InvalidTransition(f"step {step_id}: no branch; add `branch:` to it")
                if stuck := await asyncio.to_thread(self._unmerged, entry, repo, sprint):
                    why = f" ({stuck.step.sprint_note})" if stuck.step.sprint_note else ""
                    raise InvalidTransition(
                        f"step {step_id}: step {stuck.step.step} is not merged into {sprint}"
                        f"{why}; merge it by hand or request changes on it"
                    )
                await asyncio.to_thread(
                    _branch_off, repo, settings.base, sprint, new.branch, settings.parallel
                )
                note = (
                    f"Work on branch {new.branch}, made from {sprint}: switch to it, do not "
                    f"branch from {settings.base}. "
                )
            cwd = await self._run_folder(entry, repo, new.branch, beside)
            if cwd != repo and (
                reason := self.runner.refusal(  # commands the project commits: on this branch?
                    step_id, cwd, resume is None, running, self.account(entry)
                )
            ):
                raise InvalidTransition(f"step {step_id}: {reason}")
            if own := self._own_note(entry):
                note = f"{own}\n\n"
                comment = f"{comment}\n\n{own}" if resume else comment
            started = datetime.now().replace(second=0, microsecond=0)  # the file keeps minutes
            new.runs = [*new.runs, Run(started=started, model=model, session=session)]
            before = entry.path.read_bytes()
            save_step(entry.path, new)
            old, entry.step = entry.step, new
            entry.run_gone = False
            self.halted.discard(session)
            self.limited.discard(session)
            workspace = self.index.projects[project].workspace
            if workspace is None and in_bulk and (key := self._queue_of(entry)):
                q = self.bulks[key]
                # No workspace set: the whole queue opens silently on one free workspace.
                if "workspace" not in q:
                    q["workspace"] = await asyncio.to_thread(bulk.free_workspace)
                workspace = q["workspace"]
            account = self.account(entry)
            remote = await self._remote(project, new)
            rules = self._rules(entry)
            if in_bulk:  # one argument: a second flag would replace the first
                rules = f"{bulk.rules(step_id, repo, self._beside(entry))}\n{rules}"
            try:
                if resume:
                    await self.runner.resume(
                        new,
                        session,
                        cwd,
                        comment,
                        workspace,
                        account,
                        remote,
                        rules,
                        in_bulk,
                        project,
                        self._ram(entry),
                    )
                else:
                    # The command file gets note and comment as its arguments (`ARGUMENTS: ...`).
                    changed = f"{CHANGES}{comment}" if comment else ""
                    prompt = f"/sprint-{step_id} {note}{changed}".rstrip()
                    await self.runner.start(
                        new,
                        session,
                        model,
                        cwd,
                        prompt,
                        workspace,
                        account,
                        remote,
                        rules,
                        in_bulk,
                        project,
                        self._ram(entry),
                    )
            except BaseException:
                _write_atomic(entry.path, before)  # no run started: the file says so too
                entry.step, entry.run_gone = old, goes_on
                raise
            self.working.add(session)
            self.emit({"type": "step", **self.step_json(entry)})
            return new

    def profile(self) -> str:
        """`away`: the runs may use the PC fully. `laptop`: Anis is at it, they leave him room."""
        if self.choice != "auto":
            return self.choice
        return "away" if self.gone else "laptop"

    def profile_view(self) -> dict:
        """As the screens get it: what Anis chose, the profile now, and its GB for the runs."""
        return {"choice": self.choice, "now": self.profile(), "gb": self._budget()}

    def _budget(self) -> float:
        """GB for all step runs together now. Only starts look at it: what runs goes on."""
        away = self.limits.runs_ram_gb
        return away if self.profile() == "away" else min(self.limits.laptop_ram_gb, away)

    def choose(self, choice: str, at: datetime | None = None) -> dict:
        """Set one of `CHOICES`, kept across restarts. `at`: when Anis tapped it on the phone: the
        tap can come hours later, and what he chose after it stands."""
        now = self.now().astimezone()
        at = min(at, now) if at else now
        if at < now and self.chosen and at < self.chosen:
            raise InvalidTransition(f"{self.choice.capitalize()} was chosen after this tap")
        before = self.profile_view()
        bulk.save(self.profile_path, {"choice": choice, "at": at.isoformat()})
        self.choice, self.chosen = choice, at
        self.profile_changed(before)
        return self.profile_view()

    def _seen(self, gone: bool) -> None:
        before, self.gone = self.profile_view(), gone
        try:
            self.profile_changed(before)
        except Exception:  # a screen that cannot be told must not end the watch
            log.exception("the change to %s was not told", self.profile())

    def profile_changed(self, before: dict) -> None:
        """Tell the screens, and have what waits tried at once. `before`: the `profile_view`."""
        if (view := self.profile_view()) != before:
            self.turned.set()
            self.freed.set()
            self.emit({"type": "profile", **view})

    async def profile_loop(self, stop: asyncio.Event) -> None:
        """Hear whether Anis is at the PC, and give the runs the CPU share of the profile (again
        each minute while systemd refuses), until `stop`."""
        watch = asyncio.create_task(self.idle.watch(self._seen)) if self.idle else None
        while not stop.is_set():
            self.turned.clear()
            if self.weigh and self.weighed != (profile := self.profile()):
                if await asyncio.to_thread(self.weigh, profile):
                    self.weighed = profile
            await _any_of(stop, self.turned)
        if watch:
            watch.cancel()
            await asyncio.gather(watch, return_exceptions=True)

    def _size(self, entry: StepEntry) -> float:
        """GB the step is expected to take: learned from the steps of its project and kind, else
        its `Size:` line."""
        spec = spec_text(entry)
        steps = []  # (last run, highest peak): a chat opened again for a moment is no low peak
        for e in self.index.steps:
            if e.project != entry.project:
                continue
            # A run that goes on has not had its peak yet.
            runs = e.step.runs[:-1] if e.step.state == State.doing else e.step.runs
            if runs := [run for run in runs if run.peak is not None]:
                if room.kind(spec_text(e)) == room.kind(spec):
                    steps.append((runs[-1].started, max(run.peak for run in runs)))
        return room.size(spec, [peak for _, peak in sorted(steps)])

    def _ram(self, entry: StepEntry) -> tuple[float, float]:
        """GB the kernel lets the step's run take, and all runs together. Away's number also on
        Laptop: a start then must not lower the limit of what runs already. What is learned only
        raises the run's limit: a step that takes more than those before it is not stopped."""
        size = max(self._size(entry), room.size(spec_text(entry)))
        return room.limit(size), room.together(self.limits.runs_ram_gb)

    def _needs_away(self, entry: StepEntry) -> str | None:
        return room.needs_away(self._size(entry), self._budget()) if self.ram is not None else None

    def _no_room(self, entry: StepEntry) -> str | None:
        """Why the step has to wait for RAM; None: it fits, or nobody can tell.

        No `await` in here nor between it and the start: two queues never take the same room.
        """
        if self.ram is None:
            return None
        runs, now = self._ram_now()
        if now.free is None and not self.ram_error:
            log.warning("free RAM cannot be read: steps start without waiting for room")
        self.ram_error = now.free is None
        return room.wait_for(
            self._size(entry),
            runs,
            now.free,
            self._budget(),
            self.limits.free_ram_gb,
            now.rest,
        )

    def _ram_now(self) -> tuple[list[tuple[float, float | None]], room.Ram]:
        """(GB kept for it, GB held) of each step that runs or is about to, and the PC's RAM now."""
        on = [(self._size(e), e.step.runs[-1] if self._runs_now(e) else None) for e in self._on()]
        now = self.ram([run.session for _, run in on if run]) if self.ram else room.Ram()
        runs = []
        for size, run in on:  # no run: it is about to start
            used = now.used.get(run.session) if run else None
            settled = run is not None and datetime.now() - run.started >= SETTLED
            runs.append((room.counts(size, used, settled), used))
        return runs, now

    def room_view(self) -> dict:
        """Now's line for the PC (1406): the GB the runs count as taken, the GB free (None: not
        read), what runs, and what waits with hubd's reason."""
        runs, now = self._ram_now()
        waits = {}
        for key, holder in [*self.bulks.items(), *self.day_run.get("lanes", {}).items()]:
            project = key.partition("/")[0]
            if (why := self._why(holder)) and project in self.index.projects:
                step = holder["waiting"]["step"]
                waits[project, step] = {"project": project, "step": step, "reason": why}
        return {
            "used": round(now.rest + sum(max(size, used or 0) for size, used in runs), 1),
            "free": None if now.free is None else round(now.free, 1),
            "running": [{"project": e.project, "step": e.step.step} for e in self._on()],
            "waiting": list(waits.values()),
        }

    def _why(self, holder: dict) -> str | None:
        """Why the queue's or lane's next step waits, unless it stopped."""
        return None if holder.get("stopped") else (holder.get("waiting") or {}).get("reason")

    def _on(self) -> list[StepEntry]:
        """The steps that run or are about to: they take RAM, and have their `Uses:` words."""
        return [
            e
            for e in self.index.steps
            if (e.project, e.step.step) in self.starting or self._runs_now(e)
        ]

    def _runs_now(self, entry: StepEntry) -> bool:
        """A run that takes RAM: not one whose terminal was closed and whose end never came."""
        step = entry.step
        if step.state != State.doing or step.by != "claude" or entry.run_gone or not step.runs:
            return False
        last = step.runs[-1]
        return datetime.now() - last.started < STARTING or self.runner.running(last.session)

    def _hold(self, entry: StepEntry, holder: dict) -> tuple[str, str] | None:
        """Why a step hubd starts by itself waits: for what (`folder`, `disk`, `away`, `uses` or
        `ram`), and the reason in words. None: start it.

        `holder`: its queue or lane, with `waiting` when it waited before. Anis can start a step in
        the same folder by hand meanwhile, this one too: that would refuse the start and stop the
        queue, so it waits for that as well.
        """
        step_id = entry.step.step
        waited = holder.get("waiting") or {}
        if waited and entry.step.state == State.doing and not gone(entry):
            return "folder", f"{step_id} was started by hand and is not done yet"
        if entry.step.runs and entry.step.runs[-1].session in self.moving:
            return "move", MOVES
        if waited and (busy := self._running_in(entry)):
            return "folder", f"waiting for step {busy}: it runs in the same folder"
        if why := self._disk_low(entry, waited):
            return "disk", why
        # Before the words and the turn: it cannot start all day, so it must hold nobody up.
        if why := self._needs_away(entry):
            return "away", why
        if why := self._taken(entry, waited):
            return "uses", why
        why = self._turn(entry, waited) or self._no_room(entry)
        return ("ram", why) if why else None

    def _disk_low(self, entry: StepEntry, waited: dict) -> str | None:
        """Why the disk of the step's repo has no space for it. Anis hears it once per disk, not
        again after a restart of hubd: then the step waited for it already."""
        folder = self.chat_dir(entry.project)
        if self.disk is None or folder is None or (found := self.disk(folder)) is None:
            return None  # no such folder: the start says so
        disk, free = found
        keep = self.limits.free_disk_gb
        if (why := room.no_disk(free, keep)) and disk not in self.full:
            self.full[disk] = folder
            if waited.get("for") != "disk":
                body = f"{free:.1f} GB free ({entry.project}). No step starts by itself until "
                self.notifier.notify("Disk almost full", f"{body}{keep:g} GB are free")
        return why

    def _disks(self) -> None:
        """Forget the full disks that have space again: the next time Anis is told again. 1 GB
        over the limit, or a disk just around it would tell him each time."""
        for disk, folder in list(self.full.items()):
            found = self.disk(folder) if self.disk else None
            if found is None or found[1] >= self.limits.free_disk_gb + 1:
                del self.full[disk]

    def _taken(self, entry: StepEntry, waited: dict) -> str | None:
        """Why the step cannot have its `Uses:` words now: a running step has one, or it is free
        and a step that waited longer takes it (else the queue that just had it takes it again)."""
        if not (words := _uses(entry)):
            return None
        has = {w: e.step.step for e in self._on() if e is not entry for w in _uses(e)}
        if taken := sorted(words & has.keys()):
            return f"waiting for the {taken[0]}, {has[taken[0]]} has it"
        me = (waited.get("since", LAST), entry.project, entry.step.step)
        for w, e in self._waiters("uses"):
            theirs = _uses(e)
            # Not for one that lacks another word: it cannot start, so it holds nobody up.
            if (w["since"], e.project, e.step.step) < me and not theirs & has.keys():
                if both := sorted(words & theirs):
                    return f"waiting for the {both[0]}, {e.step.step} is next"
        return None

    def _turn(self, entry: StepEntry, waited: dict) -> str | None:
        """Whom the step lets go first, room or not: the one that waited longest for RAM, once that
        is `TURN`. Else small steps take what gets free and a big one is passed over all night.

        Only a step that waits for RAM now, not for a word or its folder, so nothing goes round in
        a circle: the first in line waits for RAM alone. While no step runs, other programs hold
        that RAM, and to wait for it frees nothing: then it lets the others go.
        """
        idle = not self._on()
        long = (self.now() - TURN).isoformat(timespec="seconds")
        me = (waited.get("ram_since", LAST), entry.project, entry.step.step)
        ahead = min(
            (
                (w["ram_since"], e.project, e.step.step)
                for w, e in self._waiters("ram")
                if w.get("ram_since", LAST) <= long and not (idle and self._no_room(e))
            ),
            default=me,
        )
        if ahead >= me:
            return None
        minutes = int(TURN.total_seconds() // 60)
        return f"waiting for {ahead[1]} {ahead[2]}: it is next, after {minutes} minutes without RAM"

    def _waiters(self, what: str) -> list[tuple[dict, StepEntry]]:
        """The steps of all queues and lanes that wait for `what` and could still start, with
        their `waiting`."""
        steps = {(e.project, e.step.step): e for e in self.index.steps}
        lanes = self.day_run.get("lanes", {})
        return [
            (w, e)
            for key, holder in [*self.bulks.items(), *lanes.items()]
            if (w := holder.get("waiting")) and w.get("for") == what and not holder.get("stopped")
            if (e := steps.get((key.partition("/")[0], w["step"])))
            and e.step.state in (State.todo, State.changes)
            and not self._needs_away(e)  # Anis came back since it was looked at
        ]

    def _too_big(self, entry: StepEntry) -> str | None:
        return room.too_big(self._size(entry), self.limits.runs_ram_gb)

    def _wait(self, holder: dict, step_id: str, why: tuple[str, str]) -> bool:
        """Note in the queue or lane that its next step waits, and since when. True: it is news."""
        before = holder.get("waiting") or {}
        old = before if before.get("step") == step_id else {}
        now = self.now().isoformat(timespec="seconds")
        what, reason = why
        new = {"step": step_id, "reason": reason, "since": old.get("since", now), "for": what}
        # Its turn (`_turn`) counts from the first time it had no RAM, also when it waited for
        # something else in between: else small steps with the same word could pass it for ever.
        if ram_since := old.get("ram_since", now if what == "ram" else None):
            new["ram_since"] = ram_since
        holder["waiting"] = new
        return new != before

    def bulk_sizes(self, project: str) -> dict:
        """The size of each todo step, for the bulk window (1406). `note`: what Anis should know
        before he starts, by the profile now; "" nothing."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")
        budget, out = self._budget(), {}
        for e in self.index.steps:
            if e.project != project or e.step.state != State.todo:
                continue
            gb = self._size(e)
            note = ""
            if room.too_big(gb, self.limits.runs_ram_gb):
                note = "never starts by itself"
            elif gb > budget:
                note = "waits for Away"
            elif gb + room.SIZES["small"] > budget:
                note = "runs alone"
            out[e.step.step] = {"size": room.fitting(gb), "gb": gb, "note": note}
        return out

    def bulk_status(self, project: str) -> dict:
        """The project's bulk queue, the step running from it, the one that waits for room, and
        why the last one stopped; `parallel`: the same of each parallel sprint's own queue, by its
        number."""
        if project not in self.index.projects:
            raise NotFound(f"no project {project}")

        def view(q: dict) -> dict:
            return {
                "queue": q.get("queue", []),
                "running": q.get("running"),
                "sprint": q.get("sprint"),
                "stopped": q.get("stopped"),
                "waiting": q.get("waiting"),  # `_wait`: the first of `queue`
            }

        own = {k.partition("/")[2]: view(self.bulks[k]) for k in self._queues(project)}
        return view(self.bulks.get(project, {})) | {"parallel": {n: q for n, q in own.items() if n}}

    def last_bulks(self, project: str) -> list[dict]:
        """The last bulk run of each sprint (`bulk.last_run`), by sprint."""
        found: dict[str, dict] = {}
        for run in (r for k in self._queues(project) for r in bulk.past(self.bulks[k]).values()):
            n = str(run["sprint"])  # in two queues when `parallel` was changed: the newer run
            if n not in found or found[n]["at"] <= run["at"]:
                found[n] = run
        return sorted(found.values(), key=lambda run: run["sprint"])

    def _queues(self, project: str) -> list[str]:
        """The keys in `bulks` of the project's queues: its normal one, its parallel sprints'."""
        return [k for k in self.bulks if k.partition("/")[0] == project]

    def _queue_of(self, entry: StepEntry) -> str | None:
        """The key of the queue whose run this step is; None: not a bulk run."""
        found = (
            k
            for k in self._queues(entry.project)
            if self.bulks[k].get("running") == entry.step.step
        )
        return next(found, None)

    def bulk_why_not(self, project: str, sprint: int | None) -> str | None:
        """Why no bulk run of `sprint` can start now; None: it can."""
        settings = self.index.projects[project]
        if settings.review != "sprint":
            return "bulk needs review: sprint"
        key = f"{project}/{sprint}" if sprint in settings.parallel else project
        for k in self._queues(project):
            q = self.bulks[k]  # one of the same sprint: `parallel` was changed while it went
            if (k != key and q.get("sprint") != sprint) or not (q.get("running") or q.get("queue")):
                continue
            if k == key and q.get("sprint") == sprint and q.get("stopped"):
                continue  # its last step finishes: more can go behind it again
            return f"{k} has a bulk run going; empty its queue first"
        return None

    async def bulk(
        self,
        project: str,
        count: int | None = None,
        sprint: int | None = None,
        steps: Collection[str] | None = None,
    ) -> dict:
        """Queue the next `count` todo steps of `sprint`; start the first. Default: the lowest
        sprint that is not parallel. A parallel one gets its own queue, beside the normal one.

        A `Bulk: no` step, a `by: me` one or one that waits on a step outside the queue ends the
        list before it: later steps may need it.

        `steps`: these of `sprint`, all or none of them. One that has changes asked for, or that
        stopped, goes on in its chat.
        """
        async with self.lock:
            if (settings := self.index.projects.get(project)) is None:
                raise NotFound(f"no project {project}")
            if why := self.bulk_why_not(project, sprint):
                raise InvalidTransition(why)
            key = f"{project}/{sprint}" if sprint in settings.parallel else project
            repo = self._run_repo(project)
            todo = [
                e
                for e in self.index.steps
                if e.project == project and e.step.state == State.todo and e.step.sprint
            ]
            if steps is not None:
                todo = self._ticked(project, sprint, steps)
                count = None
            elif not todo:
                raise InvalidTransition(f"{project}: no todo step in a sprint")
            if sprint is None:
                normal = {e.step.sprint for e in todo} - set(settings.parallel)
                if not normal:
                    raise InvalidTransition(f"{project}: only parallel sprints have todo steps")
                sprint = min(normal)
            elif not any(e.step.sprint == sprint for e in todo):
                raise InvalidTransition(f"{project}: sprint {sprint} has no todo step")
            todo.sort(key=lambda e: bulk.id_order(e.step.step))
            old = self.bulks.get(key, {})
            queued, ended = self._bulk_list(
                [e for e in todo if e.step.sprint == sprint][:count], old.get("running")
            )
            if steps is not None and ended:
                raise InvalidTransition(f"step {ended['step']}: {ended['reason']}")
            if queued and old.get("running"):  # stopped, and its step still finishes
                old["queue"] = queued
                del old["stopped"], old["left"]
                self._bulk_changed(key)
                return {"queued": queued, "ended_by": ended, "sprint": sprint}
            if steps is not None:  # else the queue would stop at its first step
                first, account = todo[0], self.account(todo[0])
                new_chat, busy = first.step.state == State.todo, self._running_in(first)
                if why := self.runner.refusal(first.step.step, repo, new_chat, busy, account):
                    raise InvalidTransition(f"step {first.step.step}: {why}")
            if queued:
                await asyncio.to_thread(bulk.prepare, repo)
                self.bulks[key] = {
                    "sprint": sprint,
                    "queue": list(queued),
                    "done": 0,
                    "past": bulk.past(old),
                }
        if queued:
            await self._bulk_next(key)
            if stopped := self.bulks[key].get("stopped"):
                raise InvalidTransition(stopped["reason"])
        return {"queued": queued, "ended_by": ended, "sprint": sprint}

    def _ticked(self, project: str, sprint: int | None, steps: Collection[str]) -> list[StepEntry]:
        """The steps Anis ticked for a bulk run of `sprint`; each has to be one that can start."""
        found = [self.entry(project, s) for s in steps]
        for e in found:
            if e.step.sprint != sprint:
                raise InvalidTransition(f"step {e.step.step} is not in sprint {sprint}")
            if e.step.state not in (State.todo, State.changes) and not gone(e):
                raise InvalidTransition(f"step {e.step.step} cannot start, it is {e.step.state}")
        return found

    def _bulk_list(
        self, entries: list[StepEntry], running: str | None = None
    ) -> tuple[list[str], dict | None]:
        """The steps a bulk queue takes, in order, and the step that ended the list before it, with
        its reason (`Bulk: no`, `by: me`, or a need not in the queue before it): later steps may
        need it. `running`: the queue's step that runs already."""
        queued: list[str] = []
        for e in entries:
            why = "by: me, Anis ticks it" if e.step.by == "me" else bulk.bulk_no(spec_text(e))
            if why := why or self.blocked_why(e, [*queued, running or ""]):
                return queued, {"step": e.step.step, "reason": why}
            queued.append(e.step.step)
        return queued, None

    async def bulk_cancel(self, project: str, sprint: int | None = None) -> dict:
        """Empty the bulk queue; the step running goes on. None running: forget the stop.
        `sprint`: the queue of that sprint, parallel or not; default the project's normal one."""
        key = project
        if sprint is not None and (own := f"{project}/{sprint}") in self.bulks:
            key = own
        q = self.bulks.get(key)
        if q and sprint in (None, q.get("sprint")):
            q["queue"] = []
            q.pop("retry_at", None)
            if not q.get("running"):
                q.pop("stopped", None)
                q.pop("left", None)
            self._bulk_changed(key)
        return self.bulk_status(project)

    def bulk_going(self, project: str, sprint: int, step_too: bool = True) -> str | None:
        """The key of the sprint's queue that has something left to do. Not `step_too`: the step
        that runs now does not count."""
        for key in self._queues(project):
            q = self.bulks[key]
            going = q.get("queue") or q.get("retry_at") or (step_too and q.get("running"))
            if q.get("sprint") == sprint and going:
                return key
        return None

    async def bulk_stop(self, project: str, sprint: int, now: bool = False) -> dict:
        """Anis stops the bulk run of `sprint`. The step that runs finishes; `now`: it stops too.
        The steps that did not start are kept (`left`), `bulk` can start them again."""
        async with self.lock:
            if (key := self.bulk_going(project, sprint)) is None:
                raise InvalidTransition(f"{project}: sprint {sprint} has no bulk run going")
            q = self.bulks[key]
            step_id, left = q.get("running"), q["queue"]
            if step_id and not left and not now:
                raise InvalidTransition(f"step {step_id} is the last one of the run, it finishes")
            q.pop("retry_at", None)
            if left:
                q.update(queue=[], left=left, stopped={"step": left[0], "reason": BY_YOU})
            self._bulk_changed(key)
        if now and step_id:
            try:
                await self.stop(project, step_id)
            except InvalidTransition:  # it just ended by itself: nothing runs, as he wants it
                entry = self.entry(project, step_id)
                if entry.step.state == State.doing and not entry.run_gone:
                    raise
        return self.bulk_status(project)

    async def _bulk_next(self, key: str) -> None:
        """Start the next step of the queue `key`; none left: the bulk run is done."""
        q, project = self.bulks[key], key.partition("/")[0]
        if q.get("stopped"):  # Anis did, and its last step has finished now
            q["running"] = None
            self._bulk_changed(key)
            return
        known = {e.step.step: e for e in self.index.steps if e.project == project}
        while q.get("waiting") and q["queue"] and (e := known.get(q["queue"][0])):
            if e.step.state not in (State.done, State.approved):
                break
            q["ran"] = [*q.get("ran", []), q["queue"].pop(0)]  # Anis did it while it waited
            q["done"] += 1
        if not q["queue"]:
            q["running"] = None
            self._bulk_changed(key)
            if q.get("day"):
                return  # a lane at its goal: the day tells Anis once every lane is done
            skipped = q.get("skipped")
            left = f", skipped {', '.join(skipped)} (cut off twice)" if skipped else ""
            self.notifier.notify(
                "Bulk done",
                f"Bulk done: {q['done']} steps of {project}, review sprint {q['sprint']}{left}",
            )
            return
        if not self._shift_open(q.get("day")):
            q["running"] = None  # the lane waits: `check_bulk` starts it when a shift opens
            q.pop("waiting", None)
            self._bulk_changed(key)
            return
        entry = known.get(q["queue"][0])  # None: removed, its start says so
        never = self._too_big(entry) if entry else None
        if entry and not never and (why := self._hold(entry, q)):
            if self._wait(q, entry.step.step, why):  # `check_bulk` tries again
                q["running"] = None
                self._bulk_changed(key)
            return
        step_id = q["queue"].pop(0)
        q["running"], q["started"] = step_id, self.now().isoformat(timespec="seconds")
        q["ran"] = [*(s for s in q.get("ran", []) if s != step_id), step_id]
        self._bulk_changed(key)
        try:
            if never:
                raise InvalidTransition(never)
            await self.start(project, step_id, in_bulk=True)
        except (InvalidTransition, NotFound) as exc:
            self._bulk_stop(key, step_id, getattr(exc, "reason", str(exc)))
        except Exception as exc:  # an odd file, git: only this queue stops, and Anis hears why
            log.exception("bulk start of %s %s", project, step_id)
            self._bulk_stop(key, step_id, f"hubd failed: {exc!r}")
        except asyncio.CancelledError:  # hubd stops during a setup: its next start goes on here
            q["queue"].insert(0, step_id)
            q.update(running=None, retry_at=self.now().isoformat(timespec="seconds"))
            self._bulk_changed(key)
            raise

    async def check_bulk(self, now: datetime | None = None) -> None:
        """A bulk run going for over `CAP_HOURS` ends and stops its queue; its window stays. A step
        that waits for room starts if it fits now."""
        now = now or self.now()
        cap = timedelta(hours=bulk.CAP_HOURS)
        self._disks()
        await self._measure_runs()
        # shortcut: one queue after the other; a start whose folder needs its setup first (it waited
        # for room, or hubd stopped during one) holds the others up to 10 minutes. A task per queue
        # if that hurts.
        for key, q in list(self.bulks.items()):
            project = key.partition("/")[0]
            if project not in self.index.projects:
                continue  # removed while its queue ran: nothing of it can start or end
            if self.bulks.get(key) is not q:
                continue  # approved or replaced while an earlier queue was waited for
            if (at := q.get("retry_at")) and now >= datetime.fromisoformat(at):
                del q["retry_at"]
                await self._bulk_next(key)
            elif q.get("waiting"):
                await self._bulk_next(key)
            await self._wait_over(key, now)
            step_id = q.get("running")
            if not step_id or now - datetime.fromisoformat(q["started"]) < cap:
                continue
            async with self.lock:
                with suppress(NotFound):
                    if (entry := self.entry(project, step_id)).step.state == State.doing:
                        await self._end_run(entry)
            self._bulk_stop(key, step_id, f"over {bulk.CAP_HOURS} h")
        for project in list(self.day_run.get("lanes", {})):
            if project in self.index.projects:
                await self._lane_go(project)  # a lane that waited for its shift

    async def _measure_runs(self) -> None:
        """Keep the RAM peak of every step that runs: the kernel forgets it with the run."""
        if self.ram is None:
            return
        async with self.lock:
            on = [e for e in self.index.steps if e.step.state == State.doing and e.step.runs]
            now = self.ram([e.step.runs[-1].session for e in on])
            for entry in on:
                if (new := self._measured(entry, entry.step, now)) is entry.step:
                    continue
                try:
                    save_step(entry.path, new)
                except OSError as exc:
                    log.warning("%s: its RAM peak is not saved: %s", entry.path, exc)
                    continue
                entry.step = new
                self.emit({"type": "step", **self.step_json(entry)})

    def _measured(self, entry: StepEntry, step: Step, now: room.Ram | None = None) -> Step:
        """`step` with what the kernel says of its last run; `step` itself when nothing is new.
        Tells Anis the first time a program of the run was stopped."""
        if self.ram is None or not step.runs:
            return step
        last = step.runs[-1]
        now = now or self.ram([last.session])
        seen: dict[str, float] = {}
        if (peak := now.peak.get(last.session)) is not None and peak > (last.peak or 0):
            seen["peak"] = peak
        if (at := now.stopped.get(last.session)) is not None and last.stopped is None:
            seen["stopped"] = at
            why = room.stopped_line(step.step, at)
            self.notifier.notify(f"RAM limit: {entry.project}", why)
        if not seen:
            return step
        return step.model_copy(update={"runs": [*step.runs[:-1], last.model_copy(update=seen)]})

    async def bulk_loop(self, stop: asyncio.Event) -> None:
        """`check_bulk` every minute, and at once when a run ended or the profile changed, until
        `stop`."""
        while not stop.is_set():
            self.freed.clear()
            try:
                await self.check_bulk()
            except Exception:  # the next look may go well: a night of queues hangs on this loop
                log.exception("the bulk queues were not looked at")
            await self.tidy()
            await _any_of(stop, self.freed)

    def _bulk_stop(self, key: str, step_id: str, reason: str, tell: bool = True) -> None:
        """Empty the queue `key`, keep the reason, tell Anis. The project's others go on."""
        q, project = self.bulks[key], key.partition("/")[0]
        q["left"] = q["queue"] or q.get("left", [])  # the phone shows what did not run
        q.update(queue=[], running=None, stopped={"step": step_id, "reason": reason})
        self._bulk_changed(key)
        if tell:
            self.notifier.notify(f"Bulk stopped: {project}", f"Bulk stopped at {step_id}: {reason}")

    def _bulk_skip(self, key: str, entry: StepEntry, why: str) -> None:
        """A bulk run cut off by an API error: the step goes back to todo and last in the queue (but
        before the steps that need it), once; cut off again it stays as it is.
        The queue goes on after `RETRY_MINUTES`."""
        q, step_id = self.bulks[key], entry.step.step
        tries = q.setdefault("tries", {})
        tries[step_id] = tries.get(step_id, 0) + 1
        if tries[step_id] == 1:
            new = transition(entry.step, Event.reset, Actor.me)
            save_step(entry.path, new)
            entry.step, entry.run_gone = new, False
            behind = {
                e.step.step
                for e in self.index.steps
                if e.project == entry.project and step_id in e.step.needs
            }
            at = next((i for i, s in enumerate(q["queue"]) if s in behind), len(q["queue"]))
            q["queue"].insert(at, step_id)
            self.rebuild(entry.project)
        else:
            q.setdefault("skipped", []).append(step_id)
        wait = timedelta(minutes=bulk.RETRY_MINUTES)
        q.update(running=None, retry_at=(datetime.now() + wait).isoformat(timespec="seconds"))
        self._bulk_changed(key)
        self.notifier.notify(f"Bulk: {step_id} cut off", f"{entry.project} {step_id}: {why}")

    def _bulk_changed(self, key: str) -> None:
        """Save, and tell clients: the whole status, so a page that knows one queue per project
        still shows the normal one; `changed` is the sprint whose queue it is about."""
        if self.bulks[key].get("running") or not self.bulks[key].get("queue"):
            self.bulks[key].pop("waiting", None)  # started, stopped or emptied
        bulk.save(self.bulk_path, self.bulks)
        q, project = self.bulks[key], key.partition("/")[0]
        event = {"type": "bulk", "project": project, "changed": q.get("sprint")}
        self.emit(event | self.bulk_status(project))
        if q.get("day"):
            self._day_check()

    def _unmerged(self, entry: StepEntry, repo: Path, sprint: str) -> StepEntry | None:
        """A `done` step of the same sprint with commits `sprint` lacks (a conflict, say)."""
        return next(
            (
                e
                for e in self.index.steps
                if e.project == entry.project
                and e.step.sprint == entry.step.sprint
                and e.step.state == State.done
                and e.step.branch
                and git(repo, "rev-list", "--count", f"{sprint}..{self._work(e)}") not in ("", "0")
            ),
            None,
        )

    async def _remote(self, project: str, step: Step) -> str | None:
        """The phone name of a run, None when Remote Control is off or this `claude` lacks it."""
        if remote_control(self.index.projects[project], step) != "on":
            return None
        if await asyncio.to_thread(self.runner.has_remote_control):
            self.rc_warned = False
            return f"{project} {step.step}"
        if not self.rc_warned:  # once, until the flag is back: never fail the run
            self.rc_warned = True
            self.notifier.notify(
                "Remote Control off",
                f"{project} {step.step}: this claude has no --remote-control, update it",
            )
        return None

    def _run_repo(self, project: str) -> Path:
        repo = self.chat_dir(project)
        if repo is None:
            raise InvalidTransition(f"project {project}: no repo to run in")
        if not repo.is_dir():
            raise InvalidTransition(f"project {project}: the repo {repo} does not exist")
        return repo

    def run_dir(self, entry: StepEntry) -> Path | None:
        """The folder the step runs in: its own while that is there (1611b), its sprint's (1201),
        else the project's; may not exist.

        Git reads and merges stay on `repo`, except a merge into the branch open in this folder.
        """
        return self._talk(entry) or self._first_dir(entry)

    def _first_dir(self, entry: StepEntry) -> Path | None:
        """`run_dir` of a step without a folder of its own."""
        settings, sprint = self.index.projects.get(entry.project), entry.step.sprint
        if settings and sprint in settings.parallel:
            return worktree.path(self.folders, entry.project, sprint)
        return self.chat_dir(entry.project)

    def _talk_path(self, entry: StepEntry) -> Path:
        return worktree.step_path(self.folders, entry.project, entry.step.step)

    def _talk(self, entry: StepEntry) -> Path | None:
        """The folder of a finished step's own chat (1611b): on disk from the moment it was needed
        until `tidy` removes it, so a restart of hubd knows it too."""
        return own if (own := self._talk_path(entry)).is_dir() else None

    def _beside_busy(self, entry: StepEntry) -> bool:
        """A finished step whose folder another step or a bulk run holds: its chat gets a folder of
        its own. Not without a branch: there is nothing to open there."""
        repo, branch = self.repo(entry.project), entry.step.branch
        return bool(
            entry.step.state in (State.done, State.changes)
            and repo
            and branch
            and self._busy(entry)
            and git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
        )

    def _own_note(self, entry: StepEntry) -> str:
        """What Claude has to know in the step's own folder; "" when it has none."""
        if not (own := self._talk(entry)):
            return ""
        before = self._first_dir(entry)
        return OWN_FOLDER.format(own=own, before=before, branch=entry.step.branch)

    async def _run_folder(
        self, entry: StepEntry, repo: Path, branch: str | None, beside: bool = False
    ) -> Path:
        """`run_dir`, made when it is a parallel sprint's and not there yet. `beside`: the step's
        own, made too.

        Raises `NeedsSetup` until the project's `sprint/setup.sh` has run in it.
        """
        own = beside or self._talk(entry) is not None
        where = self._talk_path(entry) if own else self.run_dir(entry)
        if where is None or where == repo:
            return repo
        if not branch:
            raise InvalidTransition(f"step {entry.step.step}: no branch; add `branch:` to it")
        if own:
            await asyncio.to_thread(worktree.make_own, repo, where, entry.step.step, branch)
        else:
            await asyncio.to_thread(worktree.make, repo, where, branch)
        if where in self.setups or await asyncio.to_thread(worktree.needs_setup, repo, where):
            raise worktree.NeedsSetup(repo, where)
        return where

    def _tree(self, entry: StepEntry) -> Path | None:
        """`run_dir` when it is on disk, else the repo: the step's branch may be open in it."""
        where = self.run_dir(entry)
        return where if where and where.is_dir() else self.repo(entry.project)

    def _running_in(self, entry: StepEntry) -> str | None:
        """Another `by: claude` step `doing` in the folder this one runs in, if any.

        A project with no repo has no branches to switch: its steps may run side by side.
        """
        return next((e.step.step for e in self.doing_in(entry) if e is not entry), None)

    def doing_in(self, entry: StepEntry) -> list[StepEntry]:
        """The `by: claude` steps that run in this step's folder, or stopped there: they hold it."""
        where = self.run_dir(entry) if self.repo(entry.project) else None
        if where is None:
            return []
        return [
            e
            for e in self.index.steps
            if e.step.state == State.doing and e.step.by == "claude" and self.run_dir(e) == where
        ]

    def _beside(self, entry: StepEntry) -> bool:
        """Another sprint of this repo runs in another folder, or its bulk queue goes on."""
        repo, where, mine = self.repo(entry.project), self.run_dir(entry), self._queue_of(entry)
        return any(
            e.step.state == State.doing
            and e.step.by == "claude"
            and self.repo(e.project) == repo
            and self.run_dir(e) != where
            for e in self.index.steps
        ) or any(
            k != mine and (self.bulks[k].get("running") or self.bulks[k].get("queue"))
            for k in self._queues(entry.project)
        )

    async def reopen(self, project: str, step_id: str) -> Step:
        """Open the last run's chat again after its terminal closed: `done` -> `doing`.

        A `doing` step whose run is gone reopens too and stays `doing`. Each open is its own run
        line with the same session, so `run_ended` and `finish` match it and its minutes count.
        """
        return await self._set_up(lambda: self._reopen(project, step_id))

    def _to_look_at(self) -> list[tuple[StepEntry, str | None]]:
        """The steps whose account matters now, each with its chat: those that run first, then what
        a queue or a lane starts next, and what was asked to start."""
        runs = [
            (e, e.step.runs[-1].session)
            for e in self.index.steps
            if e.step.state == State.doing
            and e.step.by == "claude"
            and e.step.runs
            and not e.run_gone
        ]
        due = [
            (k.partition("/")[0], s) for k, q in self.bulks.items() for s in q.get("queue", [])[:1]
        ]
        due += [(p, x["next"]) for p, x in self.day_run.get("lanes", {}).items() if x.get("next")]
        ready = [
            e
            for e in self.index.steps
            if (e.project, e.step.step) in {*due, *self.asked}
            and (e.step.state in (State.todo, State.changes) or gone(e))
        ]
        return runs + [(e, None) for e in ready]

    async def check_accounts(self) -> None:
        """Look at the Claude account of each step that runs or is next; Now changes with it."""
        found = {}
        for entry, chat in self._to_look_at():
            where, settings = self._tree(entry), self.index.projects.get(entry.project)
            if settings and where and where.is_dir():
                account = self.account(entry)
                look = (self.runner.missing, where, account, chat)
                try:
                    lacks = await asyncio.to_thread(*look)
                except Exception as exc:  # an odd file of Claude never stops hubd, or a start
                    if repr(exc) != self.account_error:
                        log.exception("the account %s was not looked at", account)
                    self.account_error = repr(exc)
                    continue
                if lacks:
                    found[entry.project, entry.step.step] = lacks
        self.asked &= found.keys()  # a start with nothing missing needs no second look
        if found != self.lacks:
            self.lacks = found
            self._now_changed()

    async def account_loop(self, stop: asyncio.Event) -> None:
        """Anis logs in or trusts a folder outside hubd: look again and again, until `stop`."""
        while not stop.is_set():
            await self.check_accounts()
            await self.check_logins()
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), ACCOUNT_EVERY)

    async def check_logins(self) -> None:
        """Look which accounts are logged in. A new login's usage is read now, and the pages hear
        of each change."""
        changed = False
        for name in session.homes():
            try:
                look = (self.runner.missing, self.home, name, None)
                known = "login" not in await asyncio.to_thread(*look)
            except Exception as exc:  # as in `check_accounts`
                if repr(exc) != self.account_error:
                    log.exception("the account %s was not looked at", name)
                self.account_error = repr(exc)
                continue
            self.logins[name] = self.clock(), known
            if self.signed.get(name) != known:
                self.signed[name], changed = known, True
                if known:
                    self.ran_out(name)
        if changed:
            self.usage_changed()

    def usage_changed(self) -> None:
        self.emit({"type": "usage", "accounts": self.usage_view()})

    def _in_use(self) -> set[str]:
        """`claude`, which chats without a project use, and those of the projects, of the steps
        that are not approved, and of the chats."""
        used = {s.account for s in self.index.projects.values() if not s.archived}
        used |= {e.step.account for e in self.index.steps if e.step.state != State.approved}
        used |= self.chat_accounts()
        return {"claude"} | used

    def account(self, entry: StepEntry) -> str:
        """The Claude login of the step's runs: that of its chat when it was moved (1706)."""
        return entry.step.account or self.index.projects[entry.project].account

    def usage_view(self) -> list[dict]:
        """Every account, `claude` first. It goes to the phone too: never the mail address."""
        used, shown = self._in_use(), self.limits.accounts
        return [
            {
                **self._usage_of(name),
                "title": shown[name].title if name in shown else None,
                "color": shown[name].color if name in shown else None,
                "login": self._logged_in(name),
                "used": name in used,
            }
            for name in session.homes()
        ]

    async def read_usage(self) -> None:
        """Ask for the limits of each account that is due, one after the other."""
        self.short.clear()
        for name in session.homes():
            await self.read_limits(name)

    async def read_limits(self, name: str, now: bool = False) -> None:
        """Ask for the limits of this account, if it is due, or `now`."""
        account, at = self.usage.setdefault(name, usage.Account()), self.now().astimezone()
        if self.limits_of is None or not (now or account.due(at)):
            return
        if not self._logged_in(name):  # Claude has no number of it, and would make its folder
            if account.why != usage.NO_LOGIN:
                account.why = usage.NO_LOGIN
                self.usage_changed()
            return
        try:
            account.limits, account.why = await self.limits_of(name), None
            account.at = self.now().astimezone()
        except usage.Unknown as exc:
            account.why = str(exc)
        account.looked = at
        self.usage_changed()

    def cannot_take(self, account: str, folder: Path) -> str | None:
        """Why no chat can go on in this account now: no login, or a limit is full."""
        if login := self.runner.missing(folder, account, None).get("login"):
            return login
        view = self._usage_of(account)
        for key, what in (("five_hour", "5 hour"), ("week", "weekly")):
            if (limit := view[key]) and limit["level"] == "full":
                at = limit["resets_at"]
                until = f" until {datetime.fromisoformat(at):%a %H:%M}" if at else ""
                return f"{account} is full: its {what} limit is used up{until}"
        return None

    def ran_out(self, account: str) -> None:
        """Its numbers are old: Claude says it is full, or Anis just logged in. `usage_loop` looks
        now."""
        self.usage.setdefault(account, usage.Account()).looked = None
        self.short.set()

    def when_full(self, account: str, said: bool = False) -> dict | None:
        """When the account is full, or Claude `said` so in its last answer: which others can go on
        with it, those with the most room first and those hubd knows no number of last."""
        view = self._usage_of(account)
        if not said and all(x["level"] != "full" for x in _limits(view)):
            return None
        room = {}
        for other in session.homes():
            limits = _limits(self._usage_of(other))
            full = any(x["level"] == "full" for x in limits)
            if other != account and not full and self._logged_in(other):
                room[other] = max((x["percent"] for x in limits), default=101)
        return {"account": account, "go_on": sorted(room, key=room.get)}

    def step_full(self, entry: StepEntry) -> dict | None:
        """`when_full` of the step's chat, while it can go on."""
        if _no_chat(entry.step):
            return None
        said = entry.step.runs[-1].session in self.limited
        return self.when_full(self.account(entry), said)

    def _logged_in(self, account: str) -> bool:
        """Read from Claude's files, at most every `ACCOUNT_EVERY`: each step on a list asks."""
        at, known = self.logins.get(account, (-ACCOUNT_EVERY, False))
        if self.clock() - at >= ACCOUNT_EVERY:
            known = "login" not in self.runner.missing(self.home, account, None)
            self.logins[account] = self.clock(), known
        return known

    def _usage_of(self, account: str) -> dict:
        known = self.usage.get(account, usage.Account())
        return known.view(account, self.now().astimezone())

    async def usage_loop(self, stop: asyncio.Event) -> None:
        async def look() -> None:
            while True:
                await self.read_usage()
                with suppress(TimeoutError):
                    await asyncio.wait_for(self.short.wait(), MINUTE)

        if self.limits_of:
            looks = asyncio.create_task(look())
            await stop.wait()
            looks.cancel()  # also in the middle of a look: hubd ends at once
            await asyncio.gather(looks, return_exceptions=True)

    async def _reopen(self, project: str, step_id: str, give: bool = False) -> Step:
        """`give`: with the messages that wait as the prompt (1214); none can go: nothing opens."""
        async with self.lock:
            entry = self.entry(project, step_id)
            given = self._to_give(entry) if give else []
            if give and not given:
                return entry.step
            if entry.step.by == "me":
                raise InvalidTransition(f"step {step_id}: manual step, tick its tasks")
            if not entry.step.runs:
                raise InvalidTransition(f"step {step_id}: no run yet, nothing to reopen")
            self._not_moving(entry)
            last = entry.step.runs[-1]
            if self.runner.running(last.session):
                raise InvalidTransition(f"step {step_id}: the chat is still open")
            goes_on = gone(entry)
            new = entry.step.model_copy() if goes_on else self._again(entry, bool(given))
            repo = self._run_repo(project)
            beside = self._beside_busy(entry)
            running = None if beside else self._running_in(entry)
            if reason := self.runner.refusal(step_id, repo, False, running, self.account(entry)):
                raise InvalidTransition(f"step {step_id}: {reason}")
            cwd = await self._run_folder(entry, repo, new.branch, beside)
            started = datetime.now().replace(second=0, microsecond=0)
            new.runs = [*new.runs, Run(started=started, model=last.model, session=last.session)]
            before = entry.path.read_bytes()
            save_step(entry.path, new)
            prompt = self._message_text(entry, given) if given else ""
            reply = not goes_on or self._is_reply(entry)  # else an unfinished run goes on
            old, entry.step = entry.step, new
            entry.run_gone = False
            self.halted.discard(last.session)
            self.limited.discard(last.session)
            self._mark(given, "sending", entry, reply)
            try:
                await self.runner.resume(
                    new,
                    last.session,
                    cwd,
                    prompt,
                    self.index.projects[project].workspace,
                    self.account(entry),
                    await self._remote(project, new),
                    self._rules(entry),
                    False,  # Anis is there, or wrote from the phone: not a bulk run
                    project,
                    self._ram(entry),
                )
            except BaseException:
                _write_atomic(entry.path, before)  # no terminal: the file says so too
                entry.step, entry.run_gone = old, goes_on
                self._mark(given, "waiting", entry)
                raise
            self._mark(given, "got", entry, reply)
            (self.working.add if prompt else self.working.discard)(last.session)
            self.emit({"type": "step", **self.step_json(entry)})
            if not give:  # Anis is not at the laptop
                self.look(project)
            return new

    def _not_moving(self, entry: StepEntry) -> None:
        if entry.step.runs and entry.step.runs[-1].session in self.moving:
            raise InvalidTransition(f"step {entry.step.step}: {MOVES}, try again after that")

    def move_of(self, chat: str | None = None, project: str = "", step: str = "") -> dict | None:
        """The move of a chat or a step that goes on, or was refused a moment ago."""
        mine = [
            m
            for m in self.moves.values()
            if (
                chat in (m["chat"], m["new"])
                if chat
                else (m["project"], m["step"]) == (project, step)
            )
        ]
        if not mine or (last := mine[-1])["state"] == "done":
            return None
        if last["state"] == "refused" and (
            self.now() - datetime.fromisoformat(last["ended"]) > REFUSED
        ):
            return None
        return {k: last[k] for k in ("to", "state", "reason")}

    def _rules(self, entry: StepEntry) -> str:
        """What every run is told: its report, the files for Anis, and what a message is."""
        rules = [step_report.rules(self._report_dir(entry), entry.step.step)]
        if self.index.projects[entry.project].type != "internship":  # its files stay here
            rules.append(files.rules(files.of_step(self.vault, entry.project, entry.step.step)))
        if own := self._own_note(entry):
            rules.append(own)
        return "\n".join([*rules, messages.RULES])

    def step_files(self, project: str, step_id: str) -> Path:
        self.entry(project, step_id)
        return files.of_step(self.vault, project, step_id)

    def _again(self, entry: StepEntry, message: bool) -> Step:
        """The step `doing` again in its last chat. A message (1214) opens one in `changes` too."""
        changes = message and entry.step.state == State.changes
        return transition(entry.step, Event.start if changes else Event.reopen, Actor.daemon)

    async def message(
        self,
        project: str,
        step_id: str,
        text: str,
        message_id: str | None = None,
        written: datetime | None = None,
        images: Collection[str] = (),
    ) -> dict:
        """Anis writes to the step's chat: kept until Claude got it (`deliver`, `hook_messages`).
        `message_id`: the phone's tap; the same one twice is one message. `written`: when, if not
        now. `images`: the paths of its pictures (1513)."""
        entry = self.entry(project, step_id)
        message_id = message_id or uuid4().hex
        if known := self.messages.get(message_id):
            return known
        if why := _no_chat(entry.step):
            raise InvalidTransition(f"step {step_id}: {why}")
        if not (text := text.strip()) and not images:
            raise InvalidTransition(f"step {step_id}: write something first")
        if len(text) > messages.LONGEST:
            raise InvalidTransition(f"a message can have {messages.LONGEST} characters at most")
        old = self.now() - timedelta(days=messages.KEEP_DAYS)
        for k, m in list(self.messages.items()):
            if m["state"] in ("got", "refused") and datetime.fromisoformat(m["ended"]) < old:
                del self.messages[k]
        self.messages[message_id] = message = {
            "id": message_id,
            "project": project,
            "step": step_id,
            "text": text,
            "pictures": [*images],
            "at": (written or self.now()).isoformat(timespec="seconds"),
            "state": "waiting",  # then `sending` (a chat is resumed with it), `got` or `refused`
            "reason": None,  # what it waits for, or why not
            "session": None,  # the chat that got it, and when
            "ended": None,
            "reply": None,  # how many runs the step had, when this message opened it again
        }
        self._messages_changed(entry)
        return message

    def _messages_changed(self, entry: StepEntry | None) -> None:
        bulk.save(self.messages_path, self.messages)
        if entry:
            self.emit({"type": "step", **self.step_json(entry)})

    def _waiting(self, project: str, step_id: str) -> list[dict]:
        """The step's messages Claude has not got, oldest first: Syncthing can swap two."""
        found = [
            m
            for m in self.messages.values()
            if m["state"] == "waiting" and (m["project"], m["step"]) == (project, step_id)
        ]
        return sorted(found, key=lambda m: m["at"])

    def _message_waits(self, entry: StepEntry) -> str | None:
        """What the step's messages wait for; None: they can go to its chat now."""
        step = entry.step
        if step.state == State.todo or not step.runs:
            return "the step has no chat now: its next one gets it"
        if step.runs[-1].session in self.moving:
            return MOVES
        if step.state != State.doing or entry.run_gone:
            if busy := self._busy(entry):
                if not self._beside_busy(entry):
                    return f"step {busy} works in the same folder: Claude gets it after that"
                if self.runner.running(step.runs[-1].session):  # Anis left it open (`/clear`)
                    return (
                        f"its chat is still open where step {busy} works in the same folder: "
                        "Claude gets it once that chat is closed"
                    )
        if step.runs[-1].session in self.halted and not entry.run_gone:
            return "the step is stopping"
        if step.runs[-1].session in self.asking:
            return "Claude waits for a permission on the laptop"
        if self.run_dir(entry) in self.setups:
            return "the folder of the step is being set up"
        return None

    def _busy(self, entry: StepEntry) -> str | None:
        """The step that runs in this one's folder, or that a bulk run starts there next: a chat
        opened in between would stop the queue."""
        if running := self._running_in(entry):
            return running
        where = self.run_dir(entry) if self.repo(entry.project) else None
        for q in (self.bulks[k] for k in self._queues(entry.project)):
            step_id = q.get("running") or next(iter(q.get("queue", [])), None)
            if where and step_id and step_id != entry.step.step:
                with suppress(NotFound):
                    if self.run_dir(self.entry(entry.project, step_id)) == where:
                        return step_id
        return None

    def _to_give(self, entry: StepEntry) -> list[dict]:
        """The messages that can go to the step's chat now, in one text."""
        waiting = self._waiting(entry.project, entry.step.step)
        if not waiting or _no_chat(entry.step) or self._message_waits(entry):
            return []
        return messages.fitting(waiting)

    def _message_text(self, entry: StepEntry, given: list[dict]) -> str:
        """The text for Claude, made before the step is `doing` again."""
        step, notes = entry.step, []
        if step.state == State.changes and step.review and step.review.comment:
            notes.append(f"{CHANGES}{step.review.comment}")
        if step.state != State.doing and (own := self._own_note(entry)):
            notes.append(f"Step {step.step} goes on with this. {own}")
        elif step.state != State.doing and step.branch:
            notes.append(
                f"Step {step.step} goes on with this. Its branch is {step.branch}: if another one "
                "is open in this folder, switch to it before you change a file."
            )
        return messages.for_claude([messages.whole(m) for m in given], *notes)

    def _mark(self, given: list[dict], state: str, entry: StepEntry, reply: bool = False) -> None:
        """The new state of messages on their way to the step's last run."""
        if not given:
            return
        for m in given:
            m.update(state=state, reason=None, session=entry.step.runs[-1].session)
            m["ended"] = self.now().isoformat(timespec="seconds")
            m["reply"] = len(entry.step.runs) if reply else None
        self._messages_changed(entry)

    def _is_reply(self, entry: StepEntry) -> bool:
        """A message opened the finished step again: the turn that answers it is the whole run."""
        last = (entry.project, entry.step.step, len(entry.step.runs))
        return any(last == (m["project"], m["step"], m["reply"]) for m in self.messages.values())

    def hook_messages(
        self, session_id: str, step_id: str, since: float | None = None, working: bool = False
    ) -> dict:
        """What a hook gives Claude: `text`, and the `ids` it names in `hook_took` first.

        `since`: the hook that listens while the chat is open, by its start: it gives a message to
        an idle chat only. `listen` False: it can end, a newer one does it. `working`: Claude ran
        tools and goes on, so no permission is open.
        """
        entry = self._run_entry(session_id, step_id)
        if working:
            self.permits.over(session_id, None)
            self.working.add(session_id)
            if entry.step.state == State.doing:
                self._asks_changed(entry, session_id, False)
        listen = entry.step.runs[-1].session == session_id and entry.step.state != State.approved
        if listen and since is not None:
            listen = since >= self.listeners.get(session_id, (0.0, 0.0))[0]
            if listen:
                self.listeners[session_id] = since, self.clock()
        # Locked: a run ends or starts, and what is true now may not be a moment later.
        now = listen and not self.lock.locked()
        if since is not None and session_id in self.working:
            now = False
        given = self._to_give(entry) if now else []
        return {
            "ids": [m["id"] for m in given],
            "text": f"{self._message_text(entry, given)} {messages.QUOTE}" if given else "",
            "listen": listen,
        }

    def hook_took(self, session_id: str, step_id: str, ids: list[str]) -> bool:
        """The hook has the messages `ids` and gives them to Claude now. False: it must not,
        another one took them or they have to wait again. No `await` in here: once only."""
        entry = self._run_entry(session_id, step_id)
        if self.lock.locked() or entry.step.runs[-1].session != session_id or not ids:
            return False
        given = self._to_give(entry)[: len(ids)]
        if [m["id"] for m in given] != ids:
            return False
        reply = entry.step.state != State.doing
        if reply:  # the chat of a finished step was still open
            new = self._again(entry, True)
            last = new.runs[-1]
            started = datetime.now().replace(second=0, microsecond=0)
            new.runs = [*new.runs, Run(started=started, model=last.model, session=session_id)]
            save_step(entry.path, new)
            entry.step = new
        entry.run_gone = False
        self.working.add(session_id)
        self._mark(given, "got", entry, reply)
        return True

    async def deliver(self) -> None:
        """Resume each closed chat a message waits for; for the others say what they wait for."""
        where = [(m["project"], m["step"]) for m in self.messages.values()]
        for project, step_id in dict.fromkeys(where):
            if not (waiting := self._waiting(project, step_id)):
                continue
            entry = None
            try:
                entry = self.entry(project, step_id)
                if why := _no_chat(entry.step, sent=True):
                    self._refuse(waiting, entry, f"step {step_id}: {why}")
                else:
                    self._wait_for(waiting, entry, await self._deliver(entry))
            except NotFound:
                self._wait_for(waiting, entry, "its step is not in the vault now")
            except InvalidTransition as exc:  # not tried again: each try may open a terminal
                self._refuse(self._waiting(project, step_id), entry, exc.reason)
            except Exception as exc:  # one step never stops the others
                log.exception("message to %s %s", project, step_id)
                self._refuse(self._waiting(project, step_id), entry, f"hubd failed: {exc!r}")

    async def _deliver(self, entry: StepEntry) -> str | None:
        """What the step's messages still wait for; None: they went, or go in a moment."""
        if why := self._message_waits(entry):
            return why
        last = entry.step.runs[-1]
        if await asyncio.to_thread(self.runner.running, last.session):
            self.closed.pop(last.session, None)
            if self.clock() - self.listeners.get(last.session, (0.0, -HEARD))[1] < HEARD:
                return None
            return (
                "it goes in when Claude ends its turn. Is it idle? Run hubd install-hook once "
                "and open the chat again"
            )
        if self.clock() - self.closed.setdefault(last.session, self.clock()) < CLOSED:
            return None
        if entry.step.state == State.doing and not entry.run_gone:
            if datetime.now() - last.started < STARTING:
                return None
            entry.run_gone = True  # its end never reached hubd
        del self.closed[last.session]
        await self._set_up(lambda: self._reopen(entry.project, entry.step.step, give=True))
        return None

    def _wait_for(self, waiting: list[dict], entry: StepEntry | None, why: str | None) -> None:
        new = [m for m in waiting if m["state"] == "waiting" and m["reason"] != why]
        for m in new:
            m["reason"] = why
        if new:
            self._messages_changed(entry)

    def _refuse(self, waiting: list[dict], entry: StepEntry | None, why: str) -> None:
        for m in waiting:
            m.update(state="refused", reason=why, ended=self.now().isoformat(timespec="seconds"))
        if waiting:
            self._messages_changed(entry)
            m = waiting[0]
            self.notifier.notify("Message not sent", f"{m['project']} {m['step']}: {why}")

    async def message_loop(self, stop: asyncio.Event) -> None:
        # shortcut: one chat after the other; a resume whose folder needs its setup first holds the
        # others up to 10 minutes. A task per step if that hurts.
        while not stop.is_set():
            await self.deliver()
            self._permits_gone()
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), MESSAGE_EVERY)

    async def replies_step(self, day: date) -> Step:
        """`day`'s check-replies step of the Internship project (1008), made once from the
        template: a step in its current sprint, so a day plan takes it like any other."""
        async with self.lock:
            found = [p for p, s in self.index.projects.items() if s.type == "internship"]
            if not found or not (folder := self.chat_dir(found[0])):
                raise NotFound("no internship project with a `path:`")
            project, title = found[0], f"Check replies {day.isoformat()}"
            mine = days.project_steps(self.index, project)
            if same := next((e.step for e in mine if e.step.title == title), None):
                return same
            numbered = [bulk.id_order(e.step.step)[0] for e in mine if e.step.step[:1].isdigit()]
            step_id = str(max(numbered, default=0) + 1)
            sprint = days.current_sprint(self.index, project) or 1
            command = folder / COMMANDS / f"sprint-{step_id}.md"
            command.parent.mkdir(parents=True, exist_ok=True)
            command.write_text(CHECK_REPLIES)
            path = self.vault / "projects" / project / "steps" / f"{step_id}.md"
            path.parent.mkdir(exist_ok=True)
            _write_atomic(
                path,
                f"---\nstep: '{step_id}'\ntitle: {title}\nstate: todo\nsprint: {sprint}\n---\n\n"
                "## Runs\n\n## Review\nverdict:\ncomment:\n".encode(),
            )
            self._reload_step(project, path)
            return self.entry(project, step_id).step

    async def reset(self, project: str, step_id: str) -> Step:
        """`R`: a stuck step back to `todo`. Run lines, branch and commits stay; `s` starts anew."""
        async with self.lock:
            entry = self.entry(project, step_id)
            if entry.step.by == "me":
                raise InvalidTransition(f"step {step_id}: manual step, tick its tasks")
            new = transition(entry.step, Event.reset, Actor.me)
            if new.runs and self.runner.running(new.runs[-1].session):
                raise InvalidTransition(f"step {step_id}: its chat is still open, exit it first")
            new.runs = _ended(new.runs)  # the run line stays
            save_step(entry.path, new)
            entry.step, entry.run_gone = new, False
            self.emit({"type": "step", **self.step_json(entry)})
            self.rebuild(project)
            return new

    async def mark_done(self, project: str, step_id: str) -> Step:
        """`D`: a step done outside hubd goes to review, merged into its sprint like a run end."""
        async with self.lock:
            entry = self.entry(project, step_id)
            if entry.step.by == "me":
                raise InvalidTransition(f"step {step_id}: manual step, tick its tasks")
            new = transition(entry.step, Event.mark_done, Actor.me)
            if not new.branch and entry.spec:
                new.branch = f"step/{entry.spec.stem}"  # the name `s` would have given it
            new = self._measured(entry, new)  # its window may still be open
            old, entry.step = entry.step, new
            if sprint := self.sprint_branch(entry):
                new.sprint_commit, new.sprint_note = await self._into_sprint(entry, sprint)
            try:
                save_step(entry.path, new)
            except BaseException:
                entry.step = old
                raise
            self.emit({"type": "step", **self.step_json(entry)})
            self.rebuild(project)
            return new

    async def tick(self, project: str, step_id: str, n: int) -> StepEntry:
        """Toggle task `n` of a `by: me` step; first tick -> doing, all done -> done."""
        async with self.lock:
            entry = self.entry(project, step_id)
            if entry.step.by != "me":
                raise InvalidTransition(f"step {step_id}: by: claude, its run ticks the tasks")
            tasks = step_tasks(entry.path)  # the file, not the index: it may be newer
            if not 0 <= n < len(tasks):
                raise NotFound(f"step {project}/{step_id}: no task {n}")
            done = [t.state == TaskState.done for t in tasks]
            done[n] = not done[n]
            new = entry.step
            if new.state != State.doing:
                new = transition(new, Event.tick, Actor.me)
            if all(done):
                new = transition(new, Event.all_ticked, Actor.me)
            before = entry.path.read_bytes()
            try:
                tick_task(entry.path, n)
                save_step(entry.path, new)
            except BaseException:
                _write_atomic(entry.path, before)  # half a tick: put the file back
                raise
            entry.step, entry.tasks = new, step_tasks(entry.path)
            entry.seen[tasks[n].text] = datetime.now()
            self.emit({"type": "step", **self.step_json(entry)})
            self.look(project)
            return entry

    def _run_entry(self, session_id: str, step_id: str) -> StepEntry:
        entry = next(
            (e for e in self.index.steps if any(r.session == session_id for r in e.step.runs)),
            None,
        )
        if entry is None or entry.step.step != step_id:
            raise NotFound(f"no run {session_id} for step {step_id}")
        return entry

    def run_waiting(self, session_id: str, step_id: str, kind: str, notify: bool = True) -> bool:
        """Claude ended its turn or wants Anis (`hubd.hook`): a popup, no state change.

        At most one per session and kind every `WAIT_GAP` s. True = a popup was sent.
        """
        entry = self._run_entry(session_id, step_id)
        if kind != "permission":
            self.permits.over(session_id, None)
        if kind == "idle":  # a turn cut off has no turn end
            self.working.discard(session_id)
        if entry.step.state == State.doing:
            self._asks_changed(entry, session_id, kind == "permission")
        if not notify or entry.step.state != State.doing:
            return False  # off in Settings, or a late hook after the run ended
        where = f"{entry.project} {step_id}"
        title, body = {
            "turn": ("Claude answered", f"{where} {entry.step.title}"),
            "permission": ("Claude needs permission", where),
            "idle": ("Claude waits for you", where),
        }[kind]
        project = entry.project
        workspace = self.index.projects[project].workspace
        return self.popup(
            (session_id, kind),
            title,
            body,
            lambda: focus.open_run(session_id, project, step_id, workspace),
        )

    def _asks_changed(self, entry: StepEntry, session_id: str, on: bool) -> None:
        """A permission prompt opened (on) or Claude went on (any other hook)."""
        on = on or bool(self.permits.waiting(session_id))  # a subagent's
        if (session_id in self.asking) == on:
            return
        (self.asking.add if on else self.asking.discard)(session_id)
        if entry.project in self.day_run.get("lanes", {}):
            self.emit({"type": "day", "date": self.day_run["date"]})
        else:
            self._now_changed()  # a step run by hand: its prompt is in Now's needs

    def hook_permission(
        self,
        session_id: str,
        step_id: str,
        request: str,
        agent: str | None,
        tool: str,
        tool_input: dict,
        folder: str,
        over: bool = False,
    ) -> dict:
        """The hook that stands beside a permission prompt asks for Anis's answer from the phone.

        `answer`: `allow`, or `deny` with a `message` for Claude. `wait`: none yet, ask again.
        `over`: the terminal was first, for `request` or for all that this Claude asked."""
        entry = self._run_entry(session_id, step_id)
        out = {"wait": False, "answer": None, "message": None}
        if over:
            self.permits.over(session_id, agent, request or None)
            if entry.step.state == State.doing:
                self._asks_changed(entry, session_id, False)
            return out
        if entry.step.runs[-1].session != session_id or entry.step.state == State.approved:
            return out
        asked, new = self.permits.ask(session_id, request, agent, tool, tool_input, Path(folder))
        if new and entry.step.state == State.doing:
            self._asks_changed(entry, session_id, True)
        if asked.over:
            return out
        if asked.answer:  # again when the hook did not hear it
            asked.ended.set()
            message = permits.DENIED if asked.answer == "deny" else None
            return out | {"answer": asked.answer, "message": message}
        return out | {"wait": True}

    async def answer_permission(self, session_id: str, request: str, answer: str) -> None:
        """Anis's answer from the phone, once the hook has it for Claude: the terminal can still be
        first. Only `allow` once and `deny`: the terminal has its own "always"."""
        asked = self.permits.waiting(session_id).get(request)
        if asked is None:
            raise NotFound(permits.OVER)
        asked.answer = "deny" if answer == "deny" else "allow"
        with suppress(TimeoutError):
            await asyncio.wait_for(asked.ended.wait(), permits.GONE)
        if asked.over or not asked.ended.is_set():
            asked.over = True  # a hook that comes back does not give it any more
            raise NotFound(permits.OVER)
        entry = next(
            e for e in self.index.steps if any(r.session == session_id for r in e.step.runs)
        )
        if entry.step.state == State.doing:
            self._asks_changed(entry, session_id, False)

    def _permits_gone(self) -> None:
        for session_id in self.permits.gone():
            for entry in self.index.steps:
                runs = entry.step.runs
                if runs and runs[-1].session == session_id and entry.step.state == State.doing:
                    self._asks_changed(entry, session_id, False)

    def popup(self, key: tuple[str, str], title: str, body: str, on_click: Click) -> bool:
        """A "waits for you" popup, at most one per `key` (session or chat, kind) per `WAIT_GAP`."""
        now = self.clock()
        if now - self.waited.get(key, -WAIT_GAP) < WAIT_GAP:
            return False
        self.waited[key] = now
        self.notifier.notify(title, body, on_click)
        return True

    async def run_ended(self, session_id: str, step_id: str) -> Step:
        async with self.lock:
            entry = self._run_entry(session_id, step_id)
            if entry.step.runs[-1].session != session_id:
                raise InvalidTransition(f"step {step_id}: {session_id} is not the latest run")
            if entry.step.state != State.doing or session_id in self.halted:
                return entry.step  # a late hook: `f` already ended this run, or Anis stopped it
            if error := self.runner.api_error(session_id):
                return self._cut_off(entry, error)
            if not (key := self._queue_of(entry)):
                new = await self._end_run(entry)
                self.notifier.notify(
                    "Run ended",
                    f"{entry.project} {step_id} {new.title}: review it, or o reopens the chat",
                )
                self._close_soon(entry, quit=True)
                return new
            new, why = await self._bulk_end(key, entry)
        await self._bulk_after(key, step_id, why)
        return new

    async def run_stopped(
        self,
        session_id: str,
        step_id: str,
        background: bool = False,
        transcript: str | None = None,
    ) -> bool:
        """The `Stop` hook: a bulk run's turn is its whole step, so it ends. False: not one.
        So is the turn that answers a message to a finished step (1214).

        A message that waits goes first: the run goes on, and the hook gives it to Claude.
        Not the end (1206): work in the background wakes Claude up again, or the checklist has open
        tasks. The run goes on and `_wait_over` looks after it. A `STOPPED:` line always ends it.
        """
        async with self.lock:
            entry = self._run_entry(session_id, step_id)
            last = entry.step.runs[-1].session
            key = self._queue_of(entry)
            if last != session_id or entry.step.state != State.doing or last in self.halted:
                return False
            self.permits.over(session_id, None)
            self._asks_changed(entry, session_id, False)  # a turn end: no prompt is open
            first = bool(self._to_give(entry))  # a message
            if not first:
                self.working.discard(session_id)
            if not key:
                if first or background or not self._is_reply(entry):
                    return False
                new = await self._end_run(entry)
                self.notifier.notify(
                    "Claude answered", f"{entry.project} {step_id} {new.title}: your message"
                )
                self._close_soon(entry)
                return True
            repo = self.repo(entry.project)
            if first or (repo and not await asyncio.to_thread(bulk.stopped, repo, step_id)):
                if first or background or not await asyncio.to_thread(bulk.ticked, repo, step_id):
                    self.bulks[key]["wait"] = {
                        "session": session_id,
                        "since": self.now().isoformat(timespec="seconds"),
                        "background": background,
                        "transcript": transcript,
                    }
                    bulk.save(self.bulk_path, self.bulks)
                    self.run_waiting(session_id, step_id, "turn", notify=False)
                    return True
            _, why = await self._bulk_end(key, entry)
        await self._bulk_after(key, step_id, why)
        return True

    async def _wait_over(self, key: str, now: datetime) -> None:
        """End the queue's run when its end will not come any more: its process is gone (the kernel
        stopped Claude itself, or hubd was down when it ended), or it waits (`run_stopped`) and
        Claude is quiet. Open tasks and work in the background: a long test says nothing until it
        is done, so only `CAP_HOURS` ends that wait."""
        q, project = self.bulks[key], key.partition("/")[0]
        if not (step_id := q.get("running")):
            return
        with suppress(NotFound, InvalidTransition):  # removed, or another run by now
            entry = self.entry(project, step_id)
            if entry.step.state != State.doing or not entry.step.runs:
                return
            last = entry.step.runs[-1]
            wait = w if (w := q.get("wait")) and w["session"] == last.session else None
            if self.runner.running(last.session):
                if not wait or not bulk.quiet(wait, now):
                    return
                repo = self.repo(project)
                ticked = repo and await asyncio.to_thread(bulk.ticked, repo, step_id)
                if wait["background"] and not ticked:
                    return
            elif not wait and datetime.now() - last.started < STARTING:
                return
            await self.run_ended(last.session, step_id)

    async def _bulk_end(
        self, key: str, entry: StepEntry, ended_now: bool = True
    ) -> tuple[Step, str | None]:
        """End a bulk run as `f` does (802 merges it): the step, and why the queue stops."""
        repo, step_id = self.repo(entry.project), entry.step.step
        why = await asyncio.to_thread(bulk.stopped, repo, step_id) if repo else None
        if not (why or (repo and await asyncio.to_thread(bulk.ticked, repo, step_id))):
            why = "checklist not done"
        new = await self._end_run(entry, ended_now)
        if why is None and new.sprint_note and new.sprint_note != "nothing to merge":
            why = new.sprint_note  # a conflict: the next step would miss this one's work
        if why is None:
            self.bulks[key]["done"] += 1
            self._close_soon(entry)
        return new, why

    async def _bulk_after(self, key: str, step_id: str, why: str | None) -> None:
        """After a run of the queue `key` ended: its next step, or the stop and its reason."""
        if why:
            self._bulk_stop(key, step_id, why)
        else:
            await self._bulk_next(key)

    async def finish(self, project: str, step_id: str) -> Step:
        """End a run from the app, for a run whose hook never arrived. Same move as the hook."""
        async with self.lock:
            entry = self.entry(project, step_id)
            if entry.step.by == "me":
                raise InvalidTransition(f"step {step_id}: manual step, tick its tasks")
            runs = entry.step.runs
            # A session already gone ended at some unknown time: no end, the run counts 0.
            ended_now = bool(runs) and self.runner.running(runs[-1].session)
            key = self._queue_of(entry)
            if entry.step.state != State.doing or not key:
                new = await self._end_run(entry, ended_now)
                self._close_soon(entry)
                return new
            new, why = await self._bulk_end(key, entry, ended_now)
        await self._bulk_after(key, step_id, why)
        return new

    async def stop(self, project: str, step_id: str) -> Step:
        """Anis stops a step's run: its Claude ends, with all it started. The step stays `doing`
        with its run gone and what it wrote stays in the folder: `start` goes on in the same chat.
        A bulk run it was in stops with it."""
        async with self.lock:  # a start that goes on now has launched it by then
            entry = self.entry(project, step_id)
            if entry.step.by == "me":
                raise InvalidTransition(f"step {step_id}: manual step, tick its tasks")
            if entry.step.state != State.doing or not entry.step.runs:
                raise InvalidTransition(f"step {step_id} does not run, it is {entry.step.state}")
            if entry.run_gone:
                raise InvalidTransition(f"step {step_id} is stopped already")
            run = entry.step.runs[-1]
            if run.session in self.halted:
                raise InvalidTransition(f"step {step_id} is stopping already")
            self.halted.add(run.session)
            waiting = self._waiting(project, step_id)  # else they would open the chat again
            self._refuse(waiting, entry, f"step {step_id} was stopped before Claude got it")
        # The lock is free meanwhile: Claude's last hook waits for hubd, and Claude for the hook.
        await self._measure_runs()  # the kernel forgets it with the run
        if not await self._halt(run):
            self.halted.discard(run.session)
            raise InvalidTransition(
                f"step {step_id}: Claude did not end, look at its terminal on the laptop"
            )
        async with self.lock:
            entry = self.entry(project, step_id)
            if entry.step.state != State.doing or entry.step.runs[-1].session != run.session:
                return entry.step  # finished or reset by hand meanwhile
            new = entry.step.model_copy(update={"runs": _ended(entry.step.runs)})
            save_step(entry.path, new)
            entry.step, entry.run_gone = new, True
            self.asking.discard(run.session)
            self.permits.end(run.session)
            self.working.discard(run.session)
            if key := self._queue_of(entry):
                q = self.bulks[key]
                q["queue"] = [step_id, *(q["queue"] or q.get("left", []))]  # first the next time
                self._bulk_stop(key, step_id, BY_YOU, tell=False)
            self.freed.set()
            self.emit({"type": "step", **self.step_json(entry)})
            return new

    async def _halt(self, run: Run) -> bool:
        """End the run's Claude and all it started. False: something is still there after `HALT`."""
        began, seen = time.monotonic(), False
        fresh = datetime.now() - run.started < STARTING  # its terminal may still be opening
        while (waited := time.monotonic() - began) < HALT:
            if await asyncio.to_thread(self.runner.left, run.session):
                seen = True
                await asyncio.to_thread(self.runner.close, run.session)
            elif seen or not fresh or waited >= CLOSED:
                return True
            await asyncio.sleep(0.2)
        return False

    def _close_soon(self, entry: StepEntry, quit: bool = False) -> None:
        """Close a step that is done, and all it started: they keep their RAM. A message, or `o`,
        opens the same chat again. One that stopped stays open: Anis has to look at it.
        `quit`: Claude said its session ended. After `/clear` it still runs: Anis goes on there."""
        task = asyncio.create_task(self._close_chat(entry, quit))
        self.closing.add(task)
        task.add_done_callback(self.closing.discard)

    async def _close_chat(self, entry: StepEntry, quit: bool) -> None:
        session_id = entry.step.runs[-1].session
        stopping = False
        try:
            await asyncio.sleep(CLOSE_AFTER)
        except asyncio.CancelledError:  # hubd stops: close it now, the next hubd forgot it
            stopping = True
        async with self.lock:  # no message or reopen starts in between
            if entry.step.state == State.doing or self._to_give(entry):
                return
            if (quit or session_id in self.working) and self.runner.running(session_id):
                return
            await asyncio.to_thread(self.runner.close, session_id)
        if not stopping:
            await asyncio.sleep(1)  # by then its RAM is free
            self.freed.set()

    def _cut_off(self, entry: StepEntry, error: str) -> Step:
        """Claude's last answer was an API error: not `done`, the step stays `doing` with its run
        gone, so `o` reopens the chat once it can go on and `R` resets it."""
        new = entry.step.model_copy()
        new.runs = _ended(new.runs)
        new = self._measured(entry, new)
        save_step(entry.path, new)
        entry.step, entry.run_gone = new, True
        self.freed.set()
        account, others = self.account(entry), []
        if error == RATE_LIMIT:
            self.limited.add(new.runs[-1].session)
            self.ran_out(account)
            others = self.when_full(account, True)["go_on"]
        self.emit({"type": "step", **self.step_json(entry)})
        where = f"{entry.project} {entry.step.step}"
        login = f"CLAUDE_CONFIG_DIR={d} claude" if (d := session.config_dir(account)) else "claude"
        why = {
            "authentication_failed": f"claude {account} not logged in: `{login}`, /login",
            RATE_LIMIT: f"claude {account} hit its usage limit: wait"
            + (f", or go on with {others[0]}" if others else ""),
        }.get(error, f"Claude answered {error}")
        why += "; then o reopens the chat, or R resets the step"
        if key := self._queue_of(entry):
            if error in bulk.STOP_ERRORS or self.bulks[key].get("stopped"):
                self._bulk_stop(key, entry.step.step, why)
            else:
                self._bulk_skip(key, entry, why)
        else:
            self.notifier.notify("Run cut off", f"{where}: {why}")
        return new

    async def _end_run(self, entry: StepEntry, ended_now: bool = True) -> Step:
        new = transition(entry.step, Event.run_ended, Actor.daemon)
        if entry.step.runs:
            self.asking.discard(entry.step.runs[-1].session)
            self.permits.end(entry.step.runs[-1].session)
        if ended_now:
            new.runs = _ended(new.runs)
        new = self._measured(entry, new)  # its scope is still there while Claude is
        if sprint := self.sprint_branch(entry):
            new.sprint_commit, new.sprint_note = await self._into_sprint(entry, sprint)
        save_step(entry.path, new)
        entry.step = new
        self.freed.set()
        self.emit({"type": "step", **self.step_json(entry)})
        self.rebuild(entry.project)
        self._shrink_videos(entry)
        if entry.project in self.day_run.get("lanes", {}):
            self._day_check()  # a with-me lane's goal is done
        return new

    def _shrink_videos(self, entry: StepEntry) -> None:
        """Make the report's videos over `video.LIMIT` smaller, in the background: neither the
        merge nor the next bulk step waits for it, or fails with it."""
        where = f"{entry.project} {entry.step.step}"
        task = asyncio.create_task(self._shrink(where, self._report_dir(entry)))
        self.shrinks.add(task)
        task.add_done_callback(self.shrinks.discard)

    async def _shrink(self, where: str, folder: Path) -> None:
        async with self.shrink_lock:
            for path in step_report.videos(folder):
                try:
                    if (was := path.stat()).st_size <= video.LIMIT:
                        continue
                    with tempfile.TemporaryDirectory(prefix="hubd-video-") as tmp:
                        small = Path(tmp) / "small.mp4"
                        await video.shrink(path, small, video.LIMIT)
                        async with self.lock:  # a sprint close may be moving it
                            await asyncio.to_thread(step_report.swap, path, small, was)
                except (video.Failed, OSError) as exc:
                    log.warning("%s: %s stays as it is: %s", where, path.name, exc)
                    self.notifier.notify("Video not made smaller", f"{where} {path.name}: {exc}")

    async def close(self) -> None:
        """hubd stops: end the ffmpeg still running; its video stays as it was. Steps
        that are done close now."""
        tasks = [*self.shrinks, *self.closing]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    def _open_in(self, entry: StepEntry, branch: str) -> str | None:
        """Another step that runs in a folder with `branch` open: a merge into it would change the
        files under that step."""
        return next(
            (
                e.step.step
                for e in self.index.steps
                if e is not entry
                and e.step.state == State.doing
                and e.step.by == "claude"
                and self.repo(e.project) == self.repo(entry.project)
                and (where := self.run_dir(e))
                and git(where, "branch", "--show-current") == branch
            ),
            None,
        )

    def _merge_step(self, entry: StepEntry, repo: Path, sprint: str, branch: str) -> str | None:
        """`_into_sprint` in git, with the steps' own folders (1611b) out of its way."""
        for e in self.index.steps:
            if e.project == entry.project and (talk := self._talk(e)):
                worktree.let_go(talk, sprint)
        if own := self._talk(entry):
            worktree.land(own, branch)
            if by := self._open_in(entry, sprint):
                raise InvalidTransition(f"step {by} has it open in its folder, it goes in later")
        return _into_sprint(repo, sprint, branch)

    async def _into_sprint(
        self, entry: StepEntry, sprint: str, tell: bool = True
    ) -> tuple[list[str], str | None]:
        """Merge the step branch into `sprint`: (its merges + this one, None), or (kept, why not).

        Never raises: the run has ended either way, the note and a popup say what went wrong.
        `tell` False: only the note.
        """
        where, kept = f"{entry.project} {entry.step.step}", entry.step.sprint_commit
        repo, branch = self.repo(entry.project), entry.step.branch
        try:
            if not repo or not branch:
                raise InvalidTransition("no repo or no branch")
            commit = await asyncio.to_thread(self._merge_step, entry, repo, sprint, branch)
        except MergeConflict as exc:
            files, tree = ", ".join(exc.files), shlex.quote(str(self._tree(entry)))
            fix = f"cd {tree} && git switch {sprint} && git merge {branch}, resolve, git commit"
            if self._talk(entry):  # its branch is open there, and `tidy` merges it then
                fix = f"cd {tree} && git merge {sprint}, resolve, git commit"
            if tell:
                self.notifier.notify(
                    "Merge conflict", f"{where}: {files}; {sprint} unchanged. Fix: {fix}"
                )
            return kept, f"merge conflict in {files}"
        except InvalidTransition as exc:
            if tell:
                self.notifier.notify("Not merged", f"{where}: {exc.reason}")
            return kept, f"not merged into {sprint}: {exc.reason}"
        return ([*kept, commit], None) if commit else (kept, "nothing to merge")

    async def tidy(self) -> None:
        """Merge and remove the steps' own folders (1611b) whose chat has ended. One that has
        something left stays, and the step says why; looked at again each time."""
        for entry in list(self.index.steps):
            if not self._talk(entry):
                if self.kept.pop((entry.project, entry.step.step), None):  # removed by hand
                    self.emit({"type": "step", **self.step_json(entry)})
                continue
            async with self.lock:
                # A chat that opens now, or that runs or stopped halfway, needs its folder.
                if self.launches or entry.step.state == State.doing or not self._talk(entry):
                    continue
                if self._waiting(entry.project, entry.step.step):
                    continue  # it opens again in a moment
                before = entry.step, self.kept.pop((entry.project, entry.step.step), None)
                try:
                    why = await self._tidy(entry)
                except Exception as exc:  # odd files, git: the other folders go on
                    log.exception("the folder of %s %s", entry.project, entry.step.step)
                    why = f"hubd failed: {exc!r}"
                if why:
                    self.kept[entry.project, entry.step.step] = why
                if before != (entry.step, why) or not why:
                    self.emit({"type": "step", **self.step_json(entry)})

    async def _tidy(self, entry: StepEntry) -> str | None:
        """Why the step's own folder stays; None: everything in it is merged and it is gone."""
        step, own, repo = entry.step, self._talk(entry), self.repo(entry.project)
        if not own or not repo or not step.branch:
            return "its project has no repo or the step no branch any more"
        if step.runs and await asyncio.to_thread(self.runner.left, step.runs[-1].session):
            return "its chat is still open"
        sprint = self.sprint_branch(entry)
        ahead = await asyncio.to_thread(self._ahead, own, step.branch, sprint)
        stuck = step.sprint_note and step.sprint_note != "nothing to merge"
        if step.state == State.done and sprint and (ahead or stuck):
            commits, note = await self._into_sprint(entry, sprint, tell=False)
            if (commits, note) != (step.sprint_commit, step.sprint_note):
                new = step.model_copy(update={"sprint_commit": commits, "sprint_note": note})
                save_step(entry.path, new)
                entry.step = new
                self.rebuild(entry.project)
            if note and note != "nothing to merge":
                return note
        elif not sprint:
            try:
                await asyncio.to_thread(worktree.land, own, step.branch)
            except InvalidTransition as exc:
                return exc.reason
        if why := await asyncio.to_thread(worktree.changed, own):
            return why
        # Approved: all of it is in the base. `review: step`: hubd merges the branch at the approve.
        base = self.index.projects[entry.project].base
        into = base if step.state == State.approved else sprint or step.branch
        if await asyncio.to_thread(self._ahead, own, step.branch, into):
            return f"commits that are not in {into}"
        return await asyncio.to_thread(worktree.remove, repo, own)

    def _ahead(self, own: Path, branch: str, into: str | None) -> bool:
        """The step's folder or its branch has commits `into` lacks; None: nothing to be in."""
        refs = ["HEAD", f"refs/heads/{branch}", "--not", f"refs/heads/{into}"]
        return into is not None and git(own, "rev-list", "--count", *refs) != "0"

    async def pushes(self) -> list[dict]:
        """Each project whose base is ahead of its upstream (812), as of the last fetch.

        A missing repo is listed too: what it holds is unknown.
        """
        rows = await asyncio.to_thread(
            lambda: [
                night.state(p, r, s) for p, s in self.index.projects.items() if (r := self.repo(p))
            ]
        )
        return [r for r in rows if r["ahead"] or r["reason"] == "repo missing"]

    async def push(self, project: str) -> dict:
        """Push the project's base to its upstream, only when `can_push` (812); its new state.

        Only Anis's call runs this: hubd never pushes by itself.
        """
        settings, repo = self.index.projects.get(project), self.repo(project)
        if settings is None or repo is None:
            raise NotFound(f"no project {project} with a repo")
        row = await asyncio.to_thread(night.state, project, repo, settings)
        if not row["can_push"]:
            raise InvalidTransition(f"{project}: {row['reason'] or 'nothing to push'}")
        await asyncio.to_thread(night.push, repo, settings.base)
        row = await asyncio.to_thread(night.state, project, repo, settings)
        self.emit({"type": "push", **row})
        return row

    async def push_all(self) -> list[dict]:
        """Push each `can_push` project, one after the other; a failure does not stop the rest."""
        done = []
        for row in await self.pushes():
            if not row["can_push"]:
                continue
            try:
                done.append({**await self.push(row["project"]), "pushed": True, "error": None})
            except (InvalidTransition, NotFound) as exc:
                done.append({**row, "pushed": False, "error": getattr(exc, "reason", str(exc))})
        return done

    async def approve(
        self, project: str, step_id: str, own_hours: float | None = None
    ) -> tuple[Step, str | None]:
        """Merge the step branch into the project's base (locally, never pushed), then approve.

        Returns the step and the commit `base` is on now; None when nothing was merged.
        """
        async with self.lock:
            entry = self.entry(project, step_id)
            if sprint := self.sprint_branch(entry):  # it waits in its sprint's review
                raise InvalidTransition(f"step {step_id}: part of {sprint}, approve the sprint")
            new = transition(entry.step, Event.approve, Actor.me)
            new.own_hours = own_hours
            repo, branch, commit = self.repo(project), entry.step.branch, None
            if entry.step.by == "claude" and not branch:
                raise InvalidTransition(f"step {step_id}: no branch to merge, nothing was approved")
            if repo and branch:  # no repo, or a `by: me` step with no branch: nothing to merge
                if not repo.is_dir():
                    raise InvalidTransition(f"project {project}: the repo {repo} does not exist")
                try:
                    base = self.index.projects[project].base
                    commit = await asyncio.to_thread(_merge, repo, base, branch)
                except MergeConflict as exc:
                    self.notifier.notify(
                        "Merge conflict", f"{project} {step_id}: {', '.join(exc.files)}"
                    )
                    raise
            save_step(entry.path, new)
            entry.step = new
            self.emit({"type": "step", **self.step_json(entry)})
            if commit:
                self.rebuild(project)
            if repo:
                await asyncio.to_thread(self._write_time, project, repo, new, commit)
            return new, commit

    def _write_time(self, project: str, repo: Path, step: Step, commit: str | None) -> None:
        """The one repo file hubd writes. The merge is done: a failure only warns."""
        if not (repo / "sprint").is_dir():
            return
        reason = None
        # A tracked PROGRESS.md left changed would make the next approve refuse to merge.
        if git(repo, "ls-files", "sprint/PROGRESS.md"):
            reason = "sprint/PROGRESS.md is tracked by git, add the line by hand"
        else:
            base = self.index.projects[project].base
            merged = f"Merged into `{base}` in `{commit}`." if commit else None
            try:
                save_time(repo / "sprint/PROGRESS.md", step, merged, date.today())
            except (OSError, ValueError) as exc:
                reason = str(exc)
        if reason:
            self.notifier.notify("Time not written", f"{project} {step.step}: {reason}")

    async def request_changes(
        self, project: str, step_id: str, comment: str, whole: bool = False
    ) -> Step:
        """Save the comment in `## Review`, state `changes`; the next start resumes the chat.

        `whole` (a `review: sprint` step, 808): `sprint/<n>` is merged into the step branch first,
        so the rerun starts from the whole sprint. A failed merge only warns: the run starts
        anyway, and a conflict shows when it merges back at its end (802).
        """
        async with self.lock:
            entry = self.entry(project, step_id)
            new = transition(entry.step, Event.request_changes, Actor.me)
            if not (comment := one_line(comment)):
                raise InvalidTransition(f"step {step_id}: write what should change first")
            if whole and (sprint := self.sprint_branch(entry)):
                await self._sprint_into_step(entry, sprint)
            new.review = Review(verdict="changes", comment=comment)
            save_step(entry.path, new)
            entry.step = new
            self.emit({"type": "step", **self.step_json(entry)})
            self.look(project)
            return new

    async def _sprint_into_step(self, entry: StepEntry, sprint: str) -> None:
        where, repo, branch = (
            f"{entry.project} {entry.step.step}",
            self.repo(entry.project),
            entry.step.branch,
        )
        try:
            if not repo or not branch:
                raise InvalidTransition("no repo or no branch")
            if by := self._open_in(entry, branch):
                raise InvalidTransition(f"step {by} has {branch} open in its folder")
            # A worktree's branch only moves in that worktree.
            await asyncio.to_thread(_merge, self._tree(entry) or repo, branch, sprint)
        except MergeConflict as exc:
            self.notifier.notify(
                "Merge conflict",
                f"{where}: {', '.join(exc.files)}; {branch} unchanged, the rerun starts from it",
            )
        except InvalidTransition as exc:
            self.notifier.notify(
                "Not merged", f"{where}: {sprint} not merged into it: {exc.reason}"
            )

    async def diffstat(self, project: str, step_id: str) -> str:
        """`git diff --stat base...branch`; empty when the step has no repo or branch."""
        entry = self.entry(project, step_id)
        repo, branch = self.repo(project), entry.step.branch
        if not repo or not branch:
            return ""
        base = self.index.projects[project].base
        return await asyncio.to_thread(_git, repo, "diff", "--stat", f"{base}...{branch}")

    async def step_diff(self, project: str, step_id: str) -> dict:
        """The step's code changes: its merges into the sprint, else `base...branch`."""
        entry = self.entry(project, step_id)
        repo, s = self.repo(project), entry.step
        if s.sprint_note == "nothing to merge" and not s.sprint_commit:
            # `base...branch` would show the sprint's earlier steps as this one's.
            return {"diff": "", "stat": "", "truncated": False, "cmd": "git diff", "no_code": True}
        if not repo or not (s.sprint_commit or s.branch):
            return {"diff": "", "stat": "", "truncated": False, "cmd": "git diff"}
        if commits := s.sprint_commit:
            cmd = " && ".join(f"git diff {c}^1 {c}" for c in commits)
            return await asyncio.to_thread(review.merges, repo, commits) | {"cmd": cmd}
        refs = f"{self.index.projects[project].base}...{s.branch}"
        # A branch that is gone must say so, not show "No changes".
        await asyncio.to_thread(_git, repo, "rev-parse", "--verify", s.branch)
        return await asyncio.to_thread(review.diff, repo, refs) | {"cmd": f"git diff {refs}"}

    async def sprint_review(self, project: str, number: int) -> dict:
        """What one sprint review shows (805): the whole diff, each step's report and own diff."""
        settings, repo = self.index.projects.get(project), self.repo(project)
        if settings is None or repo is None:
            raise NotFound(f"no project {project} with a repo")
        if settings.review != "sprint":
            raise InvalidTransition(
                f"project {project} has review: step, each step is reviewed on its own"
            )
        entries = [e for e in self.index.steps if e.project == project and e.step.sprint == number]
        if not entries:
            raise NotFound(f"project {project}: no step in sprint {number}")
        return await asyncio.to_thread(review.sprint, repo, settings.base, number, entries)

    async def context(self, project: str, sprint: int | None, step_id: str | None) -> Context:
        """What a chat about the project (and its sprint or step) is told; the repo must exist."""
        repo = self.chat_dir(project)
        if project not in self.index.projects or repo is None:
            raise NotFound(f"no project {project} with a repo")
        spec = diff = None
        if step_id:
            spec = spec_text(self.entry(project, step_id))
            with suppress(InvalidTransition):  # a branch gone or never made: a note says so
                diff = await self.diffstat(project, step_id)
        settings = self.index.projects[project]
        return await asyncio.to_thread(
            lambda: build(repo, settings.name, sprint, step_id, spec, diff, self._graph(project))
        )

    def _graph(self, project: str) -> str | None:
        """The context's code graph part: only with `graph: on` and a graph built."""
        settings = self.index.projects[project]
        if not settings.graph or (path := self.graph.where(project)) is None:
            return None
        if (graph := self.graph.load(project)) is None:
            return None
        project_md = self.vault / "projects" / project / "project.md"
        return graph_block(path, graph, settings.graph_docs, project_md)


def _no_chat(step: Step, sent: bool = False) -> str | None:
    """Why no message can go to this step. `sent`: it was accepted, and the step went on since."""
    if step.by == "me":
        return "manual step, it has no chat"
    if step.state == State.approved:
        return "approved before Claude got it" if sent else "approved, its chat is over"
    if not sent and (step.state == State.todo or not step.runs):
        return "no chat yet, start the step first"
    return None


def _circle(steps: dict[str, StepEntry], step_id: str, need: str) -> list[str] | None:
    """The steps from `step_id` through `need` back to it, none of them started; None = no circle:
    nothing in a circle can ever start."""
    paths, seen = [[step_id, need]], {need}
    while paths:
        path = paths.pop()
        if path[-1] == step_id:
            return path[:-1]
        last = steps.get(path[-1])
        if last is None or last.step.state not in (State.todo, State.changes):
            continue
        for n in last.step.needs:
            if n not in seen:
                seen.add(n)
                paths.append([*path, n])
    return None


def _limits(view: dict) -> list[dict]:
    """The limits hubd has a number of, of an account as `usage.Account.view` gives it."""
    return [x for x in (view["five_hour"], view["week"]) if x]


def _ended(runs: list[Run]) -> list[Run]:
    """The runs with the minutes of the last one, which is over now."""
    if not runs or runs[-1].minutes is not None:
        return runs
    minutes = max((datetime.now() - runs[-1].started) // timedelta(minutes=1), 0)
    return [*runs[:-1], runs[-1].model_copy(update={"minutes": minutes})]


def _hours(step: Step) -> float:
    """The hours a single approve writes on the step's `Time:` line."""
    return float(time_line(step).split()[1])


def _changed(folders: Collection[Path], since: float) -> list[Path]:
    """The `.md` files in `folders` written after `since`, a second earlier to be safe."""
    found = []
    for path in sorted(p for f in folders for p in f.rglob("*.md")):
        with suppress(OSError):  # gone since the listing
            if path.stat().st_mtime >= since - 1:
                found.append(path)
    return found


def _log_verdict(old: Review | None, entry: StepEntry) -> None:
    """A verdict that something else than hubd wrote in the step file changes nothing: on Android
    every app with file access can write there. Once in the log, when the index did not have it."""
    new = entry.step.review
    if new and new.verdict and (old is None or old.verdict != new.verdict):
        log.warning(
            "%s %s: `verdict: %s` in the step file is ignored: approve or ask changes in the app",
            entry.project,
            entry.step.step,
            new.verdict,
        )


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    if result.returncode:
        raise InvalidTransition(f"git {' '.join(args)}: {(result.stderr or result.stdout).strip()}")
    return result.stdout.strip()


def _stack_on(repo: Path, base: str, sprint: str, parallel: Collection[int] = ()) -> str:
    """Where a new `sprint` starts: the newest lower `sprint/<m>` ahead of `base`, else `base`.

    A sprint begun while an older one is not approved holds the older one's commits, so approving
    them one after the other does not conflict. A `parallel` sprint has nothing to do with the
    others: it starts from `base`, and no other sprint starts from it (1201).
    """
    n = int(sprint.rsplit("/", 1)[1])
    if n in parallel:
        return base
    for m in range(n - 1, 0, -1):
        if m in parallel:
            continue
        older = f"sprint/{m}"
        if git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{older}") and git(
            repo, "rev-list", "--count", f"{base}..{older}"
        ) not in ("", "0"):
            return older
    return base


def _branch_off(
    repo: Path, base: str, sprint: str, branch: str, parallel: Collection[int] = ()
) -> None:
    """`sprint` from `base` or an older unapproved sprint, then `branch` from it: never moved."""
    for name, start in ((sprint, _stack_on(repo, base, sprint, parallel)), (branch, sprint)):
        if not git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
            _git(repo, "branch", name, start)


def _into_sprint(repo: Path, sprint: str, branch: str) -> str | None:
    """`branch` merged into `sprint`, working tree and HEAD untouched: the full merge commit.

    None when `branch` has no commit `sprint` lacks.
    """
    for name in (sprint, branch):
        if not git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
            raise InvalidTransition(f"branch '{name}' does not exist")
    if _git(repo, "rev-list", "--count", f"{sprint}..{branch}") == "0":
        return None
    _merge_in_memory(repo, sprint, branch)
    return _git(repo, "rev-parse", f"refs/heads/{sprint}")  # full: a short one can read as a number


def _merge(repo: Path, base: str, branch: str) -> str:
    """`git merge --no-ff branch` into `base`, locally.

    On `base`: a normal merge, refused with tracked changes; a failed one puts the repo back.
    Anywhere else: the merge commit is made without touching the working tree or HEAD.
    """
    for name in (base, branch):
        if not git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
            raise InvalidTransition(f"{repo}: branch '{name}' does not exist")
    if _git(repo, "branch", "--show-current") != base:
        return _merge_in_memory(repo, base, branch)
    # Untracked files are not changes; git itself refuses if one would be overwritten.
    if changed := _git(repo, "diff", "--name-only", "HEAD").splitlines():
        raise InvalidTransition(f"{repo}: uncommitted changes in {', '.join(changed)}")
    try:
        _git(repo, "merge", "--no-ff", "--no-edit", branch)
    except InvalidTransition as exc:
        files = _git(repo, "diff", "--name-only", "--diff-filter=U").splitlines()
        # A hook or a missing git identity also stops a merge halfway, with no conflict.
        if git(repo, "rev-parse", "--verify", "--quiet", "MERGE_HEAD"):
            _git(repo, "merge", "--abort")
        if not files:
            raise  # not a conflict: git's own message says why
        raise MergeConflict(
            f"merge {branch}: conflict in {', '.join(files)}; merge aborted", files
        ) from exc
    return _git(repo, "rev-parse", "--short", "HEAD")


def _merge_in_memory(repo: Path, base: str, branch: str) -> str:
    """`base` is not checked out here: merge-tree + commit-tree, then move `base` only.

    No hooks run, as with any commit made without a working tree.
    """
    worktrees = _git(repo, "worktree", "list", "--porcelain").splitlines()
    if f"branch refs/heads/{base}" in worktrees:
        raise InvalidTransition(f"{repo}: '{base}' is checked out in another worktree; merge there")
    old = _git(repo, "rev-parse", f"refs/heads/{base}")
    result = subprocess.run(
        ["git", "merge-tree", "--write-tree", "--name-only", "--no-messages", base, branch],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    lines = result.stdout.splitlines()
    if result.returncode == 1:
        files = list(dict.fromkeys(f for f in lines[1:] if f))
        raise MergeConflict(
            f"merge {branch}: conflict in {', '.join(files)}; nothing merged", files
        )
    if result.returncode:
        raise InvalidTransition(f"git merge-tree: {(result.stderr or result.stdout).strip()}")
    into = "" if base in ("main", "master") else f" into {base}"
    message = f"Merge branch '{branch}'{into}"
    commit = _git(repo, "commit-tree", lines[0], "-p", old, "-p", branch, "-m", message)
    _git(repo, "update-ref", "-m", f"merge {branch}", f"refs/heads/{base}", commit, old)
    return commit[:7]
