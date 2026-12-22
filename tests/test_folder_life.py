"""The folder of a parallel sprint (1202): set up once, removed after approve; real git repos."""

import asyncio
from pathlib import Path

import pytest
import test_parallel
from test_parallel import ended, git

from hubd import worktree
from hubd.daemon import Hub
from hubd.model import State, Step
from hubd.runners.claude import ClaudeCodeRunner
from hubd.states import InvalidTransition

plain = test_parallel.plain
ignoring = test_parallel.ignoring
repo = test_parallel.repo
hub = test_parallel.hub
README = (
    "# Demo\n\n## Sprints\n\n"
    "| Sprint | Track | Version | Goal | Planned | Actual | Status |\n"
    "|---|---|---|---|---|---|---|\n"
    "| 3 | personal | 0.2.0 | Side | 6 h | | current |\n"
)


def script(repo: Path, text: str) -> None:
    (repo / "sprint" / "setup.sh").write_text(text)


def tree_of(hub: Hub) -> Path:
    return hub.folders / "demo" / "sprint-3"


def test_setup_runs_once_before_the_first_run(hub: Hub, repo: Path) -> None:
    script(repo, 'echo "$PWD|$MAIN_REPO|${VIRTUAL_ENV-}" >> "$MAIN_REPO/sprint/ran.txt"\n')

    async def main() -> None:
        for step_id in ("301", "302"):
            await hub.start("demo", step_id)
            await ended(hub, step_id)

    asyncio.run(main())
    assert (repo / "sprint" / "ran.txt").read_text() == f"{tree_of(hub)}|{repo}|\n"
    assert hub.runner.cwds == [tree_of(hub)] * 2
    assert git(tree_of(hub), "status", "--porcelain") == ""


def test_setup_only_for_a_parallel_sprint(hub: Hub, repo: Path) -> None:
    script(repo, "exit 1\n")
    asyncio.run(hub.start("demo", "201"))
    assert hub.runner.cwds == [repo]


def test_failing_setup_refuses_the_start_and_the_next_one_tries_again(hub: Hub, repo: Path) -> None:
    script(repo, "echo first\necho no network >&2\nexit 3\n")
    with pytest.raises(InvalidTransition, match="setup.sh failed: no network;"):
        asyncio.run(hub.start("demo", "301"))
    step = hub.entry("demo", "301").step
    assert (step.state, step.runs, hub.setups) == (State.todo, [], set())
    script(repo, "exit 0\n")
    asyncio.run(hub.start("demo", "301"))
    assert hub.entry("demo", "301").step.state == State.doing


def test_failing_setup_stops_the_bulk_run_with_its_reason(hub: Hub, repo: Path) -> None:
    script(repo, "echo no network\nexit 1\n")
    with pytest.raises(InvalidTransition, match="no network"):
        asyncio.run(hub.bulk("demo", 2, 3))
    status = hub.bulk_status("demo")
    assert status["running"] is None and "no network" in status["stopped"]["reason"]


def test_setup_over_its_limit_is_killed(
    ignoring: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    tree = tmp_path / "tree"
    worktree.make(ignoring, tree, "step/301-a")
    script(ignoring, 'sleep 30 &\necho $! > "$MAIN_REPO/sprint/pid"\nwait\n')
    monkeypatch.setattr(worktree, "SETUP_MINUTES", 0.01)
    with pytest.raises(InvalidTransition, match="over 0.01 minutes"):
        asyncio.run(worktree.setup(ignoring, tree))
    stat = Path("/proc") / (ignoring / "sprint" / "pid").read_text().strip() / "stat"
    assert not stat.exists() or stat.read_text().split()[2] == "Z"
    assert worktree.needs_setup(ignoring, tree)


async def waiting(hub: Hub, repo: Path) -> asyncio.Task:
    """A start of 301 whose setup runs until `sprint/go` exists."""
    script(repo, 'touch "$MAIN_REPO/sprint/on"\nuntil [ -e "$MAIN_REPO/sprint/go" ]; do :; done\n')
    task = asyncio.create_task(hub.start("demo", "301"))
    while not (repo / "sprint" / "on").exists():
        await asyncio.sleep(0.01)
    return task


def test_hub_is_usable_while_the_setup_runs(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        task = await waiting(hub, repo)
        assert not hub.lock.locked()
        with pytest.raises(InvalidTransition, match="still being set up"):
            await hub.start("demo", "302")
        await asyncio.wait_for(hub.start("demo", "201"), 5)
        await ended(hub, "201")
        (repo / "sprint" / "go").touch()
        assert (await asyncio.wait_for(task, 5)).state == State.doing

    asyncio.run(main())
    assert hub.runner.cwds == [repo, tree_of(hub)]


def test_a_stop_of_hubd_during_the_setup_keeps_the_queue(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        task = await waiting(hub, repo)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        (repo / "sprint" / "on").unlink()
        task = asyncio.create_task(hub.bulk("demo", 2, 3))
        while not (repo / "sprint" / "on").exists():
            await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert hub.bulk_status("demo")["queue"] == ["301", "302"]
        assert hub.bulk_status("demo")["running"] is None
        (repo / "sprint" / "go").touch()
        await hub.check_bulk()
        assert hub.bulk_status("demo")["running"] == "301"

    asyncio.run(main())


def test_claude_may_write_in_the_linked_sprint(ignoring: Path, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    worktree.make(ignoring, tree, "step/301-a")
    calls = []
    runner = ClaudeCodeRunner(["foot"], "http://hub")

    async def spawn(argv: list[str], *_: object) -> None:
        calls.append(argv[2:])

    runner._spawn = spawn
    step = Step(step="301", title="a", state=State.doing)
    asyncio.run(runner.start(step, "s1", "opus", tree, "go"))
    asyncio.run(runner.resume(step, "s1", tree, "go"))
    asyncio.run(runner.resume(step, "s1", ignoring, "go"))
    link = ["--add-dir", str(ignoring / "sprint")]
    assert calls[0] == [*link, "--model", "opus", "--session-id", "s1", "go"]
    assert calls[1:] == [[*link, "--resume", "s1", "go"], ["--resume", "s1", "go"]]
