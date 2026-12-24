"""Bulk run (803): the next N steps of a `review: sprint` project, one after the other, no Anis."""

import json
import re
import subprocess
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path

from hubd import session
from hubd.model import TaskState
from hubd.vault import _write_atomic, live_file, parse_tasks

CAP_HOURS = 4  # a bulk run still going after this stops the queue
RETRY_MINUTES = 5  # a run cut off by an API error (connection…): wait, go on, retry it last
WAIT_MINUTES = 15  # a turn ended too early and Claude was silent this long: the run is over
STOP_ERRORS = {"authentication_failed", "rate_limit"}  # every later step would fail too

# Appended to a bulk run's system prompt (`--append-system-prompt`); `{step}` is its id,
# `{repo}` the step's repo: absolute, since a run that works in a second repo lost them (705).
RULES = """\
This run is a bulk run: Anis queued several steps and left.
- The checklist is {repo}/sprint/progress/{step}.md and the decisions file is \
{repo}/sprint/bulk/{step}-decisions.md, whatever folder you work in: sprint-hub reads only these.
- Anis is away and will not answer. Never ask or wait. At every "with Anis", "ask Anis" or \
"Anis picks" point, take the recommended choice and log it in sprint/bulk/{step}-decisions.md \
(what, choice, why), one line each.
- Headless only: never open a window, viewer or browser.
- No loops: if the same thing fails twice, or the step's rules say stop, write the reason as \
the last line of sprint/bulk/{step}-decisions.md (`STOPPED: <reason>`) and end the turn.
- Untracked files that block `git switch` or a merge: compare them with the branch copy \
(`cmp`), remove only identical copies, else stop.
- Stop the containers and simulations you started before you end.
- Keep the checklist up to date; when it is all ticked, write the step report (below) and end \
the turn.
"""

# One more rule when another sprint of the repo runs in its own folder (1203).
BESIDE = """\
- Another sprint of this repo runs at the same time, in another folder: a fixed port may be taken, \
use another one, and never stop a program you did not start.
"""

_BULK_NO = re.compile(r"^Bulk:\s*no\b[\s—–:-]*(.*)$", re.M | re.I)


def rules(step_id: str, repo: Path, beside: bool = False) -> str:
    return RULES.format(step=step_id, repo=repo) + (BESIDE if beside else "")


def bulk_no(spec: str | None) -> str | None:
    """The reason of a `Bulk: no — <why>` line in the spec; None when it may run in bulk."""
    if spec is None or not (m := _BULK_NO.search(spec)):
        return None
    return m.group(1).strip() or "Bulk: no"


def id_order(step_id: str) -> tuple[int, str]:
    """`803` < `811a` < `811b` < `x1`: the number first, then the text."""
    m = re.match(r"\d+", step_id)
    return (int(m.group()) if m else 1 << 30, step_id)


def decisions(repo: Path, step_id: str) -> Path:
    return repo / "sprint" / "bulk" / f"{step_id}-decisions.md"


def stopped(repo: Path, step_id: str) -> str | None:
    """The reason of a last `STOPPED: <reason>` line in the step's decisions file."""
    path = decisions(repo, step_id)
    lines = path.read_text().strip().splitlines() if path.is_file() else []
    if lines and lines[-1].startswith("STOPPED:"):
        return lines[-1].removeprefix("STOPPED:").strip() or "stopped"
    return None


def ticked(repo: Path, step_id: str) -> bool:
    """The run's checklist exists and every task is `[x]`."""
    file = live_file(repo, "progress", step_id)
    tasks = parse_tasks(file.read_text()) if file else []
    return bool(tasks) and all(t.state == TaskState.done for t in tasks)


def quiet(wait: dict, now: datetime) -> bool:
    """Nothing came from Claude for `WAIT_MINUTES`: no turn end, no line in its session file."""
    last = datetime.fromisoformat(wait["since"])
    if wait.get("transcript"):
        with suppress(OSError):  # no such file: the turn end alone counts
            wrote = Path(wait["transcript"]).expanduser().stat().st_mtime
            last = max(last, datetime.fromtimestamp(wrote))
    return now - last >= timedelta(minutes=WAIT_MINUTES)


def prepare(repo: Path) -> None:
    """`sprint/bulk/` made, and ignored by git unless it already is."""
    (repo / "sprint" / "bulk").mkdir(parents=True, exist_ok=True)
    probe = ["git", "check-ignore", "-q", "sprint/bulk/x-decisions.md"]
    if subprocess.run(probe, cwd=repo, capture_output=True).returncode == 0:
        return
    path = repo / ".gitignore"
    text = path.read_text() if path.is_file() else ""
    path.write_text(text + ("\n" if text and not text.endswith("\n") else "") + "sprint/bulk/\n")


def load(path: Path | None) -> dict[str, dict]:
    """project -> its queue state; a missing or broken file is an empty one."""
    if path is None or not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def last_run(q: dict) -> dict | None:
    """What a queue's run did, for the phone: its `steps` in order, the `step` that runs or stopped
    it, and `why`. `ran` has those that started, `left` those a stop kept from it.

    None: no step of it started or waits, or a hubd before 0.9.0 ran it."""
    waiting = None if q.get("stopped") or not q.get("queue") else q.get("waiting")
    if not (q.get("ran") or waiting) or q.get("sprint") is None:
        return None
    ahead = [*q.get("queue", []), *q.get("left", [])]
    stopped = q.get("stopped") or {}
    going = q.get("running") or q.get("queue") or q.get("retry_at")
    return {
        "sprint": q["sprint"],
        "state": "stopped" if stopped else "running" if going else "done",
        "steps": [s for s in q.get("ran", []) if s not in ahead] + ahead,  # cut off: ahead again
        "step": stopped.get("step") or q.get("running"),
        "why": stopped.get("reason"),
        "at": q.get("started", ""),  # "": nothing started yet, any run that did is newer
        "waiting": waiting,
    }


def past(old: dict) -> dict[str, dict]:
    """Sprint -> its last run, to keep in the queue that takes the place of `old`."""
    run = last_run(old)
    return old.get("past", {}) | ({str(run["sprint"]): run} if run else {})


def save(path: Path | None, state: dict[str, dict]) -> None:
    if path is None:
        return  # demo and most tests: kept in memory only
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_atomic(path, json.dumps(state, indent=1).encode())


def free_workspace() -> int | None:
    """The highest workspace, 9 to 2, with no window: a project with none set opens there.

    None without `hyprctl` or when it fails: the terminal then opens where it is.
    """
    try:
        out = subprocess.run(
            ["hyprctl", "workspaces", "-j"],
            env=session.env(),
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout
        busy = {w["id"] for w in json.loads(out) if w.get("windows")}
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError):
        return None
    return next((n for n in range(9, 1, -1) if n not in busy), None)
