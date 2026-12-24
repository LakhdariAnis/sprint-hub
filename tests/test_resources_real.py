"""The numbers for real (1602), in `hubtest.slice`: a chat whose Claude takes 100 MB and a run that
keeps a core busy. `HUBD_REAL=1` runs it."""

import asyncio
import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from hubd import fence, resources, room
from hubd.runners.chat import ClaudeChat

PROBLEM = fence.problem  # the real one: conftest turns it off for every test
MB = 1024 * 1024
RUN, CHAT = (f"{os.urandom(4).hex()}-1602-4000-8000-{os.urandom(6).hex()}" for _ in range(2))

# What Claude started and does not wait for: it leaves Claude's process tree.
STAND_IN = f"""#!{sys.executable}
import subprocess, sys
eat = "import time; b = bytearray(100 * 1024 * 1024); b[::4096] = b'x' * 25600; time.sleep(60)"
argv = ["setsid", "--fork", sys.executable, "-c", eat, "--password=hunter2"]
subprocess.Popen(argv, stdin=-3, stdout=-3, stderr=-3)  # -3: DEVNULL
sys.stdin.read()
"""


@pytest.fixture
def scopes(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    if not os.environ.get("HUBD_REAL"):
        pytest.skip("takes real RAM and a core for some seconds: HUBD_REAL=1 runs it")
    monkeypatch.setattr(fence, "problem", PROBLEM)
    monkeypatch.setattr(fence, "_set_slice", lambda _: None)  # its limit would stay behind
    if why := PROBLEM():
        pytest.skip(f"no user systemd that keeps a RAM limit: {why}")
    yield
    folders = (room.CGROUPS / "hubtest.slice").glob("hub*.scope")
    mine = [f.name for f in folders if fence.session_of(f.name) in (RUN[:8], CHAT[:8])]
    if mine:
        subprocess.run(["systemctl", "--user", "stop", *mine], check=True)


def test_100_mb_and_a_busy_core(scopes: None, tmp_path: Path) -> None:
    stub = tmp_path / "claude"
    stub.write_text(STAND_IN)
    stub.chmod(0o755)

    async def nothing(*_: object) -> None: ...

    async def go() -> tuple[float, dict]:
        chat = ClaudeChat(nothing, claude=str(stub), projects=tmp_path)
        argv = [*fence.prefix("my demo", "106", RUN), sys.executable, "-c", "while True: pass"]
        busy = subprocess.Popen(argv)
        try:
            await chat.open(CHAT, tmp_path, "haiku", None)
            await asyncio.sleep(2)
            old = resources.read(tmp_path)
            await asyncio.sleep(3)
            new = resources.read(tmp_path)
        finally:
            busy.kill()
            busy.wait()
            await chat.stop(CHAT, now=True)
        who = {RUN[:8]: ("my demo", "step", "106"), CHAT[:8]: (None, "chat", CHAT)}
        left = resources.read(tmp_path)  # Claude ended, what it started did not
        assert CHAT[:8] in {t.session for t in left.scopes.values()}
        return resources.compare(old, new, who)

    pc, took = asyncio.run(go())
    core = 100 / (os.cpu_count() or 1)
    run, chat = took["my demo", "step", "106"], took[None, "chat", CHAT]
    print(f"\npc {pc} %, a core is {core} %\nrun {run}\nchat {chat}")
    assert run["cpu"] == pytest.approx(core, rel=0.25)
    assert run["programs"][0]["name"] == "python"
    assert run["programs"][0]["cpu"] == pytest.approx(run["cpu"], rel=0.1)
    assert 100 / 1024 < chat["ram"] < 160 / 1024  # and two small Pythons
    assert chat["programs"][0]["ram"] == pytest.approx(105 / 1024, abs=0.02)
    assert "hunter2" not in str(took)
    assert pc >= run["cpu"]


def test_it_costs_next_to_nothing(scopes: None, tmp_path: Path) -> None:
    resources.read(tmp_path)
    begin, cpu = time.monotonic(), time.process_time()
    for _ in range(5):
        time.sleep(0.4)
        resources.read(tmp_path)
    one = (time.process_time() - cpu) / 5
    print(f"\none look: {one * 1000:.1f} ms of CPU, {time.monotonic() - begin:.1f} s in all")
    assert one / resources.LAPTOP < 0.02  # of one core, while somebody looks
