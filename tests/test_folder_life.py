"""The folder of a parallel sprint (1202): set up once, removed after approve; real git repos."""

import asyncio
from pathlib import Path

import test_parallel

from hubd import worktree
from hubd.model import State, Step
from hubd.runners.claude import ClaudeCodeRunner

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
