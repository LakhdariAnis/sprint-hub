import asyncio
from pathlib import Path

import pytest
import test_sprint_branch
from test_sprint_branch import STEPS, git, make_hub, sha, start, step_file

from hubd.daemon import Hub
from hubd.model import State
from hubd.vault import _load_step

repo = test_sprint_branch.repo  # its fixture: a git repo with steps 201, 202 and x1


def work(repo: Path, branch: str, name: str, text: str) -> str:
    """A commit on `branch` writing `name`; back on main after. Its sha."""
    git(repo, "switch", "-q", branch)
    (repo / name).write_text(text)
    git(repo, "add", name)
    git(repo, "commit", "-q", "-m", f"{branch}: {name}")
    git(repo, "switch", "-q", "main")
    return sha(repo, branch)


def end(hub: Hub, step_id: str) -> None:
    session = next(s for s, p in hub.runner.started if p.startswith(f"/sprint-{step_id} "))
    asyncio.run(hub.run_ended(session, step_id))


def saved(vault: Path, step_id: str):
    return _load_step(vault / STEPS / f"{step_id}.md")


@pytest.fixture
def sprint_hub(vault: Path, repo: Path) -> Hub:
    """`review: sprint`; a third step 203 of sprint 2; main has a dirty file nobody may touch."""
    (vault / STEPS / "203.md").write_text(step_file("203", "step/203-c"))
    (repo / "sprint" / "203-c.md").write_text("# Step 203\n\n## Tasks\n- Do it\n")
    (repo / "a.txt").write_text("base\n")
    git(repo, "add", "a.txt")
    git(repo, "commit", "-q", "-m", "a.txt")
    return make_hub(vault, "sprint")


def untouched(repo: Path) -> None:
    (repo / "dirty.txt").write_text("mine\n")


def still_untouched(repo: Path) -> None:
    assert git(repo, "branch", "--show-current") == "main"
    assert (repo / "dirty.txt").read_text() == "mine\n"
    assert (repo / "a.txt").read_text() == "base\n"


def test_run_end_merges_into_sprint(vault: Path, repo: Path, sprint_hub: Hub) -> None:
    start(sprint_hub, "201")
    first = work(repo, "step/201-a", "b.txt", "201\n")
    untouched(repo)
    end(sprint_hub, "201")
    step = saved(vault, "201")
    assert step.state == State.done
    assert step.sprint_commit == sha(repo, "sprint/2") and step.sprint_note is None
    assert git(repo, "show", "sprint/2:b.txt") == "201"
    assert git(repo, "rev-parse", "sprint/2^2") == first
    still_untouched(repo)
    start(sprint_hub, "202")  # the next step starts from the first one's work
    git(repo, "merge-base", "--is-ancestor", first, "step/202-b")


def test_finish_merges_too(vault: Path, repo: Path, sprint_hub: Hub) -> None:
    start(sprint_hub, "201")
    work(repo, "step/201-a", "b.txt", "201\n")
    asyncio.run(sprint_hub.finish("demo", "201"))
    assert saved(vault, "201").sprint_commit == sha(repo, "sprint/2")


def test_no_new_commit_no_merge(vault: Path, repo: Path, sprint_hub: Hub) -> None:
    start(sprint_hub, "201")
    before = sha(repo, "sprint/2")
    end(sprint_hub, "201")
    step = saved(vault, "201")
    assert step.state == State.done and step.sprint_note == "nothing to merge"
    assert step.sprint_commit is None and sha(repo, "sprint/2") == before
