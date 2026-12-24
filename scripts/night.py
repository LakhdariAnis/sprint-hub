#!/usr/bin/env python3
"""A night with three bulk runs in about a minute (1408): `uv run python scripts/night.py`.

A real hubd on a demo vault, with every size, limit and wait 1 to 30, and stand-ins for `claude`
that take RAM in `hubtest.slice`, 300 MB at most. In the middle hubd stops while a run ends, and
starts again. The desktop says `Out of memory` once: the kernel stops the wild one, on purpose. The
stand-ins write down themselves when they work: `problems` judges that, not what
hubd says. `--profile`: Laptop for a while too.
"""

import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

SCALE = 30
SLICE = "hubtest.slice"  # never `hubruns.slice`: those are Anis's runs
CGROUP = Path(
    f"/sys/fs/cgroup/user.slice/user-{os.getuid()}.slice/user@{os.getuid()}.service/{SLICE}"
)
MB = {"small": 50, "medium": 100, "big": 200}
BUDGET = {"away": 300, "laptop": 150}
TURN = 5  # seconds without RAM until a step is next
GRACE = 1.5  # seconds a start hubd decided before a change may still take
LIMIT = 100  # seconds the whole night may take


@dataclass(frozen=True)
class Job:
    size: str
    seconds: float
    emulator: bool = False
    wild: bool = False  # it starts a program that wants 400 MB


# The big step comes second in its queue: the medium ones of the other two always leave it 100 MB
# short, so without a turn it would run last. The wild one runs beside two others.
JOBS = {
    "web": {
        "101": Job("medium", 4),
        "102": Job("medium", 3),
        "103": Job("medium", 3),
        "104": Job("medium", 3, emulator=True),
    },
    "phone": {
        "201": Job("medium", 3, wild=True),
        "202": Job("medium", 4),
        "203": Job("medium", 3),
        "204": Job("small", 3, emulator=True),
    },
    "robot": {
        "301": Job("small", 2),
        "302": Job("big", 3),
        "303": Job("small", 3, emulator=True),
    },
}
ALL = {step: job for jobs in JOBS.values() for step, job in jobs.items()}
WILD = [step for step, job in ALL.items() if job.wild]
BIG = [step for step, job in ALL.items() if job.size == "big"]

# As Claude: a small program that starts a big one, does the step, and stays open after its turn.
# Its argv[0] is `claude`: hubd looks for that when it closes the terminal.
CLAUDE = """#!/bin/bash
[ -n "$NIGHT_AGAIN" ] || NIGHT_AGAIN=1 exec -a claude /bin/bash "$0" "$@"
export LC_ALL=C
log() { echo "$EPOCHREALTIME $1 $HUB_RUN" >> "$NIGHT/log"; }
log start
setsid sleep 90 &  # as a Gradle daemon: hubd has to close it with the step
while [ $# -gt 1 ]; do [ "$1" = --session-id ] && session=$2; shift; done
branch=${1#*Work on branch }; branch=${branch%%,*}
read -r mb seconds wild < "$NIGHT/jobs/$HUB_RUN"
eat='import sys, time
b = bytearray(int(sys.argv[1]) << 20)
for i in range(0, len(b), 4096): b[i] = 1
time.sleep(float(sys.argv[2]))'
[ "$wild" = 0 ] || "$NIGHT_PYTHON" -c "$eat" "$wild" 9
"$NIGHT_PYTHON" -c "$eat" "$mb" "$seconds" || log failed
git switch -q "$branch" && echo done > "$HUB_RUN.txt" && git add "$HUB_RUN.txt" &&
  git commit -qm "work $HUB_RUN" || log failed
echo "- [x] Do it" > "sprint/progress/$HUB_RUN.md"
log end
echo "{\\"hook_event_name\\": \\"Stop\\", \\"session_id\\": \\"$session\\"}" |
  "$NIGHT_PYTHON" -m hubd.hook
read -r -t 60 <> <(:)
"""


@dataclass(frozen=True)
class Event:
    at: float
    what: str  # start, end, failed; laptop, away; down, up; turn: hubd said the big step is next
    step: str = ""


def problems(events: list[Event], jobs: dict[str, Job]) -> list[str]:
    """What went wrong in the night, by what the stand-ins wrote down."""
    found: list[str] = []
    on: list[str] = []
    profile, since = "away", 0.0
    turn = None
    for e in sorted(events, key=lambda e: e.at):
        if e.what in BUDGET:
            profile, since = e.what, e.at
        elif e.what == "turn":
            turn = turn or e.at
        elif e.what == "failed":
            found.append(f"{e.step} could not do its work")
        elif e.what == "end":
            on.remove(e.step)
        elif e.what == "start":
            on.append(e.step)
            took = sum(MB[jobs[s].size] for s in on)
            # What runs when Anis comes back goes on, so only a start counts, by the profile then.
            now = BUDGET["away"] if e.at - since < GRACE else BUDGET[profile]
            if took > now:
                found.append(f"{' + '.join(on)} take {took} MB, over {now}")
            if len(users := [s for s in on if jobs[s].emulator]) > 1:
                found.append(f"{' and '.join(users)} have the emulator at the same time")
            if jobs[e.step].size == "big":
                turn = float("inf") if turn else None
            elif turn and e.at > turn + GRACE:
                found.append(f"{e.step} started before the big step, whose turn it was")
    if turn != float("inf"):
        found.append("the big step got no turn")
    for step in jobs:
        for what in ("start", "end"):
            if (n := sum((e.what, e.step) == (what, step) for e in events)) != 1:
                found.append(f"{step}: {n} times {what}")
    down, up = (next((e.at for e in events if e.what == w), 0.0) for w in ("down", "up"))
    if not any(e.what == "end" and down < e.at < up for e in events):
        found.append("no run ended while hubd was down: the restart proves nothing")
    return found


def hubd(root: Path, port: int) -> None:
    """The real hubd, but for the numbers, the popups and the desktop."""
    import uvicorn

    from hubd import bulk, daemon, fence, install, room
    from hubd.api import create_app
    from hubd.runners.claude import ClaudeCodeRunner
    from hubd.settings import Current, Settings

    for word, mb in MB.items():
        room.SIZES[word] = mb / 1024
    room.MEDIUM = room.SIZES["medium"]
    fence.SLICE = SLICE
    fence.ALL = {"MemorySwapMax": "0"}
    fence.RUN = {**fence.RUN, "MemorySwapMax": "0"}
    daemon.MINUTE = 60 / SCALE
    daemon.TURN = timedelta(seconds=TURN)
    daemon.CLOSE_AFTER = 0.3
    bulk.free_workspace = lambda: None  # no window on Anis's desktop

    class Notes:
        def notify(self, title: str, body: str, on_click: object = None) -> None:
            with (root / "notes").open("a") as f:
                f.write(f"{title}: {body}\n")

    hooks = root / "claude-settings.json"
    hooks.write_text(json.dumps(install.with_hook({})))
    terminal = ["sh", "-c", 'cd "$0" && "$@"; :', "{cwd}"]
    limits = Settings(
        runs_ram_gb=BUDGET["away"] / 1024,
        laptop_ram_gb=BUDGET["laptop"] / 1024,
        free_ram_gb=2 / SCALE,
        free_disk_gb=10 / SCALE,
    )
    hub = daemon.Hub(
        root / "vault",
        lambda _: ClaudeCodeRunner(terminal, f"http://127.0.0.1:{port}", hooks),
        Notes(),
        state=root / "state" / "bulk.json",
        ram=room.read,
        disk=room.disk,
        weigh=fence.weigh,
    )
    app = create_app(hub, current=Current(limits))
    uvicorn.run(app, port=port, log_level="warning", timeout_graceful_shutdown=1)


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=True)
    return done.stdout.strip()


def make(root: Path) -> None:
    """Three projects, each with a repo and one sprint."""
    (root / "jobs").mkdir()
    (root / "bin").mkdir()
    (root / "bin" / "claude").write_text(CLAUDE)
    (root / "bin" / "claude").chmod(0o755)
    for n, (project, jobs) in enumerate(JOBS.items(), 1):
        repo, steps = root / project, root / "vault" / "projects" / project / "steps"
        for folder in (steps, repo / "sprint" / "progress", repo / ".claude" / "commands"):
            folder.mkdir(parents=True)
        (steps.parent / "project.md").write_text(
            f"---\nname: {project}\nrepo: {repo}\nmodel: sonnet\n"
            "review: sprint\nmerge: manual\n---\n"
        )
        (repo / ".gitignore").write_text("sprint/\n.claude/\n")
        git(repo, "init", "-q", "-b", "main")
        git(repo, "config", "user.name", "night")
        git(repo, "config", "user.email", "night@hubd.invalid")
        git(repo, "add", ".gitignore")
        git(repo, "commit", "-qm", "start")
        for step, job in jobs.items():
            (steps / f"{step}.md").write_text(
                f"---\nstep: {step}\ntitle: Step {step}\nstate: todo\nby: claude\nmodel: sonnet\n"
                f"sprint: {n}\n---\n\n## Runs\n\n## Review\nverdict:\ncomment:\n"
            )
            uses = "Uses: emulator\n" if job.emulator else ""
            (repo / "sprint" / f"{step}-do.md").write_text(
                f"# Step {step}\nSize: {job.size}\n{uses}\n## Tasks\n- Do it\n"
            )
            (repo / ".claude" / "commands" / f"sprint-{step}.md").write_text("Do it\n")
            # 80 % of its size in the big program; Python itself, bash and git take the rest.
            wild = 400 if job.wild else 0
            (root / "jobs" / step).write_text(
                f"{MB[job.size] * 8 // 10 - 10} {job.seconds} {wild}\n"
            )


class Night:
    def __init__(self, root: Path) -> None:
        self.root = root
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        self.events: list[Event] = []
        self.reasons: dict[str, None] = {}  # every reason hubd gave for a wait, once
        self.held = 0.0  # MB, the most all runs held at once
        self.began = time.time()
        self.process: subprocess.Popen | None = None

    def start(self) -> None:
        env = os.environ | {
            "HOME": str(self.root),  # nothing of Anis's is read or written
            "PATH": f"{self.root / 'bin'}:{os.environ['PATH']}",
            "PYTHONPATH": str(Path(__file__).parents[1] / "src"),
            "NIGHT": str(self.root),
            "NIGHT_PYTHON": sys.executable,
        }
        env.pop("HUB_RUN", None)
        argv = [sys.executable, __file__, "--hubd", str(self.root), str(self.port)]
        with (self.root / "hubd.log").open("a") as log:
            self.process = subprocess.Popen(argv, env=env, stdout=log, stderr=log)
        self.until(lambda: self.ask("GET", "/health"), "hubd starts", 15)

    def stop(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.send_signal(signal.SIGTERM)  # as `systemctl restart` does
            self.process.wait(15)

    def ask(self, method: str, path: str, body: dict | None = None) -> dict | list | None:
        """None: hubd is not there."""
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json"},
            method=method,
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as answer:
                return json.loads(answer.read())
        except ConnectionError:
            return None
        except urllib.error.HTTPError as exc:
            raise SystemExit(f"{method} {path}: {exc.read().decode()}") from exc
        except urllib.error.URLError:
            return None

    def until(self, true, what: str, seconds: float = LIMIT) -> None:
        end = time.time() + seconds
        while not true():
            if time.time() > end:
                raise SystemExit(f"waited too long until {what}; see {self.root}")
            time.sleep(0.1)

    def say(self, text: str) -> None:
        print(f"{time.time() - self.began:5.1f} s  {text}", flush=True)

    def mark(self, what: str) -> None:
        self.events.append(Event(time.time(), what))

    def written(self) -> list[Event]:
        log = self.root / "log"
        lines = log.read_text().splitlines() if log.is_file() else []
        return [Event(float(at), what, step) for at, what, step in map(str.split, lines)]

    def look(self) -> dict:
        """What hubd says now; the RAM comes from the kernel."""
        try:
            stat = dict(line.split() for line in (CGROUP / "memory.stat").read_text().splitlines())
            cache = int(stat["inactive_file"]) + int(stat["active_file"])
            held = (int((CGROUP / "memory.current").read_text()) - cache) / 1024**2
            self.held = max(self.held, held)
        except OSError:
            pass  # no run yet
        room = (self.ask("GET", "/now") or {}).get("room", {"running": [], "waiting": []})
        for w in room["waiting"]:
            line = f"{w['step']} {w['reason']}"
            if line not in self.reasons:
                self.reasons[line] = None
                self.say(line)
            if re.search(rf"\b({'|'.join(BIG)}): it is next", w["reason"]):
                if not any(e.what == "turn" for e in self.events):
                    self.mark("turn")
        return room

    def done(self) -> bool:
        self.look()
        return sum(e.what == "end" for e in self.written()) == len(ALL)

    def states(self) -> dict[str, dict]:
        return {s["step"]: s for p in JOBS for s in self.ask("GET", f"/projects/{p}/steps") or []}

    def run(self, profile: bool) -> list[str]:
        self.start()
        self.ask("PUT", "/profile", {"choice": "away"})
        for project, jobs in JOBS.items():
            self.ask("POST", f"/projects/{project}/bulk", {"count": len(jobs)})
        self.say("three bulk runs started")

        waits = {"big": False}

        def big_waits() -> bool:
            waits["big"] = any(w["step"] in BIG for w in self.look()["waiting"])
            return waits["big"]

        self.until(big_waits, "the big step waits")
        ends = sum(e.what == "end" for e in self.written())
        self.mark("down")
        self.stop()
        self.say("hubd is down")
        self.until(lambda: sum(e.what == "end" for e in self.written()) > ends, "a run ends", 15)
        time.sleep(1)
        self.mark("up")
        self.start()
        self.say("hubd is back; a run ended meanwhile")
        if profile:
            self.ask("PUT", "/profile", {"choice": "laptop"})
            self.mark("laptop")
            self.say("Laptop")
            self.until(lambda: self.look() and time.time() > self.events[-1].at + 8, "8 s later")
            self.mark("away")
            self.ask("PUT", "/profile", {"choice": "away"})
            self.say("Away")
        self.until(self.done, "every step is done")
        self.until(
            lambda: all(s["state"] == "done" for s in self.states().values()), "all are done", 15
        )
        self.say("all steps are done")
        self.until(lambda: not list(CGROUP.glob("hubrun-*")), "what the steps left is closed", 15)
        return self.judge(profile)

    def judge(self, profile: bool) -> list[str]:
        found = problems([*self.events, *self.written()], ALL)
        for project, jobs in JOBS.items():
            [n] = {step[0] for step in jobs}
            work = git(self.root / project, "log", "--format=%s", f"sprint/{n}").splitlines()
            found += [
                f"{s}: its commit is not in sprint/{n}" for s in jobs if f"work {s}" not in work
            ]
        stopped = [
            s for s, step in self.states().items() if step["runs"][-1]["stopped"] is not None
        ]
        if stopped != WILD:
            found.append(f"the kernel stopped a program in {stopped}, not only in {WILD}")
        if self.held > BUDGET["away"]:
            found.append(f"the runs held {self.held:.0f} MB")
        said = "\n".join(self.reasons)
        for words in ["waiting for RAM", "the emulator"] + ["waiting for Away"] * profile:
            if words not in said:
                found.append(f"nothing ever said {words!r}")
        return found


def clean() -> None:
    for verb in ("stop", "revert"):
        subprocess.run(["systemctl", "--user", verb, SLICE], capture_output=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("--profile", action="store_true", help="Laptop for a while in the middle")
    parser.add_argument("--hubd", nargs=2, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.hubd:
        hubd(Path(args.hubd[0]), int(args.hubd[1]))
        return 0
    if subprocess.run(["systemctl", "--user", "-q", "is-active", SLICE]).returncode == 0:
        print(f"{SLICE} is in use: another test runs")
        return 1
    root = Path(tempfile.mkdtemp(prefix="hubd-night-"))
    make(root)
    night = Night(root)
    try:
        found = night.run(args.profile)
    finally:
        night.stop()
        clean()
    for line in found:
        print(f"✘ {line}")
    if found:
        print(f"what is left of it: {root}")
        return 1
    print(f"✔ {len(ALL)} steps done, the runs held {night.held:.0f} of {BUDGET['away']} MB at most")
    shutil.rmtree(root)
    return 0


if __name__ == "__main__":
    sys.exit(main())
