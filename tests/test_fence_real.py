"""The fence for real: a stand-in for `claude` in `hubtest.slice`, and a child that takes too much.

Never `hubruns.slice` (Anis's runs) and never more than the 200 MB the scope allows.
"""

import asyncio
import json
import os
import subprocess
import sys
import threading
import time
from collections.abc import Iterator
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import Recorder

from hubd import fence, focus, room
from hubd.daemon import Hub
from hubd.model import Run, Step
from hubd.runners.claude import ClaudeCodeRunner

PROBLEM = fence.problem  # the real one: conftest turns it off for every test
SRC = Path(fence.__file__).parents[1]
MB = 1024 * 1024
STEP = Step(step="106", title="State table", state="todo")

# What `claude` does here: a "test" that takes 300 MB, then it goes on, then its hook at the end.
STAND_IN = f"""#!{sys.executable}
import json, os, pathlib, subprocess, sys, time
eat = "b = bytearray(300 * 1024 * 1024)\\nfor i in range(0, len(b), 4096): b[i] = 1"
child = subprocess.run([sys.executable, "-c", eat]).returncode
said = dict(child=child, pid=os.getpid(), ppid=os.getppid(), cwd=os.getcwd(), argv=sys.argv[1:],
            env=dict(os.environ), cgroup=pathlib.Path("/proc/self/cgroup").read_text().strip())
out = pathlib.Path(os.environ["OUT"])
(out / "new").write_text(json.dumps(said))
(out / "new").rename(out / "said.json")
end = time.time() + 20
while not (out / "stop").exists() and time.time() < end:
    time.sleep(0.05)
event = json.dumps(dict(hook_event_name="SessionEnd", session_id=os.environ["SESSION"]))
subprocess.run([sys.executable, "-m", "hubd.hook"], input=event, text=True)
"""


def until(check, seconds: float = 20):
    end = time.monotonic() + seconds
    while not (got := check()):
        assert time.monotonic() < end, "nothing happened"
        time.sleep(0.05)
    return got


@pytest.fixture
def small_fence(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    if not os.environ.get("HUBD_REAL"):
        pytest.skip("the desktop shows `Out of memory` for it: HUBD_REAL=1 runs it")
    monkeypatch.setattr(fence, "SLICE", "hubtest.slice")
    monkeypatch.setattr(fence, "ALL", {"MemorySwapMax": "0"})
    monkeypatch.setattr(fence, "RUN", {**fence.RUN, "MemorySwapMax": "0"})
    monkeypatch.setattr(fence, "problem", PROBLEM)
    if why := PROBLEM():
        pytest.skip(f"no user systemd that keeps a RAM limit: {why}")
    yield
    for verb in ("stop", "revert"):
        subprocess.run(["systemctl", "--user", verb, "hubtest.slice"], capture_output=True)


@pytest.fixture
def ended() -> Iterator[tuple[str, list]]:
    """A hubd that only hears the hook: its URL, and what was posted."""
    posts: list = []

    class Hubd(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            posts.append((self.path, json.loads(body)))
            self.send_response(200)
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    server = HTTPServer(("127.0.0.1", 0), Hubd)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", posts
    server.shutdown()
    server.server_close()


def test_the_kernel_stops_the_child_and_claude_goes_on(
    small_fence: None, ended: tuple[str, list], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    url, posts = ended
    session = "0f0e0d0c-1401-4000-8000-" + os.urandom(6).hex()
    cwd = tmp_path / "my repo"
    cwd.mkdir()
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "claude").write_text(STAND_IN)
    (bin_dir / "claude").chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}:{os.environ['PATH']}")
    monkeypatch.setenv("PYTHONPATH", str(SRC))
    monkeypatch.setenv("OUT", str(tmp_path))
    monkeypatch.setenv("SESSION", session)
    # A "terminal" that stays open around `claude`, as foot does.
    runner = ClaudeCodeRunner(["sh", "-c", 'cd "$0" && "$@"; :', "{cwd}"], url)

    prompt = "do $HOME and ${PATH}"
    try:
        ram = (200 / 1024, 250 / 1024)
        asyncio.run(runner.start(STEP, session, "opus", cwd, prompt, project="my demo", ram=ram))
        until((tmp_path / "said.json").is_file)
        said = json.loads((tmp_path / "said.json").read_text())

        assert said["child"] == -9  # the kernel stopped it; this line came after that
        assert said["cwd"] == str(cwd)
        assert said["argv"][-1] == prompt  # systemd-run fills in no variables
        assert (said["env"]["HUB_RUN"], said["env"]["HUB_URL"]) == ("106", url)
        scope = said["cgroup"].rpartition("/")[2]
        assert "/hubtest.slice/hubrun-my_demo-106-0f0e0d0c-" in said["cgroup"]
        events = Path("/sys/fs/cgroup" + said["cgroup"].partition("::")[2], "memory.events")
        assert "oom_kill 1" in events.read_text().splitlines()

        # The peak is the 200 MB the scope was allowed, and the stop is told once (1404).
        limit = 200 / 1024
        assert room.read([session]).peak[session] == pytest.approx(limit, rel=0.1)
        hub = SimpleNamespace(ram=room.read, notifier=Recorder())
        entry = SimpleNamespace(project="my demo")
        run = Run(started=datetime.now(), model="opus", session=session)
        measured = Hub._measured(hub, entry, STEP.model_copy(update={"runs": [run]}))
        assert Hub._measured(hub, entry, measured) is measured  # nothing new: told once
        assert measured.runs[0].peak == pytest.approx(limit, rel=0.1)
        assert measured.runs[0].stopped == round(limit, 2)
        said_to_anis = "106 went over 0.2 GB, a program in it was stopped"
        assert hub.notifier.sent == [("RAM limit: my demo", said_to_anis)]

        # What `claude` holds itself: the 200 MB of its child are given back (1402).
        assert 0 < room.read([session]).used[session] < 0.1

        # Anis comes back and leaves again: the share follows, the RAM limits stay (1405).
        runs = Path("/sys/fs/cgroup" + said["cgroup"].partition("::")[2])
        limits = [(d / "memory.max").read_text() for d in (runs, runs.parent)]
        for profile, share in (("laptop", "20"), ("away", "50")):
            assert fence.weigh(profile)
            assert (runs.parent / "cpu.weight").read_text().strip() == share
            assert [(d / "memory.max").read_text() for d in (runs, runs.parent)] == limits
        assert runner.running(session) is True

        # `claude` is the terminal's own child: no systemd-run in between, so all of these find it.
        terminal = Path(f"/proc/{said['ppid']}/cmdline").read_bytes()
        assert terminal.startswith(b"sh\0")
        assert "hubtest.slice" not in Path(f"/proc/{said['ppid']}/cgroup").read_text()
        assert focus.window_pid(session, {said["ppid"]}) == said["ppid"]
        assert runner.running(session) is True

        # Another step's room: what this one holds counts there, once (1408).
        assert room.read([]).rest == pytest.approx(room.read([session]).used[session], rel=0.2)
        assert room.read([session]).rest == 0
    finally:
        (tmp_path / "stop").touch()
    until(lambda: not runner.running(session))
    assert posts == [("/runs/ended", {"session_id": session, "step": "106"})]
    # `--collect`: nothing of the run stays behind in systemd.
    until(lambda: scope not in _units())
    # The scope is gone: nothing is read, what was kept stays.
    assert Hub._measured(hub, entry, measured) is measured


def _units() -> str:
    argv = ["systemctl", "--user", "list-units", "--all", "--plain", "--no-legend", "hubrun-*"]
    return subprocess.run(argv, capture_output=True, text=True, check=True).stdout
