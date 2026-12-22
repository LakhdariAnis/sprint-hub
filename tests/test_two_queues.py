"""Two sprints of one project at once (1203): one run and one bulk queue per folder."""

import asyncio
from pathlib import Path

import pytest
import test_parallel
from conftest import Recorder
from test_parallel import Where

from hubd.daemon import Hub
from hubd.model import State
from hubd.runners.claude import ClaudeCodeRunner
from hubd.states import InvalidTransition

all_steps = test_parallel.repo


@pytest.fixture
def repo(vault: Path, all_steps: Path) -> Path:
    """Only 201, 202 (sprint 2) and 301, 302 (sprint 3, `parallel`), all todo."""
    for path in (vault / "projects" / "demo" / "steps").glob("1*.md"):
        path.unlink()
    return all_steps


class Strict(Where):
    """Refuses a second run in a folder, in the real runner's words."""

    def refusal(self, step_id, cwd, fresh, running, account="claude") -> str | None:
        if not running:
            return None
        return ClaudeCodeRunner.refusal(self, step_id, cwd, fresh, running, account)


@pytest.fixture
def trees(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("trees")


def new_hub(vault: Path, trees: Path, state: Path | None = None, delay: float = 60) -> Hub:
    return Hub(
        vault, lambda ended: Strict(ended, delay=delay), Recorder(), state=state, folders=trees
    )


def test_one_run_per_folder(vault: Path, repo: Path, trees: Path) -> None:
    hub = new_hub(vault, trees)
    asyncio.run(hub.start("demo", "201"))
    asyncio.run(hub.start("demo", "301"))
    assert hub.runner.cwds == [repo, trees / "demo" / "sprint-3"]
    for step_id, busy in (("202", "201"), ("302", "301")):
        with pytest.raises(InvalidTransition, match=f"step {busy} is running .*parallel"):
            asyncio.run(hub.start("demo", step_id))
        assert hub.entry("demo", step_id).step.state == State.todo
