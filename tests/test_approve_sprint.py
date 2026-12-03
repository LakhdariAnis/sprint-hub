"""Approve a sprint (809): merge `sprint/<n>` into base locally, approve every step, close it."""

import asyncio
from pathlib import Path

import pytest
import test_sprint_changes
from test_sprint_branch import git, sha
from test_step_into_sprint import saved

from hubd.daemon import Hub, MergeConflict
from hubd.model import State
from hubd.states import InvalidTransition

repo = test_sprint_changes.repo
sprint_hub = test_sprint_changes.sprint_hub
merged = test_sprint_changes.merged
STEPS = ("201", "202", "203")
README = (
    "# Demo\n\n## Sprints\n\n"
    "| Sprint | Track | Week | Version | Goal | Planned | Actual | Status |\n"
    "|---|---|---|---|---|---|---|---|\n"
    "| 2 | personal | 2026-W47 | 0.2.0 | Core | 6 h | | current |\n"
    "| 3 | personal | 2026-W48 | 0.2.0 | Next | 6 h | | planned |\n"
)


@pytest.fixture
def remote(tmp_path: Path, repo: Path) -> Path:
    """A bare remote `main` tracks; the sprint table of sprints 2 and 3."""
    (repo / "sprint" / "README.md").write_text(README)
    bare = tmp_path / "remote.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "push", "-q", "-u", "origin", "main")
    return bare


def approve(hub: Hub, own: float | None = None) -> dict:
    return asyncio.run(hub.approve_sprint("demo", 2, own, write=True))


def test_approve_sprint_merges_approves_and_closes(
    vault: Path, repo: Path, remote: Path, merged: Hub
) -> None:
    pushed, tip = sha(remote, "main"), sha(repo, "sprint/2")
    result = approve(merged, 1.5)
    assert git(repo, "rev-parse", "main^2") == tip  # the merge landed on main
    assert result["commit"] == sha(repo, "main")[:7]
    assert all((repo / f).is_file() for f in ("a1.txt", "b.txt", "c.txt"))
    assert [saved(vault, i).state for i in STEPS] == [State.approved] * 3
    progress = (repo / "sprint" / "PROGRESS.md").read_text()
    for i in STEPS:
        assert f"Step {i} approved" in progress
    assert progress.count(f"Merged into `main` in `{result['commit']}`.") == 3
    first = next(line for line in progress.splitlines() if line.startswith("## "))
    assert first.endswith("Sprint 2 closed")
    row = next(r for r in (repo / "sprint" / "README.md").read_text().splitlines() if "| 2 |" in r)
    assert row.endswith("| closed |") and result["close"]["moved"] == []
    assert result["close"]["own_hours"] == 1.5
    # Nothing pushed: the remote is where it was, main is ahead of it.
    assert sha(remote, "main") == pushed
    assert "ahead" in git(repo, "status", "-sb").splitlines()[0]
    # The sprint and step branches are kept.
    assert sha(repo, "sprint/2") == tip
    assert git(repo, "branch", "--list", "step/*").count("step/") == 3


def test_approve_sprint_not_ready_refused(
    vault: Path, repo: Path, remote: Path, merged: Hub
) -> None:
    asyncio.run(merged.request_changes("demo", "202", "rename the button"))
    before = sha(repo, "main")
    with pytest.raises(InvalidTransition, match="step 202 is changes"):
        approve(merged)
    assert sha(repo, "main") == before
    assert [saved(vault, i).state for i in STEPS] == [State.done, State.changes, State.done]
    preview = asyncio.run(merged.approve_sprint("demo", 2))
    assert not preview["ready"] and "202" in preview["why"]


def test_approve_sprint_conflict_changes_nothing(
    vault: Path, repo: Path, remote: Path, merged: Hub
) -> None:
    (repo / "b.txt").write_text("on main\n")  # main and sprint/2 both add b.txt
    git(repo, "add", "b.txt")
    git(repo, "commit", "-q", "-m", "b on main")
    before = sha(repo, "main")
    files = {p: p.read_bytes() for p in (repo / "sprint").rglob("*") if p.is_file()}
    with pytest.raises(MergeConflict):
        approve(merged)
    assert sha(repo, "main") == before and git(repo, "status", "--porcelain", "-uno") == ""
    assert [saved(vault, i).state for i in STEPS] == [State.done] * 3
    assert {p: p.read_bytes() for p in (repo / "sprint").rglob("*") if p.is_file()} == files
    assert merged.notifier.sent[-1][0] == "Merge conflict"


def test_approve_sprint_refused_close_merges_nothing(
    vault: Path, repo: Path, remote: Path, merged: Hub
) -> None:
    readme = repo / "sprint" / "README.md"
    readme.write_text(README.replace("| current |", "| closed |"))
    before = sha(repo, "main")
    with pytest.raises(InvalidTransition, match="already closed"):
        approve(merged)
    assert sha(repo, "main") == before
    assert saved(vault, "201").state == State.done
