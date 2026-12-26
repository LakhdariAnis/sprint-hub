"""Is there room for one more step run (1402)? Numbers in, all in GB; a yes or a reason out.
What a step file says about it: `Size:`, and `Uses:` for what only one run at a time may have."""

import math
import os
import re
import shutil
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from hubd import fence

SIZES = {"small": 1.5, "medium": 3.0, "big": 6.0}
MEDIUM = SIZES["medium"]
LAST = 5  # steps of the same kind a size is learned from
ENOUGH = 3  # under this many of them the `Size:` line counts
OVER = 1.5  # a run is stopped at its size plus half: a guess a bit low must not stop it
GROW = 1.0  # GB a run that has settled may still take
GB = 1024**3
NO_LIMIT = 1000  # a budget of this many GB, the most Settings takes: no step waits for RAM

_SIZE = re.compile(r"^Size:[ \t]*(\w+)", re.M | re.I)
# Words with commas or spaces between them; anything else, as in `emulator (headless)`, ends them.
_USES = re.compile(r"^Uses:[ \t]*(\w[\w-]*(?:[ \t,]+\w[\w-]*)*)", re.M | re.I)

MEMINFO = Path("/proc/meminfo")
# hubd's own user systemd: `fence.SLICE` and the runs' scopes are folders in here.
CGROUPS = Path(f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service")


def said(spec: str | None) -> str | None:
    """The word of the step file's `Size:` line; None: no line, or a word hubd does not know."""
    m = _SIZE.search(spec or "")
    return word if m and (word := m.group(1).lower()) in SIZES else None


def size(spec: str | None, peaks: Sequence[float] = ()) -> float:
    """What steps like this one really took: the highest of the last `LAST` of `peaks` (one per
    measured step of its `kind`, oldest first), from small to big. With under `ENOUGH` of them, and
    for the emulator (many of its runs end before it starts): the `Size:` line, else a guess."""
    emulator = "emulator" in uses(spec)
    if len(peaks) >= ENOUGH and not emulator:
        return min(max(*peaks[-LAST:], SIZES["small"]), SIZES["big"])
    return SIZES[said(spec) or ("big" if emulator else "medium")]


def kind(spec: str | None) -> tuple[str | None, frozenset[str]]:
    """Steps of a project that say the same about their RAM learn from each other."""
    return said(spec), frozenset(uses(spec))


def counts(size: float, used: float | None, settled: bool) -> float:
    """GB kept for a run: its size; once it has `settled`, no more than `GROW` over what it uses."""
    return size if used is None or not settled else min(size, used + GROW)


def fitting(peak: float) -> str:
    """The smallest size that holds `peak` GB; `big` also for more than it."""
    return next((word for word, gb in SIZES.items() if peak <= gb), "big")


def uses(spec: str | None) -> set[str]:
    """The words of the step file's `Uses:` line, in small letters: only one running step may have
    each. Any word works, hubd knows none of them but `emulator` (its size)."""
    m = _USES.search(spec or "")
    return set(re.split(r"[ \t,]+", m.group(1).lower())) - {"none", "and"} if m else set()


def limit(size: float) -> float:
    """What the kernel lets a run of this size take."""
    return size * OVER


def together(budget: float) -> float:
    """What the kernel lets all runs take: the budget is about starts, and a big step Anis starts
    himself gets its own limit also when the budget is under it."""
    return max(budget, limit(SIZES["big"]))


def too_big(size: float, budget: float) -> str | None:
    """Why a step of this size never starts by itself, however long it waits."""
    if size <= budget:
        return None
    return f"needs {_gb(size)} GB, all runs together may take {_gb(budget)} GB (Settings)"


def needs_away(size: float, budget: float) -> str | None:
    """Why a step waits until Anis leaves the PC: Laptop's `budget` never has room for it."""
    if size <= budget:
        return None
    return f"waiting for Away: needs {_gb(size)} GB, on Laptop the runs may take {_gb(budget)} GB"


def wait_for(
    size: float,
    runs: Iterable[tuple[float, float | None]],
    free: float | None,
    budget: float,
    keep: float,
    rest: float = 0,
) -> str | None:
    """Why a step of this size waits; None: it fits.

    `runs`: each run's size and what it uses now (None: not known). `free`: what the PC can still
    give (None: not known, nothing is checked; nor with a budget of `NO_LIMIT`). `keep`: what stays
    free after it. `rest`: as in `Ram`.
    """
    if free is None or budget >= NO_LIMIT:
        return None
    runs = list(runs)
    left = budget - rest - sum(max(s, used or 0) for s, used in runs)
    if size > left:
        return f"waiting for RAM: needs {_gb(size)} GB, the runs may take {_gb(left)} GB more"
    # A run may still grow to its size: two that just started must not count the same free RAM.
    left = free - sum(max(s - (used or 0), 0) for s, used in runs) - keep
    if size > left:
        return f"waiting for RAM: needs {_gb(size)} GB, {_gb(left)} GB free for it"
    return None


def no_disk(free: float, keep: float) -> str | None:
    """Why nothing starts on a disk with `free` GB left; None: there is enough."""
    if free >= keep:
        return None
    return f"waiting for disk space: {_gb(free)} GB free, {keep:g} GB needed (Settings)"


def stopped_line(step_id: str, at: float) -> str:
    """What Anis is told when the kernel stopped a program of a run. `at`: as in `Ram.stopped`."""
    if at:
        return f"{step_id} went over {at:g} GB, a program in it was stopped"
    return f"all runs together took too much RAM, a program in {step_id} was stopped"


def notes(
    step_id: str, spec: str | None, runs: Sequence[tuple[float | None, float | None]], on: bool
) -> list[str]:
    """What the Step page says about the step's RAM. `runs`: (peak, stopped) of each; `on`: the
    last one goes on, so a low peak says nothing yet."""
    lines = list(dict.fromkeys(stopped_line(step_id, at) for _, at in runs if at is not None))
    peaks = [peak for peak, _ in runs if peak is not None]
    if (word := said(spec)) and peaks:
        peak, gb = max(peaks), SIZES[word]
        # Far: over its size, or under half of it (nothing is smaller than small).
        if peak > gb or (not on and word != "small" and peak < gb / 2):
            lines.append(f"said {word}, took {peak:.1f} GB")
    return lines


def _gb(n: float) -> str:
    """`4.5`, `6`; rounded down, so a step never waits for what the text says is there."""
    return f"{math.floor(max(n, 0) * 10) / 10:g}"


@dataclass
class Ram:
    free: float | None = None
    used: dict[str, float] = field(default_factory=dict)  # session -> its run, when in a fence
    peak: dict[str, float] = field(default_factory=dict)  # session -> the most its run held
    # session -> the kernel stopped a program there: at the run's limit in GB, 0 = at all runs'
    stopped: dict[str, float] = field(default_factory=dict)
    rest: float = 0  # held in the fence by all others: a step that stopped, with its programs


@dataclass
class FakeRam:
    """A made-up PC for the demo and its e2e: `free` GB, and each run holds 2.8."""

    free: float

    def __call__(self, sessions: Collection[str]) -> Ram:
        return Ram(self.free, dict.fromkeys(sessions, 2.8))


def read(sessions: Collection[str]) -> Ram:
    """The RAM of this PC and of the runs of these sessions, now. A few small files of the kernel:
    fast enough for the event loop. What cannot be read is left out."""
    ram = Ram(_free(), {s: used for s in sessions if (used := _used(s)) is not None})
    mine = set()
    for session in sessions:
        for scope in scopes(session):
            _read_peak(ram, session, scope)
            mine.add(scope)
    others = set((CGROUPS / fence.SLICE).glob("hubrun-*.scope")) - mine
    ram.rest = sum(held(scope) or 0 for scope in others)
    return ram


def scopes(session: str) -> Iterable[Path]:
    return (CGROUPS / fence.SLICE).glob(fence.scopes(session))


def _read_peak(ram: Ram, session: str, scope: Path) -> None:
    """`memory.peak` and `memory.events` of a run's scope; both are gone with its last program."""
    try:
        peak = int((scope / "memory.peak").read_text()) / GB
        events = fields(scope / "memory.events")
        # `oom`: the scope reached its own limit; without it, the slice or the PC ran out.
        if events["oom_kill"]:
            limit = int((scope / "memory.max").read_text()) / GB if events["oom"] else 0.0
            ram.stopped[session] = round(limit, 2)
    except (OSError, ValueError, KeyError):
        return
    ram.peak[session] = max(round(peak, 2), ram.peak.get(session, 0))


def disk(folder: Path) -> tuple[int, float] | None:
    """The disk the folder is on, as a number, and the GB free on it. None: no such folder."""
    try:
        return folder.stat().st_dev, shutil.disk_usage(folder).free / GB
    except OSError:
        return None


def _free() -> float | None:
    try:
        return fields(MEMINFO)["MemAvailable:"] * 1024 / GB  # the file says kB
    except (OSError, ValueError, KeyError):
        return None


def _used(session: str) -> float | None:
    """What the run's programs hold. A reopened chat can have two scopes for a moment."""
    found = [gb for scope in scopes(session) if (gb := held(scope)) is not None]
    return sum(found) if found else None


def held(scope: Path) -> float | None:
    """File cache is left out: the kernel takes it back when needed, and `MemAvailable` counts it
    as free."""
    try:
        stat = fields(scope / "memory.stat")
        held = int((scope / "memory.current").read_text())
        return max(held - stat["inactive_file"] - stat["active_file"], 0) / GB
    except (OSError, ValueError, KeyError):
        return None  # it just ended, or there is no memory controller


def fields(path: Path) -> dict[str, int]:
    """`name number …` per line."""
    return {(w := line.split())[0]: int(w[1]) for line in path.read_text().splitlines() if line}
