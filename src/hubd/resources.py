"""What each step run and chat takes of this PC, and the PC itself (1602).

Runs and chats each have a systemd scope (`fence`): the kernel counts their CPU time and RAM there.
RAM is counted as `room` does it, so it agrees with "runs 6 of 9 GB". CPU is a part of the whole
PC, all cores: the difference between two samples.
"""

import asyncio
import logging
import os
import re
from collections import defaultdict
from collections.abc import Callable, Collection, Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from hubd import fence, room
from hubd.chats import Chats
from hubd.daemon import MINUTE, Hub

log = logging.getLogger(__name__)

PROC = Path("/proc")
SYS = Path("/sys/class")
CHIPS = ("coretemp", "k10temp", "zenpower")  # the CPU's own sensor: Intel, AMD, AMD
TICK = os.sysconf("SC_CLK_TCK")
PAGE = os.sysconf("SC_PAGE_SIZE")

LAPTOP, PHONE = 2.0, 10.0  # seconds between two looks while the page is open there
OPEN = {LAPTOP: 30.0, PHONE: 120.0}  # seconds one word of a page counts as "somebody looks"
GAP = 1.0  # seconds between the two samples CPU is counted from, at least
STALE = 15.0  # a sample older than this says nothing about "now"
TOP = 5  # processes named per run or chat
POINTS = timedelta(minutes=30)  # how far back the small lines go, one point a minute


@dataclass(frozen=True)
class Process:
    name: str
    ram: float  # GB of its own: what it shares with others is left out
    cpu: float  # seconds since it started


@dataclass
class Taken:
    """One scope."""

    session: str  # as `fence.short` has it
    ram: float | None  # GB
    cpu: float  # seconds of its programs, also of those that ended
    processes: dict[int, Process] = field(default_factory=dict)


@dataclass
class Sample:
    busy: float  # seconds all cores together worked since the PC started
    total: float  # and that they could have
    pc: dict  # the PC's numbers that need no second sample
    scopes: dict[str, Taken]


Read = Callable[[], Sample]


def read(folder: Path) -> Sample:
    """The PC and all runs and chats, now. `folder`: whose disk is shown."""
    scopes = {}
    for slice_ in {fence.SLICE, fence.CHATS}:
        for scope in (room.CGROUPS / slice_).glob("hub*.scope"):
            if (session := fence.session_of(scope.name)) and (taken := _taken(scope, session)):
                scopes[scope.name] = taken
    busy, total = _cores()
    return Sample(busy, total, _pc(folder), scopes)


def _taken(scope: Path, session: str) -> Taken | None:
    try:
        cpu = room.fields(scope / "cpu.stat")["usage_usec"] / 1e6
        pids = [int(pid) for pid in (scope / "cgroup.procs").read_text().split()]
    except (OSError, ValueError, KeyError):
        return None  # it just ended
    found = {pid: p for pid in pids if (p := _process(PROC / str(pid)))}
    return Taken(session, room.held(scope), cpu, found)


def _process(folder: Path) -> Process | None:
    """None: it ended while it was read."""
    try:
        said = (folder / "stat").read_text(errors="replace")
        size = (folder / "statm").read_text().split()
        # `pid (name) state …`: a name can have spaces and brackets.
        times = said.rpartition(")")[2].split()[11:13]
        ram = (int(size[1]) - int(size[2])) * PAGE / room.GB
        return Process(_name(folder, said), ram, sum(map(int, times)) / TICK)
    except (OSError, ValueError, IndexError):
        return None


def _name(folder: Path, said: str) -> str:
    """The program's file: `node`, `python`. Never what it calls itself, but for one word: npm puts
    the start of its command line there, and a command line can hold a password."""
    try:
        name = (folder / "exe").readlink().name.removesuffix(" (deleted)")
    except OSError:
        name = ""
    if not name or name[0].isdigit():  # Claude's file can be named after its version
        name = (re.split(r"[\s-]", said.partition("(")[2].rpartition(")")[0].strip()) or [""])[0]
    return re.sub(r"^(python)[\d.]+$", r"\1", name) or "?"


def _cores() -> tuple[float, float]:
    """Seconds the cores worked, and all their seconds; twice the same number when not known."""
    try:
        line = (PROC / "stat").read_text().partition("\n")[0]
        user, nice, system, idle, wait, *rest = map(int, line.split()[1:9])
    except (OSError, ValueError):
        return 0.0, 0.0
    busy = user + nice + system + sum(rest)
    return busy / TICK, (busy + idle + wait) / TICK


def _pc(folder: Path) -> dict:
    """`None`: this PC does not have it, or does not say."""
    try:
        memory = room.fields(room.MEMINFO)
        total = memory["MemTotal:"] * 1024 / room.GB
        used = total - memory["MemAvailable:"] * 1024 / room.GB
    except (OSError, ValueError, KeyError):
        total = used = None
    chips = {c: name for c in (SYS / "hwmon").glob("*") if (name := _text(c / "name"))}
    heat = [h for c, name in chips.items() if name in CHIPS and (h := _number(c / "temp1_input"))]
    fans = [f for c in chips for p in c.glob("fan*_input") if (f := _number(p)) is not None]
    power = [p for p in (SYS / "power_supply").glob("*") if _text(p / "scope") != "Device"]
    battery = [
        b
        for p in power
        if _text(p / "type") == "Battery" and (b := _number(p / "capacity")) is not None
    ]
    plugs = [_number(p / "online") for p in power if _text(p / "type") in ("Mains", "USB")]
    disk = room.disk(folder)
    return {
        "cores": os.cpu_count(),
        "ram": _round(used, 2),
        "ram_total": _round(total, 2),
        "heat": round(max(heat) / 1000) if heat else None,
        "fan": max(fans, default=None),
        "disk": round(disk[1], 1) if disk else None,
        "battery": battery[0] if battery else None,
        "plugged": any(plugs) if battery and plugs else None,
    }


def _text(path: Path) -> str | None:
    try:
        return path.read_text().strip()
    except (OSError, ValueError):
        return None


def _number(path: Path) -> int | None:
    text = _text(path) or ""
    return int(text) if text.lstrip("-").isdigit() else None


def _round(number: float | None, digits: int) -> float | None:
    return None if number is None else round(number, digits)


Who = tuple[str | None, str, str]  # project, kind, id


def compare(old: Sample, new: Sample, who: dict[str, Who]) -> tuple[float | None, dict[Who, dict]]:
    """CPU of the PC between the two in percent, and what each run or chat of `who` (session, as
    `fence.short` has it, -> which) took."""
    whole = new.total - old.total

    def percent(seconds: float) -> float | None:
        return round(100 * min(max(seconds, 0) / whole, 1), 1) if whole > 0 else None

    mine: dict[Who, list[tuple[Taken, Taken]]] = defaultdict(list)
    for name, taken in new.scopes.items():
        if key := who.get(taken.session):
            # One that is new since the old sample took all its CPU after it.
            mine[key].append((taken, old.scopes.get(name) or Taken(taken.session, None, 0)))
    out = {}
    for key, scopes in mine.items():
        rows = []
        for taken, was in scopes:
            for pid, p in taken.processes.items():
                before = was.processes.get(pid)
                rows.append((p, max(p.cpu - (before.cpu if before else 0), 0)))
        size = new.pc["ram_total"] or room.GB
        rows.sort(key=lambda r: r[0].ram / size + r[1] / max(whole, 1), reverse=True)
        programs = [{"name": p.name, "ram": round(p.ram, 2), "cpu": percent(s)} for p, s in rows]
        rams = [t.ram for t, _ in scopes if t.ram is not None]
        out[key] = {
            "ram": round(sum(rams), 2) if rams else None,
            "cpu": percent(sum(max(t.cpu - was.cpu, 0) for t, was in scopes)),
            "programs": [p for p in programs[:TOP] if p["ram"] or p["cpu"]],
        }
    return percent(new.busy - old.busy), out


@dataclass
class FakePc:
    """A made-up PC for the demo and tests: `sessions` says what runs, each takes the same as at
    the look before. Everything else takes 5.4 GB and 19 %."""

    sessions: Callable[[], Collection[str]]
    looks: int = 0

    PROGRAMS = (("python", 1.4, 0.19), ("claude", 0.9, 0.05), ("node", 0.4, 0.02))

    def __call__(self) -> Sample:
        self.looks += 1
        whole = 16.0 * self.looks  # 2 seconds of 8 cores at each look
        scopes = {}
        for n, session in enumerate(self.sessions(), 1):
            took = {
                pid: Process(name, ram / n, cpu / n * whole)
                for pid, (name, ram, cpu) in enumerate(self.PROGRAMS)
            }
            cpu = sum(p.cpu for p in took.values())
            scopes[session] = Taken(fence.short(session), 2.8 / n, cpu, took)
        ram = round(5.4 + sum(t.ram for t in scopes.values()), 2)
        pc = {"cores": 8, "ram": ram, "ram_total": 15.46, "heat": 64, "fan": 3800, "disk": 19.0}
        busy = 0.19 * whole + sum(t.cpu for t in scopes.values())
        return Sample(busy, whole, pc | {"battery": 81, "plugged": True}, scopes)


@dataclass
class _Point:
    at: datetime
    values: dict


class Monitor:
    """Measures while somebody looks, else once a minute. `read` None (tests): never."""

    def __init__(
        self,
        hub: Hub,
        chats: Chats,
        read: Read | None,
        jobs: Callable[[], dict[str, tuple[str, str]]] = dict,
    ):
        """`jobs`: the other Claudes of hubd, session -> (project, what it does)."""
        self.hub, self.chats, self.read, self.jobs = hub, chats, read, jobs
        self.view: dict | None = None  # as the screens get it; None: nothing measured yet
        self.until = dict.fromkeys(OPEN, 0.0)  # seconds between looks -> `hub.clock` it goes on to
        self.called = asyncio.Event()  # somebody looks who did not: measure now
        self.sample: tuple[float, Sample] | None = None  # and `hub.clock` when it was taken
        self.points: list[_Point] = []
        self.minute: tuple[float, Sample] | None = None  # the sample of the last point
        self.error = ""  # logged once

    def look(self, where: float) -> None:
        """A page with the numbers is open: on `LAPTOP` or on `PHONE`."""
        before = self.every()
        self.until[where] = self.hub.clock() + OPEN[where]
        if where < before:
            self.called.set()

    def open(self, where: float) -> bool:
        return self.hub.clock() < self.until[where]

    def every(self) -> float:
        """Seconds between two looks, as of now."""
        return min((w for w in self.until if self.open(w)), default=MINUTE)

    def _who(self) -> tuple[dict[str, Who], dict[Who, str]]:
        """Session -> the run or chat it is of, and the title of each that runs now."""
        who: dict[str, Who] = {}
        running: dict[Who, str] = {}
        on = {id(e) for e in self.hub._on()}
        for e in self.hub.index.steps:
            key = (e.project, "step", e.step.step)
            who |= {fence.short(r.session): key for r in e.step.runs}
            if id(e) in on:
                running[key] = e.step.title
        for c in self.chats.chats.values():
            key = who[fence.short(c.id)] = (c.project, "chat", c.id)
            if self.chats.live(c.id):
                running[key] = c.title
        for session, (project, what) in self.jobs().items():
            key = who[fence.short(session)] = (project, "job", what)
            running[key] = what
        return who, running

    async def measure(self) -> None:
        assert self.read
        now = self.hub.clock()
        if self.sample is None or now - self.sample[0] > STALE:
            self.sample = now, await asyncio.to_thread(self.read)
        if (left := GAP - (self.hub.clock() - self.sample[0])) > 0:
            await asyncio.sleep(left)
        old, now, new = self.sample[1], self.hub.clock(), await asyncio.to_thread(self.read)
        self.sample = now, new
        who, running = self._who()
        cpu, taken = compare(old, new, who)
        self._point(now, new, cpu)
        self.view = {
            "at": self.hub.now().astimezone().isoformat(timespec="seconds"),
            "pc": {"cpu": cpu, **new.pc},
            "line": {k: [p.values[k] for p in self.points] for k in ("cpu", "ram", "heat", "fan")},
            **self._projects(cpu, new.pc["ram"], taken, running),
        }
        self.hub.emit({"type": "resources", **self.view})

    def _point(self, now: float, new: Sample, cpu: float | None) -> None:
        """Once a minute a point of the small lines: its CPU is that of the whole minute."""
        at = self.hub.now()
        if self.minute is None or now - self.minute[0] >= MINUTE:
            if self.minute:
                cpu = compare(self.minute[1], new, {})[0]
            values = {"cpu": cpu, **{k: new.pc[k] for k in ("ram", "heat", "fan")}}
            self.points.append(_Point(at, values))
            self.minute = now, new
        # By the wall clock: a laptop that slept has no points of that time.
        self.points = [p for p in self.points if at - p.at < POINTS]

    def _projects(
        self,
        cpu: float | None,
        ram: float | None,
        taken: dict[Who, dict],
        running: dict[Who, str],
    ) -> dict:
        """Each project with its runs and chats, the most RAM first, and all the PC does beside."""
        nothing = {"ram": None, "cpu": None, "programs": []}  # it runs without a scope
        titles = {("step", e.project, e.step.step): e.step.title for e in self.hub.index.steps}
        groups: dict[str | None, list[dict]] = defaultdict(list)
        for key in taken | dict.fromkeys(running):
            project, kind, id_ = key
            if (title := running.get(key)) is None:  # it left programs behind
                chat = self.chats.chats.get(id_) if kind == "chat" else None
                title = chat.title if chat else titles.get((kind, project, id_), id_)
            item = {"kind": kind, "id": id_, "title": title or "New chat"}
            groups[project].append(item | taken.get(key, nothing))
        projects = [
            {
                "project": project,
                "ram": _sum((i["ram"] for i in items), 2),
                "cpu": _sum((i["cpu"] for i in items), 1),
                "items": sorted(items, key=_biggest),
            }
            for project, items in groups.items()
        ]

        def rest(all_: float | None, name: str, digits: int) -> float | None:
            mine = _sum((p[name] for p in projects), digits) or 0
            return None if all_ is None else round(max(all_ - mine, 0), digits)

        return {
            "projects": sorted(projects, key=_biggest),
            "other": {"ram": rest(ram, "ram", 2), "cpu": rest(cpu, "cpu", 1)},
        }

    async def loop(self, stop: asyncio.Event) -> None:
        async def looks() -> None:
            while True:
                self.called.clear()
                try:
                    await self.measure()
                    self.error = ""
                except Exception as exc:  # never stops hubd; tried again at the next look
                    if repr(exc) != self.error:
                        log.exception("the PC was not measured")
                    self.error = repr(exc)
                wait = self.every()
                if self.minute:  # the next point of the lines is not late either
                    wait = min(wait, max(MINUTE - (self.hub.clock() - self.minute[0]), LAPTOP / 2))
                try:
                    await asyncio.wait_for(self.called.wait(), wait)
                except TimeoutError:
                    pass

        if self.read:
            task = asyncio.create_task(looks())
            await stop.wait()
            task.cancel()  # also in the middle of a look: hubd ends at once
            await asyncio.gather(task, return_exceptions=True)


def _sum(numbers: Iterable[float | None], digits: int) -> float | None:
    known = [n for n in numbers if n is not None]
    return round(sum(known), digits) if known else None


def _biggest(row: dict) -> tuple:
    return -(row["ram"] or 0), -(row["cpu"] or 0), str(row.get("project") or row.get("title") or "")
