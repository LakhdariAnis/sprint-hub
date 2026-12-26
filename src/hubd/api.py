import asyncio
import json
import logging
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlsplit

import frontmatter
from fastapi import FastAPI, Query, Request
from fastapi.responses import (
    FileResponse,
    JSONResponse,
    PlainTextResponse,
    Response,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, BeforeValidator, Field, StringConstraints, ValidationError
from pydantic_core import to_json
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

from hubd import (
    browser,
    client_report,
    doctor,
    fence,
    files,
    folders,
    phone,
    phone_files,
    phone_inbox,
    pictures,
    reminders,
    resources,
    room,
    service,
    session,
    syncthing,
    usage,
    windows,
    worktree,
)
from hubd.carry import Carrier, ClaudeFiles, FakeFiles
from hubd.chats import Chat, Chats, Full
from hubd.daemon import Hub, MergeConflict, NotFound, spec_text
from hubd.explainer import FILE as EXPLAINER_FILE
from hubd.explainer import Explainers
from hubd.graph import Graph, GraphifyGraph, Node, find, report_facts, top
from hubd.idle import HyprlandIdle
from hubd.importer import git
from hubd.init import PROJECTS
from hubd.internship import FakeInternship, FolderInternship, InternshipSource, Mail
from hubd.logins import Logins
from hubd.model import COLORS, DayPlan, Project, looks, one_line, pixels
from hubd.moves import Moves
from hubd.notify import Click, NotifySend
from hubd.runners.base import Unavailable
from hubd.runners.chat import PROJECTS as SESSIONS
from hubd.runners.chat import ChatEvent, ChatRunner, ClaudeChat
from hubd.runners.claude import ClaudeCodeRunner
from hubd.runners.fake import FakeChat
from hubd.screen import FakeShare, Screen, Share, Show, WayvncShare
from hubd.settings import (
    Current,
    Settings,
    has_comments,
    load_current,
    reason,
    save_settings,
)
from hubd.states import InvalidTransition
from hubd.step_report import MEDIA, media_file
from hubd.step_report import folder as report_folder
from hubd.step_report import read as report_in
from hubd.theme import FakeTheme, OmarchyTheme, ThemeSource
from hubd.theme import read as read_theme
from hubd.theme import watch as watch_theme
from hubd.transcript import Transcript, no_transcript, read_claude
from hubd.vault import vault_path

log = logging.getLogger(__name__)

HOST = "127.0.0.1"  # localhost only: the API has no auth
PORT = int(os.environ.get("HUBD_PORT", 8765))  # tests run a second hubd on another port
# shortcut: the built app is found next to the source, so it only runs from a source checkout.
WEB_DIST = Path(__file__).parents[2] / "web" / "dist"


class Changes(BaseModel):
    # Pasted lines are joined with spaces: the comment is one `comment:` field in the step file.
    comment: Annotated[str, BeforeValidator(one_line), Field(min_length=1)]
    # A `review: sprint` step: merge `sprint/<n>` into its branch before the rerun (808).
    whole: bool = False


class ReportText(BaseModel):
    text: str


class Approve(BaseModel):
    own_hours: float | None = Field(None, ge=0, allow_inf_nan=False)


class Close(Approve):
    """Anis's own hours of the sprint, not tied to a step."""


class OwnTime(BaseModel):
    project: str
    hours: float


class Clock(BaseModel):
    at: datetime | None = None  # None: the wall clock again


class RunEnded(BaseModel):
    session_id: str
    step: str


class RunWaiting(RunEnded):
    kind: Literal["turn", "permission", "idle"]
    background: bool = False  # a turn: work goes on that wakes Claude up again (1206)
    transcript: str | None = None  # a turn: the session's file, it grows while Claude works


class HookAsks(RunEnded):
    since: float | None = None  # the hook that listens while a chat is open: when it started
    working: bool = False  # Claude ran tools: no permission prompt is open


class HookTook(RunEnded):
    ids: list[str]


class HookPermission(RunEnded):
    agent: str | None = None  # a subagent asks
    over: bool = False  # no question: what this Claude asked was answered in the terminal
    request: str = ""
    tool: str = ""
    input: dict = {}
    folder: str = ""


class DemoRoom(BaseModel):
    free: float | None = None  # None: no step waits for room


class ProfileChoice(BaseModel):
    choice: Literal["auto", "away", "laptop"]


class Presence(BaseModel):
    window: str
    focused: bool
    chat: str | None = None  # the chat the window shows, if any


class NewChat(BaseModel):
    project: str | None = None  # none: a plain chat in `chats/scratch/` of the vault
    sprint: int | None = None  # with a project: its context is told to Claude (606)
    step: str | None = None
    folder: str | None = None  # or any folder of the PC, `~/…` or from `/` (1611c)
    model: Literal["opus", "sonnet", "haiku"]
    effort: Literal["low", "medium", "high", "xhigh", "max"]  # `claude --effort`
    account: str | None = None  # none: that of its project, `claude` without one (1708)


class ChatChange(BaseModel):
    title: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
        | None
    ) = None
    open: bool | None = None  # false: out of the sidebar (`x`); the vault keeps the chat
    model: Literal["opus", "sonnet", "haiku"] | None = None
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None = None


class ParallelSprint(BaseModel):
    sprint: int = Field(ge=1)
    on: bool


class ProjectChange(BaseModel):
    workspace: int | None = Field(None, ge=2, le=9)  # None: its runs open anywhere
    account: str | None = None  # one of `accounts` in hub.toml; only the fields sent are changed
    archived: bool | None = None
    graph: bool | None = None
    type: Literal["ml", "app", "robotics", "report"] | None = None
    parallel: ParallelSprint | None = None  # one sprint's `parallel` mark on or off (1204)
    color: Literal[COLORS] | None = None  # null: back to the default, as `short`
    short: Annotated[str, StringConstraints(pattern=r"^\p{L}{1,2}$")] | None = None


class Bulk(BaseModel):
    count: int = Field(ge=1, le=50)
    sprint: int | None = None  # None: the lowest sprint with a todo step


class PermissionAnswer(BaseModel):
    answer: Literal["allow", "deny", "chat"]  # chat: Allow for this chat


class TrackerEdit(BaseModel):
    """Only the fields sent change. `company` + `role` key the row: the file may have changed."""

    company: str
    role: str
    status: str | None = None  # one already in the file
    chance: str | None = None
    follow_up_date: Annotated[str, StringConstraints(pattern=r"^(\d{4}-\d{2}-\d{2})?$")] | None = (
        None  # "" clears it
    )
    notes: Annotated[str, BeforeValidator(one_line)] | None = None


class NewAccount(BaseModel):
    name: str
    folder: str | None = None  # one that is there already; None: hubd makes `~/.claude-<name>`
    like: str | None = None  # whose skills and settings it gets; null: none, else `Logins.like`


class AccountLook(BaseModel):
    """Only the fields sent change; null takes one away."""

    title: str | None = None
    color: str | None = None


class MoveTo(BaseModel):
    account: str  # one of `session.homes`, `Moves.ask` says it when not


class Message(BaseModel):
    text: Annotated[str, StringConstraints(pattern=r"\S")]  # not empty, not only spaces


def _json(data: list | dict) -> Response:
    """The same JSON as FastAPI's own, without its walk over every value: for the big answers."""
    return Response(to_json(data), media_type="application/json")


def create_app(
    hub: Hub | None = None,
    demo: bool = False,
    theme: ThemeSource | None = None,
    reminder_hour: int | None = None,
    current: Current | None = None,
    chat: Callable[[ChatEvent], ChatRunner] = FakeChat,
    transcript: Transcript = no_transcript,
    phone_key: Path | None = None,
    sessions: Path | None = None,
    pc: resources.Read | None = None,
    share: Share | None = None,
    show_report: Callable[[str, Path, str], None] | None = None,
    carrier: Carrier | None = None,
) -> FastAPI:
    """`reminder_hour` set: send deadline reminders (only `hubd serve`, never tests or demo).

    `chat` makes the chat runner: FakeChat unless `hubd serve` passes ClaudeChat. `transcript`
    reads a restarted chat's turns back: `hubd serve` passes `read_claude`. `phone_key`: the file
    of `hubd phone pair`; None accepts no tap. `sessions`: Claude's session files, for the step
    chats on the phone; None writes none. `pc` reads what the PC and its runs take
    (`resources.read`); None: not measured. `share` shows the PC's screen on the phone; None: a
    fake that shows nothing. `show_report` opens a report in the browser (`browser.open_report`);
    None: a stand-in that opens nothing and keeps what it was asked. `carrier` makes a chat go on in
    another Claude account (`carry.ClaudeFiles`); None: a fake that touches no file of Claude.
    """
    theme = theme or FakeTheme()
    opened: list[str] = []  # the titles the stand-in was asked to show
    show_report = show_report or (lambda text, base, title: opened.append(title))
    # hub.toml as hubd runs with it; `hour` is the live reminder hour, read by the reminder loop.
    current = current or (load_current(hub.vault / "hub.toml") if hub else Current(Settings()))
    hour = [reminder_hour]
    if hub:
        hub.limits = current.settings

    def popup(key: tuple[str, str], title: str, body: str, on_click: Click) -> bool:
        return current.settings.notify_waiting and hub.popup(key, title, body, on_click)

    def workspace(project: str) -> int | None:
        return p.workspace if (p := hub.index.projects.get(project)) else None

    def account(project: str) -> str:
        return p.account if (p := hub.index.projects.get(project)) else "claude"

    def graph(project: str) -> Path | None:
        p = hub.index.projects.get(project)
        return hub.graph.where(project) if p and p.graph else None

    def told(chat: Chat) -> str:
        return phone_files.chat_rules(hub, chat)

    def check_folder(folder: Path, account: str) -> None:
        if folders.check(str(folder), hub.home, hub.vault) != folder:
            raise NotFound(f"{hub.tilde(folder)} is a link to another folder now")
        if why := folders.untrusted(folder, hub.home, account):
            raise NotFound(why)

    chats = (
        Chats(
            chat,
            hub.emit,
            hub.vault,
            hub.context,
            transcript,
            popup,
            workspace,
            account,
            graph,
            told,
            check_folder,
        )  # fmt: skip
        if hub
        else None
    )
    if hub:
        hub.chat_accounts = lambda: {chats.account_of(c) for c in chats.chats.values() if c.open}
    moves = Moves(hub, chats, carrier or FakeFiles(sessions=sessions)) if hub else None
    logins = Logins(hub, chats, current) if hub else None
    explainers = Explainers(chat, hub.emit, hub.weakspots) if hub else None
    reports = client_report.Reports(chat, hub.emit) if hub else None

    def jobs() -> dict[str, tuple[str, str]]:
        return {
            i: (job.project, name)
            for name, of in (("explainer", explainers), ("client report", reports))
            for i, job in of.jobs.items()
        }

    monitor = resources.Monitor(hub, chats, pc, jobs) if hub else None
    screen = Screen(hub, share or FakeShare()) if hub else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if hub is None:
            yield
            return
        chats.restore({p: hub.repo(p) for p in hub.index.projects}, hub.limits.places)
        stop = asyncio.Event()
        tasks = [asyncio.create_task(hub.watch(stop)), asyncio.create_task(chats.loop(stop))]
        tasks.append(asyncio.create_task(hub.bulk_loop(stop)))
        tasks.append(asyncio.create_task(hub.profile_loop(stop)))
        tasks.append(asyncio.create_task(hub.message_loop(stop)))
        tasks.append(asyncio.create_task(hub.account_loop(stop)))
        tasks.append(asyncio.create_task(hub.usage_loop(stop)))
        tasks.append(asyncio.create_task(moves.loop(stop)))
        tasks.append(asyncio.create_task(monitor.loop(stop)))
        done = hub.bulk_path.with_name("phone.json") if hub.bulk_path else None
        writer = phone.Writer(
            hub,
            lambda: current.settings.phone,
            phone_key,
            done,
            sessions,
            theme,
            chats,
            monitor,
            screen,
            moves,
        )
        tasks.append(asyncio.create_task(writer.loop(stop)))
        tasks.append(asyncio.create_task(screen.loop(stop)))
        if isinstance(theme, OmarchyTheme):  # FakeTheme (demo, tests) never changes
            tasks.append(asyncio.create_task(watch_theme(theme, hub.emit, stop)))
            tasks.append(asyncio.create_task(windows.loop(stop)))  # the real desktop only
        if reminder_hour is not None:
            path = reminders.state_path()
            tasks.append(asyncio.create_task(reminders.loop(hub, path, lambda: hour[0], stop)))
        yield
        stop.set()
        try:
            await screen.turn_off("hubd stops")
        except Exception:  # the chats still have to close; its pipe goes with hubd and ends it
            log.exception("screen: not turned off")
        await asyncio.gather(*tasks)
        await chats.close_all()
        await explainers.close_all()
        await reports.close_all()
        await hub.close()

    app = FastAPI(title="hubd", lifespan=lifespan)
    app.add_middleware(OnlyHere)
    app.state.chats = chats  # tests reach the idle check through it
    app.state.explainers = explainers
    app.state.reports = reports
    app.state.moves = moves
    app.state.monitor = monitor
    app.state.screen = screen

    @app.exception_handler(InvalidTransition)
    async def conflict(_: Request, exc: InvalidTransition) -> JSONResponse:
        return JSONResponse({"detail": exc.reason}, status_code=409)

    @app.exception_handler(MergeConflict)
    async def merge_conflict(_: Request, exc: MergeConflict) -> JSONResponse:
        return JSONResponse({"detail": exc.reason, "files": exc.files}, status_code=409)

    @app.exception_handler(Full)
    async def full(_: Request, exc: Full) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=409)

    @app.exception_handler(NotFound)
    async def not_found(_: Request, exc: NotFound) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(Unavailable)
    async def unavailable(_: Request, exc: Unavailable) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.get("/health")
    def health() -> dict:
        body = {"ok": True, "version": version("hubd"), "demo": demo}
        if hub:  # the app says to run `hubd init` when there is no vault
            body |= {"vault": str(hub.vault), "vault_found": (hub.vault / "projects").is_dir()}
        return body

    @app.get("/theme")
    def get_theme() -> dict:
        return read_theme(theme)[0]  # read per request: the next reload picks up a theme switch

    if hub is None:
        return _with_web(app)

    @app.get("/projects")
    def projects() -> list[dict]:
        shown = looks(hub.index.projects)
        return [
            {
                "id": k,
                **p.model_dump(mode="json"),
                # The result every client shows; `*_set` is what project.md says.
                "color": shown[k][0],
                "short": shown[k][1],
                "color_set": p.color,
                "short_set": p.short,
                "icon": pixels(k, p),
                "repo_missing": hub.repo_missing(k),
                "graph_status": hub.graphs.get(k) if p.graph else None,
            }
            for k, p in hub.index.projects.items()
        ]

    @app.post("/projects/{project}/focus")
    async def focus_project(project: str) -> dict:
        return {"workspace": await hub.focus(project)}

    @app.patch("/projects/{project}")
    async def change_project(project: str, body: ProjectChange) -> dict:
        if "workspace" in body.model_fields_set:
            await hub.set_workspace(project, body.workspace)
        if body.account:
            await hub.set_account(project, body.account)
        if body.archived is not None:
            await hub.set_archived(project, body.archived)
        if body.graph is not None:
            await hub.set_graph(project, body.graph)
        if body.type:
            await hub.set_type(project, body.type)
        if body.parallel:
            await hub.set_parallel(project, body.parallel.sprint, body.parallel.on)
        for name in ("color", "short"):
            if name in body.model_fields_set:
                await hub.set_look(project, name, getattr(body, name))
        p = hub.index.projects[project]
        return (
            {
                "workspace": p.workspace,
                "account": p.account,
                "archived": p.archived,
                "graph": p.graph,
                "type": p.type,
            }
            | body.model_dump(include=body.model_fields_set & {"color", "short"})
            | ({"parallel": p.parallel} if body.parallel else {})
        )

    def node_json(n: Node) -> dict:
        return {"id": n.id, "label": n.label, "file": n.file, "line": n.line,
                "group": n.group, "degree": n.degree}  # fmt: skip

    def project_graph(project: str) -> Graph:
        """The project's graph; 404 with the reason when it is off, 503 when it is not usable."""
        settings = hub.index.projects.get(project)
        if settings is None:
            raise NotFound(f"no project {project}")
        if not settings.graph:
            raise NotFound(f"{project} has no graph: turn it on in its project settings")
        status = hub.graphs.get(project) or {}
        if status.get("state") == "failed":
            raise Unavailable(f"the last graph build failed: {status['reason']}")
        if (graph := hub.graph.load(project)) is None:
            raise Unavailable(hub.graph.reason(project) or "no graph built yet")
        return graph

    @app.get("/projects/{project}/graph")
    async def project_graph_json(project: str) -> dict:
        graph = project_graph(project)
        repo = hub.repo(project)
        head = await asyncio.to_thread(git, repo, "rev-parse", "HEAD") if repo else ""
        return {
            "nodes": [node_json(n) for n in graph.nodes],
            "links": [asdict(e) for e in graph.links],
            "groups": [{"id": k, "name": v} for k, v in graph.groups.items()],
            "commit": graph.commit,
            "built_at": graph.built_at,
            "stale": bool(graph.commit and head and graph.commit != head),
        }

    def known(graph: Graph, *ids: str) -> None:
        for i in ids:
            if all(n.id != i for n in graph.nodes):
                raise NotFound(f"no node {i} in the graph")

    @app.get("/projects/{project}/graph/affected")
    async def graph_affected(
        project: str, node: str, depth: Annotated[int, Query(ge=1, le=5)] = 2
    ) -> dict:
        known(project_graph(project), node)
        found = await asyncio.to_thread(hub.graph.affected, project, node, depth)
        return {"node": node, "affected": [{"id": i, "relation": r} for i, r in found]}

    @app.get("/projects/{project}/graph/path")
    async def graph_path(project: str, from_: Annotated[str, Query(alias="from")], to: str) -> dict:
        known(project_graph(project), from_, to)
        return {"path": await asyncio.to_thread(hub.graph.path, project, from_, to)}

    @app.get("/projects/{project}/graph/report")
    async def graph_report(project: str) -> dict:
        graph = project_graph(project)
        cycles, unread = report_facts(await asyncio.to_thread(hub.graph.report, project))
        return {
            # like graphify's report: no library (no file) and no file node, only code inside files
            "god_nodes": [
                node_json(n)
                for n in top(
                    [n for n in graph.nodes if n.file and n.label != Path(n.file).name], 10
                )
            ],
            "cycles": cycles,
            "groups": [
                {"id": k, "name": v, "size": len(ns),
                 "top": [node_json(n) for n in top(ns, 4)]}
                for k, v in graph.groups.items()
                if (ns := [n for n in graph.nodes if n.group == k])
            ],
            "unread": unread,
        }  # fmt: skip

    @app.get("/projects/{project}/graph/find")
    def graph_find(project: str, q: str = "") -> dict:
        return {"nodes": [node_json(n) for n in find(project_graph(project), q)]}

    def internship() -> InternshipSource:
        """The `type: internship` project's folder; 404 when there is none (1002)."""
        found = [(k, p) for k, p in hub.index.projects.items() if p.type == "internship"]
        if not found:
            raise NotFound("no internship project: set `type: internship` in its project.md")
        if hub.internship:  # the demo's FakeInternship
            return hub.internship
        name, p = found[0]
        if p.path is None:
            raise NotFound(f"{name} has no `path:` in its project.md")
        return FolderInternship(hub.vault / p.path.expanduser())

    @app.get("/internship/mails")
    async def internship_mails() -> list[dict]:
        """Every mail without its body (the one-mail route has it)."""
        mails = await asyncio.to_thread(internship().mails)
        return [{k: v for k, v in asdict(m).items() if k != "body"} for m in mails]

    @app.get("/internship/mails/{folder}/{file:path}")
    async def internship_mail(folder: str, file: str) -> dict:
        """`file` is `name.md` or `followups/name.md`."""
        if (mail := await asyncio.to_thread(internship().mail, folder, file)) is None:
            raise NotFound(f"no mail {folder}/{file}")
        return asdict(mail)

    @app.get("/internship/tracker")
    async def internship_tracker() -> dict:
        return asdict(await asyncio.to_thread(internship().tracker))

    writes = asyncio.Lock()  # one internship write at a time: each reads, then rewrites a file

    @app.patch("/internship/tracker/{row}")
    async def internship_edit(row: int, body: TrackerEdit) -> dict:
        changes = body.model_dump(exclude_none=True, exclude={"company", "role"})
        async with writes:
            edited = await asyncio.to_thread(
                internship().edit, row, body.company, body.role, changes
            )
        hub.emit({"type": "internship"})  # the screens refetch
        return asdict(edited)

    async def move(how: Callable[[str], Mail | None], file: str) -> dict:
        async with writes:
            mail = await asyncio.to_thread(how, file)
        if mail is None:
            raise NotFound(f"no mail {file}")
        hub.emit({"type": "internship"})
        return asdict(mail)

    @app.post("/internship/mails/{file:path}/checked")
    async def internship_checked(file: str) -> dict:
        """`file` is `name.md` or `followups/name.md`, in `to-check/`."""
        return await move(internship().check, file)

    @app.post("/internship/mails/{file:path}/sent")
    async def internship_sent(file: str) -> dict:
        """Anis ran the send command; hubd never sends mail and never runs it."""
        return await move(internship().sent, file)

    @app.get("/internship/searches")
    async def internship_searches() -> list[dict]:
        return [asdict(s) for s in await asyncio.to_thread(internship().searches)]

    @app.get("/internship/searches/prompt")
    async def internship_search_prompt() -> dict:
        """The prompt `r` copies for claude.ai (1115)."""
        return {"prompt": await asyncio.to_thread(internship().search_prompt)}

    @app.get("/internship/replies")
    async def internship_replies() -> dict:
        """The check-replies suggestions (1008), and a line and error per broken file."""
        return asdict(await asyncio.to_thread(internship().replies))

    @app.post("/internship/replies/step")
    async def internship_replies_step(day: date | None = None) -> dict:
        """`day`'s (default today's) check-replies step, made from the template once a day (1008).
        Tomorrow asks for the day it plans (1010), so its card lists the step."""
        return (await hub.replies_step(day or date.today())).model_dump(mode="json")

    async def answer(reply_id: str, confirm: bool) -> dict:
        async with writes:
            reply = await asyncio.to_thread(internship().answer, reply_id, confirm)
        if reply is None:
            raise NotFound(f"no reply {reply_id}")
        hub.emit({"type": "internship"})
        return asdict(reply)

    @app.post("/internship/replies/{reply_id}/confirm")
    async def internship_confirm(reply_id: str) -> dict:
        """The suggested status (and follow-up date) goes into the tracker row."""
        return await answer(reply_id, True)

    @app.post("/internship/replies/{reply_id}/skip")
    async def internship_skip(reply_id: str) -> dict:
        return await answer(reply_id, False)

    @app.get("/projects/{project}/steps", response_model=None)
    def project_steps(project: str) -> Response:
        if project not in hub.index.projects:
            raise NotFound(f"no project {project}")
        return _json([hub.step_json(e) for e in hub.index.steps if e.project == project])

    @app.get("/steps/{project}/{step_id}")
    def step(project: str, step_id: str) -> dict:
        entry = hub.entry(project, step_id)
        return {
            **hub.step_json(entry),
            "spec": spec_text(entry),
            "path": str(entry.path),
            "command_model": hub.command_model(entry),
            "base": hub.index.projects[project].base,
        }

    @app.get("/steps/{project}/{step_id}/diffstat")
    async def diffstat(project: str, step_id: str) -> dict:
        return {"stat": await hub.diffstat(project, step_id)}

    @app.get("/steps/{project}/{step_id}/diff")
    async def step_diff(project: str, step_id: str) -> dict:
        return await hub.step_diff(project, step_id)

    @app.get("/steps/{project}/{step_id}/report")
    async def step_report(project: str, step_id: str) -> dict:
        """Its text, `source` (which file it is), `at`, and the media by name (1105)."""
        return await hub.report(project, step_id)

    @app.post("/steps/{project}/{step_id}/report/open", status_code=204)
    async def open_report(project: str, step_id: str) -> None:
        """Show that report as a page in the browser (1704). Only one hubd lists: never a path."""
        found = await hub.report(project, step_id)
        where = report_folder(hub.vault, project, step_id)
        title = f"{project} {step_id} · report"
        await asyncio.to_thread(show_report, found["text"], where, title)

    @app.get("/steps/{project}/{step_id}/media/{name}")
    def step_media(project: str, step_id: str, name: str) -> FileResponse:
        """A picture or video of its report folder; FileResponse answers range requests (seek)."""
        return media_of(hub.report_media(project, step_id, name))

    def media_of(path: Path) -> FileResponse:
        # A rerun writes the same names again: the browser asks each time.
        headers = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"}
        return FileResponse(path, media_type=MEDIA[path.suffix.lower()], headers=headers)

    def file_of(where: Path, name: str) -> FileResponse:
        """A file Claude made. Only a picture, a video and a PDF open in the page's own address:
        any other, such as a web page, could act as sprint-hub there, so it is a download."""
        if (path := files.find(hub.vault, where, name)) is None:
            raise NotFound(f"no file {name}")
        kind = {**MEDIA, ".pdf": "application/pdf"}.get(path.suffix.lower())
        return FileResponse(
            path,
            media_type=kind or "application/octet-stream",
            filename=name,
            content_disposition_type="inline" if kind else "attachment",
            headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
        )

    @app.get("/steps/{project}/{step_id}/files")
    def step_files(project: str, step_id: str) -> list[dict]:
        """The files Claude made for Anis (1608); `why`: this one is only on the laptop."""
        made = files.made(hub.vault, hub.step_files(project, step_id))
        return files.view(made, hub.left_out)

    @app.get("/steps/{project}/{step_id}/files/{name}")
    def step_file(project: str, step_id: str, name: str) -> FileResponse:
        return file_of(hub.step_files(project, step_id), name)

    def chat_folder(chat_id: str) -> Path:
        return files.of_chat(hub.vault, chats.get(chat_id).id)

    @app.get("/chats/{chat_id}/files")
    def chat_files(chat_id: str) -> list[dict]:
        """Without its report, which has a place of its own (1705)."""
        return files.view(files.to_send(files.made(hub.vault, chat_folder(chat_id))), hub.left_out)

    @app.get("/chats/{chat_id}/files/{name}")
    def chat_file(chat_id: str, name: str) -> FileResponse:
        return file_of(chat_folder(chat_id), name)

    @app.get("/chats/{chat_id}/report")
    async def chat_report(chat_id: str) -> dict:
        """As that of a step; a chat has it as soon as Claude wrote one (1705)."""
        found = await asyncio.to_thread(report_in, chat_folder(chat_id), None, chat_id)
        if found is None:
            raise NotFound("no report of this chat")
        return found

    @app.post("/chats/{chat_id}/report/open", status_code=204)
    async def open_chat_report(chat_id: str) -> None:
        found = await chat_report(chat_id)
        title = f"{chats.get(chat_id).title or 'Chat'} · report"
        await asyncio.to_thread(show_report, found["text"], chat_folder(chat_id), title)

    @app.get("/chats/{chat_id}/media/{name}")
    def chat_media(chat_id: str, name: str) -> FileResponse:
        if (path := media_file(chat_folder(chat_id), name)) is None:
            raise NotFound(f"no media {name} in the report of this chat")
        return media_of(path)

    @app.get("/pictures/{folder}/{name}")
    def picture(folder: str, name: str) -> FileResponse:
        """A picture that Anis sent from the phone (1513)."""
        path = hub.pictures / folder / name
        if not pictures.OURS.fullmatch(f"{folder}/{name}") or not path.is_file():
            raise NotFound("this picture is not kept any more")
        headers = {"X-Content-Type-Options": "nosniff"}
        return FileResponse(path, media_type=MEDIA[path.suffix], headers=headers)

    @app.get("/today")
    def today() -> dict[str, list[dict]]:
        return {k: [hub.step_json(e) for e in v] for k, v in hub.today().items()}

    @app.get("/now", response_model=None)
    def now() -> Response:
        return _json(hub.now_view())

    @app.get("/days/{day}")
    def get_day(day: date) -> dict:
        return hub.day(day)

    @app.put("/days/{day}", response_model=None)
    async def put_day(day: date, body: dict) -> JSONResponse | dict:
        try:
            plan = DayPlan.model_validate(body | {"date": day})
        except ValidationError as exc:  # nothing written
            return JSONResponse({"detail": reason(exc)}, status_code=422)
        return await hub.save_day(plan)

    @app.post("/days/{day}/start")
    async def start_day(day: date) -> dict:
        return await hub.start_day(day)

    @app.post("/days/{day}/stop")
    async def stop_day(day: date) -> dict:
        return await hub.stop_day(day)

    @app.post("/days/{day}/lanes/{project}/pause")
    async def pause_lane(day: date, project: str) -> dict:
        return await hub.pause_lane(day, project)

    @app.get("/days/{day}/strip")
    def day_strip(day: date) -> list[dict]:
        return hub.day_strip(day)

    @app.put("/days/{day}/own-time", response_model=None)
    async def put_own_time(day: date, body: OwnTime) -> JSONResponse | list[dict]:
        try:
            return await hub.set_own_time(day, body.project, body.hours)
        except ValidationError as exc:
            return JSONResponse({"detail": reason(exc)}, status_code=422)

    @app.get("/days/{day}/candidates")
    def day_candidates(day: date) -> list[dict]:
        return hub.day_candidates(day)

    @app.get("/projects/{project}/eta")
    def project_eta(project: str) -> dict:
        return hub.eta(project)

    @app.get("/projects/{project}/sprints/{number}/close")
    async def close_preview(
        project: str, number: int, own_hours: float | None = Query(None, ge=0, allow_inf_nan=False)
    ) -> dict:
        return asdict(await hub.close_sprint(project, number, own_hours))

    @app.post("/projects/{project}/sprints/{number}/close")
    async def close_sprint(project: str, number: int, body: Close | None = None) -> dict:
        own = body.own_hours if body else None
        return asdict(await hub.close_sprint(project, number, own, write=True))

    @app.get("/projects/{project}/sprints/{number}/approve")
    async def approve_sprint_preview(
        project: str, number: int, own_hours: float | None = Query(None, ge=0, allow_inf_nan=False)
    ) -> dict:
        return await hub.approve_sprint(project, number, own_hours)

    @app.post("/projects/{project}/sprints/{number}/approve")
    async def approve_sprint(project: str, number: int, body: Close | None = None) -> dict:
        own = body.own_hours if body else None
        return await hub.approve_sprint(project, number, own, write=True)

    @app.get("/projects/{project}/sprints/{number}/review")
    async def sprint_review(project: str, number: int) -> dict:
        return await hub.sprint_review(project, number)

    @app.get("/push")
    async def pushes() -> dict:
        return {"as_of": "the last fetch", "projects": await hub.pushes()}

    @app.post("/push")
    async def push_all() -> dict:
        return {"projects": await hub.push_all()}

    @app.post("/projects/{project}/push")
    async def push(project: str) -> dict:
        return await hub.push(project)

    @app.post("/projects/{project}/bulk")
    async def bulk_run(project: str, body: Bulk) -> dict:
        return await hub.bulk(project, body.count, body.sprint)

    @app.get("/projects/{project}/bulk")
    def bulk_status(project: str) -> dict:
        return hub.bulk_status(project)

    @app.get("/projects/{project}/bulk/sizes")
    async def bulk_sizes(project: str) -> dict:
        return hub.bulk_sizes(project)

    @app.delete("/projects/{project}/bulk")
    async def bulk_cancel(project: str, sprint: int | None = None) -> dict:
        return await hub.bulk_cancel(project, sprint)

    @app.get("/questions")
    def questions() -> list[dict]:
        return [
            {"project": e.project, "step": e.step.step, "title": e.step.title, "text": q.text}
            for e in hub.index.steps
            for q in e.questions
            if not q.answered
        ]

    @app.get("/deadlines")
    def deadlines(days: int = Query(7, ge=0)) -> list[dict]:
        today = date.today()
        return [
            {**d.model_dump(mode="json"), "overdue": d.date < today}
            for d in hub.deadlines(days, today)
        ]

    @app.get("/errors")
    def errors() -> list[dict]:
        return (
            [
                {"path": str(_relative(e.path, hub.vault)), "line": e.line, "message": e.message}
                for e in hub.index.errors
            ]
            + [{"path": str(theme.path), "line": None, "message": m} for m in read_theme(theme)[1]]
            + [  # a sprint table with a bad row still works: a warning, not a broken file
                {"path": str(e.path), "line": e.line, "message": e.message, "level": "warning"}
                for e in hub.sprint_tables()[1]
            ]
        )

    @app.get("/sync")
    def sync() -> dict:
        return {"conflicts": syncthing.conflicts(hub.vault)}

    @app.get("/doctor")
    def get_doctor() -> dict:
        return {
            "vault": str(hub.vault),
            "version": version("hubd"),
            "service": service.state(),
            "checks": doctor.report(hub.vault),
        }

    def settings_json() -> dict:
        path = hub.vault / "hub.toml"
        return {
            "path": str(path),
            **current.settings.model_dump(exclude={"accounts"}),  # `GET /accounts` has them
            "error": current.error,
            "comments": has_comments(path),
            "restart": [],  # all apply at once, see put_settings
        }

    @app.get("/settings")
    def get_settings() -> dict:
        return settings_json()

    @app.put("/settings", response_model=None)
    async def put_settings(body: dict) -> JSONResponse | dict:
        try:
            # What a page does not send stays: the Settings screen has no `phone`, and an older
            # page does not know the newest settings.
            # `accounts` has routes of its own: one that is in use must not go here.
            body.pop("accounts", None)
            new = Settings.model_validate(current.settings.model_dump() | body)
        except ValidationError as exc:  # nothing written
            return JSONResponse({"detail": reason(exc)}, status_code=422)
        save_settings(hub.vault / "hub.toml", new)
        current.settings, current.error = new, None
        before, hub.limits = hub.profile_view(), new
        hub.profile_changed(before)  # its GB
        if hour[0] is not None:
            hour[0] = new.reminder_hour  # the reminder loop reads it on its next check
        if hasattr(hub.runner, "terminal"):
            hub.runner.terminal = new.terminal  # the next start opens it
        return settings_json()

    @app.get("/usage")
    async def get_usage() -> list[dict]:
        return hub.usage_view()

    @app.get("/accounts")
    async def get_accounts() -> dict:
        """`like`: whose skills and settings a new one gets when `POST /accounts` names none.
        `comments`: hub.toml has some, and a change of the list loses them."""
        comments = has_comments(hub.vault / "hub.toml")
        return {"accounts": await logins.view(), "like": logins.like(), "comments": comments}

    @app.post("/accounts", status_code=201)
    async def add_account(body: NewAccount) -> dict:
        like = body.like if "like" in body.model_fields_set else logins.like()
        return await logins.add(body.name, body.folder, like)

    @app.patch("/accounts/{name}")
    async def change_account(name: str, body: AccountLook) -> dict:
        return await logins.change(name, body.model_dump(exclude_unset=True))

    @app.post("/accounts/{name}/login")
    async def login_account(name: str) -> dict:
        await logins.login(name)
        return {"ok": True}

    @app.delete("/accounts/{name}")
    async def remove_account(name: str) -> dict:
        """Out of the list only; `text` says where its folder stays. 409: who uses it."""
        return await logins.remove(name)

    @app.get("/resources")
    async def get_resources() -> dict | None:
        """The last numbers. For 30 seconds from now new ones follow as events, every 2 seconds:
        an open page asks again before that. None: nothing was measured yet."""
        monitor.look(resources.LAPTOP)
        return monitor.view

    @app.get("/profile")
    async def get_profile() -> dict:
        return hub.profile_view()

    @app.put("/profile")
    async def put_profile(body: ProfileChoice) -> dict:
        return hub.choose(body.choice)

    @app.get("/screen")
    async def get_screen() -> dict:
        """The share of this PC's screen with the phone. `on`: None when it is off."""
        return {"on": screen.view()}

    @app.post("/screen/off")
    async def screen_off() -> dict:
        await screen.turn_off("Anis, in the app on the PC")
        return {"on": screen.view()}

    @app.get("/events")
    async def events() -> StreamingResponse:
        async def stream() -> AsyncIterator[str]:
            with hub.subscribe() as queue:
                yield ": connected\n\n"  # subscribed: events from now on reach this client
                while True:
                    event = await queue.get()
                    yield f"event: {event['type']}\ndata: {json.dumps(event)}\n\n"

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/steps/{project}/{step_id}/start")
    async def start(project: str, step_id: str, fresh: bool = False) -> dict:
        return (await hub.start(project, step_id, fresh)).model_dump(mode="json")

    @app.post("/steps/{project}/{step_id}/looked")
    async def looked(project: str, step_id: str) -> dict:  # the Step page opened (Now's strip)
        hub.entry(project, step_id)
        hub.look(project)
        return {"ok": True}

    @app.post("/steps/{project}/{step_id}/checked")
    async def checked(project: str, step_id: str) -> dict:
        return (await hub.checked(project, step_id)).model_dump(mode="json")

    @app.delete("/steps/{project}/{step_id}/checked")
    async def unchecked(project: str, step_id: str) -> dict:
        return (await hub.unchecked(project, step_id)).model_dump(mode="json")

    @app.post("/steps/{project}/{step_id}/finish")
    async def finish(project: str, step_id: str) -> dict:
        return (await hub.finish(project, step_id)).model_dump(mode="json")

    @app.post("/steps/{project}/{step_id}/stop")
    async def stop_step(project: str, step_id: str) -> dict:
        return (await hub.stop(project, step_id)).model_dump(mode="json")

    @app.post("/steps/{project}/{step_id}/reopen")
    async def reopen(project: str, step_id: str) -> dict:
        return (await hub.reopen(project, step_id)).model_dump(mode="json")

    @app.post("/steps/{project}/{step_id}/move", status_code=202)
    async def move_step(project: str, step_id: str, body: MoveTo) -> dict:
        """As that of a chat; a `step` event says how it ends."""
        return moved(await moves.ask(body.account, project=project, step=step_id))

    @app.get("/moves/{move_id}")
    async def get_move(move_id: str) -> dict:
        """How a move goes; `command`: a chat from a terminal goes on there with it."""
        if (move := moves.all.get(move_id)) is None:
            raise NotFound(f"no move {move_id}")
        return moved(move)

    def moved(move: dict) -> dict:
        return {k: v for k, v in move.items() if k != "undo"}

    @app.post("/steps/{project}/{step_id}/message")
    async def step_message(project: str, step_id: str, body: Message) -> dict:
        return await hub.message(project, step_id, body.text)

    @app.post("/steps/{project}/{step_id}/reset")
    async def reset(project: str, step_id: str) -> dict:
        return (await hub.reset(project, step_id)).model_dump(mode="json")

    @app.post("/steps/{project}/{step_id}/done")
    async def mark_done(project: str, step_id: str) -> dict:
        return (await hub.mark_done(project, step_id)).model_dump(mode="json")

    @app.post("/steps/{project}/{step_id}/approve")
    async def approve(project: str, step_id: str, body: Approve | None = None) -> dict:
        step, commit = await hub.approve(project, step_id, body.own_hours if body else None)
        return {**step.model_dump(mode="json"), "commit": commit}

    @app.post("/steps/{project}/{step_id}/changes")
    async def changes(project: str, step_id: str, body: Changes) -> dict:
        return (await hub.request_changes(project, step_id, body.comment, body.whole)).model_dump(
            mode="json"
        )

    @app.post("/steps/{project}/{step_id}/tasks/{n}/tick")
    async def tick(project: str, step_id: str, n: int) -> dict:
        return hub.step_json(await hub.tick(project, step_id, n))

    if demo:

        @app.get("/demo/opened")
        def demo_opened() -> list[str]:
            return opened

        @app.get("/demo/notifications")
        def demo_notifications() -> list[dict[str, str]]:
            return hub.notifier.sent  # type: ignore[attr-defined]  # RecordingNotifier

        @app.post("/demo/screen")
        async def demo_screen(
            project: str = "", step: str = "", show: Show = "apart", app: str = ""
        ) -> dict:
            """Plays the tap on the phone. Nothing is shared: the demo has the fake."""
            if step:
                await screen.turn_on(project, step, show, "")
            elif show == "whole":
                await screen.whole("")
            else:
                await screen.open(app, "")
            return {"on": screen.view()}

        @app.post("/demo/room")
        async def demo_room(body: DemoRoom) -> dict:
            hub.ram = None if body.free is None else room.FakeRam(body.free)
            hub.freed.set()  # what waits is tried at once
            return hub.room_view()

        @app.post("/demo/clock")
        async def demo_clock(body: Clock) -> dict:
            """Move hubd's clock (e2e of the day flow, 911a): it goes on from `at`. A lane that
            waited for its shift starts at once, not on the next minute's check."""
            off = body.at - datetime.now() if body.at else None
            hub.now = (lambda: datetime.now() + off) if off else datetime.now
            await hub.check_bulk()
            hub._now_changed()
            return {"now": hub.now().isoformat(timespec="seconds")}

        def demo_internship() -> FakeInternship:
            assert isinstance(hub.internship, FakeInternship)
            return hub.internship

        @app.post("/demo/internship/reset")
        async def demo_internship_reset() -> dict:
            """The demo's internship folder back to the fixture (e2e of the flow, 1011a)."""
            async with writes:
                await asyncio.to_thread(demo_internship().reset)
            hub.emit({"type": "internship"})
            return {"ok": True}

        @app.post("/demo/internship/sent-log/{file:path}")
        async def demo_sent_log(file: str) -> dict:
            """Plays Anis running `send_mail.py --send`: its sent-log row, no move (1011a)."""
            async with writes:
                mail = await asyncio.to_thread(demo_internship().log_sent, file)
            if mail is None:
                raise NotFound(f"no {file} in to-send/")
            return {"ok": True}

    @app.post("/presence")
    async def presence(body: Presence) -> dict:  # on the loop: no race on `windows`
        chats.present(body.window, body.focused, body.chat)
        return {"ok": True}

    @app.post("/chats", response_model=None)
    async def new_chat(body: NewChat) -> JSONResponse | dict:
        project, folder = body.project, None
        if body.account is not None and (why := session.unknown(body.account)):
            return JSONResponse({"detail": why}, status_code=422)
        sprint, step = body.sprint, body.step
        if body.folder is not None:
            if project is not None:
                detail = "a chat has a project or a folder, one of the two"
                return JSONResponse({"detail": detail}, status_code=422)
            cwd, project = hub.chat_folder(body.folder)  # a project's repo is its chat
            folder, sprint, step = None if project else str(cwd), None, None
        elif project is None:
            cwd = hub.vault / "chats" / "scratch"
            cwd.mkdir(parents=True, exist_ok=True)
        elif project not in hub.index.projects:
            return JSONResponse({"detail": f"no project {project}"}, status_code=422)
        elif (cwd := hub.chat_dir(project)) is None or not cwd.is_dir():
            return JSONResponse({"detail": f"project {project} has no repo"}, status_code=422)
        context = await hub.context(project, sprint, step) if project else None
        chat = await chats.open(
            project,
            cwd,
            body.model,
            body.effort,
            context,
            sprint,
            step,
            folder=folder,
            account=body.account,
        )
        return {
            "id": chat.id,
            "context": context.json() if context else None,
            "project": project,
            "folder": folder,
        }

    @app.get("/folders")
    def list_folders(path: str = "") -> dict:
        """The folders that fit what is typed. Nothing typed: where the last chats ran, then
        the places of `hub.toml`."""
        if path:
            return {"folders": folders.listing(path, hub.home, hub.vault)}
        offered = [*chats.folders(), *(Path(p).expanduser() for p in hub.limits.places.values())]
        return {"folders": folders.suggest(offered, hub.home, hub.vault)}

    @app.get("/folders/pick")
    def pick_folder(path: str) -> dict:
        """The folder Anis chose, before he writes: why not, or whose chat it opens."""
        real, project = hub.chat_folder(path)
        return {"folder": str(real), "project": project}

    @app.get("/projects/{project}/context")
    async def chat_context(
        project: str, sprint: int | None = None, step: str | None = None
    ) -> dict:
        """What a new chat with these pills would be told: label, size, notes (the chip)."""
        return (await hub.context(project, sprint, step)).json()

    @app.get("/projects/{project}/explainer")
    async def read_explainer(project: str) -> dict:
        """The page and its frontmatter for the Explainer tab; `stale`: HEAD moved on (661)."""
        if project not in hub.index.projects:
            raise NotFound(f"no project {project}")
        writing = project in explainers.tasks
        path = hub.vault / "projects" / project / EXPLAINER_FILE
        if not path.is_file():
            return {"exists": False, "writing": writing}
        post = await asyncio.to_thread(frontmatter.load, path)
        repo = hub.repo(project)
        head = await asyncio.to_thread(git, repo, "rev-parse", "HEAD") if repo else ""
        commit = post.get("commit")
        return {
            "exists": True,
            "writing": writing,
            "text": post.content,
            "stale": bool(commit and head and commit != head),
            **{k: post.get(k) for k in ("written", "commit", "model", "type", "cost", "guessed")},
        }

    @app.post("/projects/{project}/explainer", status_code=202, response_model=None)
    async def write_explainer(project: str) -> JSONResponse | dict:
        """Claude writes `explainer.md` next to `project.md`; events say how it goes (660)."""
        if (p := hub.index.projects.get(project)) is None:
            raise NotFound(f"no project {project}")
        if not p.graph:
            raise NotFound(f"{project} has no graph: turn it on in its project settings")
        if (repo := hub.repo(project)) is None or not repo.is_dir():
            return JSONResponse({"detail": f"project {project} has no repo"}, status_code=422)
        if project in explainers.tasks:  # before the context is built: two fast POSTs
            raise InvalidTransition(f"an explainer of {project} is being written")
        context = await hub.context(project, None, None)
        folder = hub.vault / "projects" / project
        explainers.start(
            project, repo, folder, p.model, p.type, context.text, graph(project), p.account
        )
        return {"started": True}

    def work_project(project: str) -> tuple[Project, Path]:
        """The project and its vault folder; 404 when unknown, 409 when it has no `client:`."""
        if (p := hub.index.projects.get(project)) is None:
            raise NotFound(f"no project {project}")
        if not p.client:
            raise InvalidTransition(f"{project} has no client: set `client:` in its project.md")
        return p, hub.vault / "projects" / project

    @app.get("/projects/{project}/sprints/{number}/report")
    async def read_report(project: str, number: int) -> dict:
        """The client report of the sprint (811a): text, `written_at`, `edited`, the last cost."""
        p, folder = work_project(project)
        writing = project in reports.tasks
        path = client_report.path(folder, number)
        if not path.is_file():
            return {"exists": False, "writing": writing, "client": p.client}
        got = await asyncio.to_thread(client_report.read, path)
        return {"exists": True, "writing": writing, "client": p.client, "path": str(path), **got}

    @app.put("/projects/{project}/sprints/{number}/report")
    async def save_report(project: str, number: int, body: ReportText) -> dict:
        """Anis's edit of the written report (811b): the vault file takes the text."""
        _, folder = work_project(project)
        path = client_report.path(folder, number)
        if not path.is_file():
            raise NotFound(f"no client report of sprint {number} yet")
        if project in reports.tasks:
            raise InvalidTransition(f"a client report of {project} is being written")
        if not body.text.strip():
            raise InvalidTransition("the report is empty")
        await asyncio.to_thread(client_report.save, path, body.text)
        return {"saved": True, **await asyncio.to_thread(client_report.read, path)}

    @app.post("/projects/{project}/sprints/{number}/report", status_code=202)
    async def write_report(project: str, number: int, force: bool = False) -> dict:
        """Claude writes `reports/sprint-<n>.md` in one turn; `force`: Anis's edits are lost."""
        p, folder = work_project(project)
        if project in reports.tasks:  # before the review is read: two fast POSTs
            raise InvalidTransition(f"a client report of {project} is being written")
        path = client_report.path(folder, number)
        if not force and path.is_file():
            if (await asyncio.to_thread(client_report.read, path))["edited"]:
                raise InvalidTransition(
                    f"sprint-{number}.md was edited by hand: your edits are lost, send force"
                )
        review = await hub.sprint_review(project, number)  # 404, 409 when there is none
        reports.start(
            project, number, hub.repo(project), folder, p.model, p.client, review, p.account
        )
        return {"started": True}

    @app.get("/chats")
    def list_chats() -> list[dict]:
        return chats.listing()

    @app.get("/chats/{chat_id}")
    async def get_chat(chat_id: str) -> dict:
        return chats.json(await chats.load(chat_id))

    @app.patch("/chats/{chat_id}")
    async def change_chat(chat_id: str, body: ChatChange) -> dict:
        chat = await chats.edit(chat_id, body.title, body.open)
        if body.model or body.effort:
            chat = await chats.update(chat_id, body.model, body.effort)
        return chats.json(chat)

    @app.post("/chats/{chat_id}/message")
    async def message(chat_id: str, body: Message) -> dict:
        await chats.send(chat_id, body.text)
        return {"ok": True}

    @app.post("/chats/{chat_id}/permission/{request}")
    async def answer_permission(chat_id: str, request: str, body: PermissionAnswer) -> dict:
        chats.answer(chat_id, request, body.answer)
        return {"ok": True}

    @app.post("/chats/{chat_id}/move", status_code=202)
    async def move_chat(chat_id: str, body: MoveTo) -> dict:
        """The chat goes on in another account (1706), also one that was started in a terminal.
        `move` of the chat, and a `chat` event, say how it ends."""
        return moved(await moves.ask(body.account, chat=chat_id))

    @app.post("/chats/{chat_id}/stop")
    async def stop_chat(chat_id: str) -> dict:
        await chats.stop(chat_id)
        return {"ok": True}

    @app.post("/runs/ended")
    async def run_ended(body: RunEnded) -> dict:
        return (await hub.run_ended(body.session_id, body.step)).model_dump(mode="json")

    @app.post("/runs/waiting")
    async def run_waiting(body: RunWaiting) -> dict:  # on the loop: no race on `waited`
        if body.kind == "turn":
            over = await hub.run_stopped(
                body.session_id, body.step, body.background, body.transcript
            )
            given = hub.hook_messages(body.session_id, body.step)
            if given["ids"]:  # a message goes first: Claude goes on with it (1214)
                return {"sent": False, **given}
            if over:  # a bulk run's step ended (803) or goes on: no "Claude answered"
                return {"sent": False}
        notify = current.settings.notify_waiting  # Settings toggle, applies at once
        return {"sent": hub.run_waiting(body.session_id, body.step, body.kind, notify)}

    @app.post("/runs/messages")
    async def hook_messages(body: HookAsks) -> dict:
        return hub.hook_messages(body.session_id, body.step, body.since, body.working)

    @app.post("/runs/messages/took")
    async def hook_took(body: HookTook) -> dict:
        return {"took": hub.hook_took(body.session_id, body.step, body.ids)}

    @app.post("/runs/permission")
    async def hook_permission(b: HookPermission) -> dict:
        return hub.hook_permission(
            b.session_id, b.step, b.request, b.agent, b.tool, b.input, b.folder, b.over
        )

    return _with_web(app)


class OnlyHere:
    """Any web page open on this PC can send to 127.0.0.1, and one with a DNS trick can read what
    comes back. The API has no login, so only a page of this PC may use it."""

    HOSTS = ("127.0.0.1", "localhost", "testserver")  # the last one is FastAPI's test client

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = Headers(scope=scope)
            asked = [f"//{headers.get('host', '')}"]
            asked += [headers["origin"]] if "origin" in headers else []  # `null`: a page in a box
            if not all(_host(url) in self.HOSTS for url in asked):
                why = JSONResponse({"detail": "only a page of this PC may do this"}, 403)
                return await why(scope, receive, send)
        await self.app(scope, receive, send)


def _host(url: str) -> str | None:
    try:
        return urlsplit(url).hostname
    except ValueError:
        return None


def _with_web(app: FastAPI) -> FastAPI:
    """Serve the built Svelte app at `/`. Mounted last so the API routes match first."""
    if WEB_DIST.is_dir():
        app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
    else:

        @app.get("/", response_class=PlainTextResponse)
        def no_web() -> str:
            return "The web app is not built. Run: cd web && npm install && npm run build\n"

    return app


def _relative(path: Path, root: Path) -> Path:
    return path.relative_to(root) if path.is_relative_to(root) else path


def serve_app() -> FastAPI:
    """`hubd serve`: the real vault, Claude runner and chat, notify-send and Omarchy theme."""
    vault = vault_path()
    current = load_current(
        vault / "hub.toml"
    )  # a broken file: defaults, the Settings screen says why
    session.use(current.settings.folders(), Path.home())
    url = f"http://{HOST}:{PORT}"
    state = reminders.state_path().with_name("bulk.json")
    images = state.with_name("pictures")
    hub = Hub(
        vault,
        lambda _: ClaudeCodeRunner(current.settings.terminal, url, images=images),
        NotifySend(),
        projects=PROJECTS,
        graph=GraphifyGraph(),
        state=state,
        folders=worktree.ROOT,
        ram=room.read,
        disk=room.disk,
        idle=HyprlandIdle(),
        weigh=fence.weigh,
        home=Path.home(),
        limits_of=usage.read,
    )
    return create_app(
        hub,
        theme=OmarchyTheme(),
        reminder_hour=current.settings.reminder_hour,
        current=current,
        chat=lambda on_event: ClaudeChat(on_event, images=images),
        transcript=read_claude,
        phone_key=phone_inbox.KEY,
        sessions=SESSIONS,
        pc=lambda: resources.read(vault),
        share=WayvncShare(),
        show_report=browser.open_report,
        carrier=ClaudeFiles(),
    )
