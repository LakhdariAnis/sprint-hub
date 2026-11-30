import asyncio
import subprocess
from pathlib import Path

import pytest
from conftest import Recorder

from hubd.daemon import Hub
from hubd.model import State
from hubd.runners.fake import FakeRunner
from hubd.states import InvalidTransition
from hubd.vault import _load_step

STEPS = Path("projects") / "demo" / "steps"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def step_file(step_id: str, branch: str) -> str:
    return (
        f"---\nstep: {step_id}\ntitle: Step {step_id}\nstate: todo\nby: claude\nmodel: sonnet\n"
        f"branch: {branch}\n---\n\n## Runs\n\n## Review\nverdict:\ncomment:\n"
    )


@pytest.fixture
def repo(vault: Path) -> Path:
    """demo-repo on main with one commit; steps 201, 202 (sprint 2) and x1 (no sprint) todo."""
    repo = vault / "demo-repo"
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@hubd.invalid")
    git(repo, "commit", "-q", "--allow-empty", "-m", "start")
    for step_id, branch in (("201", "step/201-a"), ("202", "step/202-b"), ("x1", "step/x1")):
        (vault / STEPS / f"{step_id}.md").write_text(step_file(step_id, branch))
        spec = repo / "sprint" / f"{branch.removeprefix('step/')}.md"
        spec.write_text(f"# Step {step_id}\n\n## Tasks\n- Do it\n")
    return repo


def make_hub(vault: Path, review: str | None) -> Hub:
    if review:
        project = vault / "projects" / "demo" / "project.md"
        project.write_text(project.read_text().replace("merge:", f"review: {review}\nmerge:"))
    return Hub(vault, lambda ended: FakeRunner(ended, delay=60), Recorder())


def start(hub: Hub, step_id: str) -> str:
    """Start the step; the prompt its run got."""
    asyncio.run(hub.start("demo", step_id))
    return hub.runner.started[-1][1]


def sha(repo: Path, ref: str) -> str:
    return git(repo, "rev-parse", ref)


def test_sprint_branch_first_start_makes_both(vault: Path, repo: Path) -> None:
    hub = make_hub(vault, "sprint")
    prompt = start(hub, "201")
    assert sha(repo, "sprint/2") == sha(repo, "main")
    assert sha(repo, "step/201-a") == sha(repo, "sprint/2")
    assert git(repo, "branch", "--show-current") == "main"  # no checkout
    assert prompt.startswith("/sprint-201 Work on branch step/201-a, made from sprint/2")


def test_sprint_branch_second_step_from_sprint(vault: Path, repo: Path) -> None:
    hub = make_hub(vault, "sprint")
    start(hub, "201")
    # Step 201's work on sprint/2 (802 merges it in): 202 must start from there, not main.
    git(repo, "switch", "-q", "sprint/2")
    git(repo, "commit", "-q", "--allow-empty", "-m", "201 work")
    git(repo, "switch", "-q", "main")
    start(hub, "202")
    assert sha(repo, "step/202-b") == sha(repo, "sprint/2") != sha(repo, "main")


def test_sprint_branch_existing_not_moved(vault: Path, repo: Path) -> None:
    git(repo, "branch", "sprint/2")
    git(repo, "switch", "-q", "-c", "step/201-a")
    git(repo, "commit", "-q", "--allow-empty", "-m", "earlier work")
    git(repo, "switch", "-q", "main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "main moved")
    before = sha(repo, "sprint/2"), sha(repo, "step/201-a")
    start(make_hub(vault, "sprint"), "201")
    assert (sha(repo, "sprint/2"), sha(repo, "step/201-a")) == before


def test_sprint_branch_not_for_review_step(vault: Path, repo: Path) -> None:
    hub = make_hub(vault, None)
    assert start(hub, "201") == "/sprint-201"
    assert git(repo, "branch", "--list", "sprint/*", "step/*") == ""


def test_sprint_branch_no_sprint_refused(vault: Path, repo: Path) -> None:
    hub = make_hub(vault, "sprint")
    before = (vault / STEPS / "x1.md").read_text()
    with pytest.raises(InvalidTransition, match="step x1: no sprint"):
        asyncio.run(hub.start("demo", "x1"))
    assert (vault / STEPS / "x1.md").read_text() == before
    assert _load_step(vault / STEPS / "x1.md").state == State.todo
    assert hub.runner.started == []
    assert git(repo, "branch", "--list", "sprint/*", "step/*") == ""


def test_new_sprint_stacks_on_an_older_unapproved_one(vault: Path, repo: Path) -> None:
    (vault / STEPS / "301.md").write_text(step_file("301", "step/301-c"))
    (repo / "sprint" / "301-c.md").write_text("# Step 301\n\n## Tasks\n- Do it\n")
    hub = make_hub(vault, "sprint")
    start(hub, "201")
    git(repo, "switch", "-q", "sprint/2")
    git(repo, "commit", "-q", "--allow-empty", "-m", "201 work")
    git(repo, "switch", "-q", "main")
    start(hub, "301")  # sprint 2 is not approved: sprint 3 holds its work, so no conflict later
    assert sha(repo, "sprint/3") == sha(repo, "sprint/2") != sha(repo, "main")
