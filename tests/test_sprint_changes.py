"""Request changes on one step of a sprint (808): only it reruns, its fix merges into the sprint."""

import asyncio
from pathlib import Path

import pytest
import test_step_into_sprint
from fastapi.testclient import TestClient
from test_sprint_branch import git, sha, start
from test_step_into_sprint import end, saved, work
from test_verdict import write_review

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.model import State

repo = test_step_into_sprint.repo
sprint_hub = test_step_into_sprint.sprint_hub
FILES = {
    "201": ("step/201-a", "a1.txt"),
    "202": ("step/202-b", "b.txt"),
    "203": ("step/203-c", "c.txt"),
}


@pytest.fixture
def merged(vault: Path, repo: Path, sprint_hub: Hub) -> Hub:
    """Sprint 2 with steps 201, 202, 203 run one after the other, each merged into sprint/2."""
    for step_id, (branch, name) in FILES.items():
        start(sprint_hub, step_id)
        work(repo, branch, name, f"{step_id}\n")
        end(sprint_hub, step_id)
    return sprint_hub


def rerun(hub: Hub, repo: Path, step_id: str, text: str) -> None:
    """Start the step from `changes` (it resumes its chat), commit `text`, end the run."""
    asyncio.run(hub.start("demo", step_id))
    session = hub.runner.resumed[-1][0]
    branch, name = FILES[step_id]
    work(repo, branch, name, text)
    asyncio.run(hub.run_ended(session, step_id))


def merges_of(repo: Path, branch: str) -> list[str]:
    """The merge commits on sprint/2 that merged `branch`, newest first."""
    log = git(repo, "log", "--merges", "--format=%H %s", "sprint/2").splitlines()
    return [line.split()[0] for line in log if f"'{branch}'" in line]


def check_rerun(vault: Path, repo: Path, hub: Hub, before: dict) -> None:
    """202 reran and merged again; 201 and 203 kept their state and their merge."""
    s = saved(vault, "202")
    assert s.state == State.done and s.sprint_note is None
    assert s.sprint_commit == [*before["202"], sha(repo, "sprint/2")]
    assert merges_of(repo, "step/202-b") == s.sprint_commit[::-1]
    for other in ("201", "203"):
        assert saved(vault, other).state == State.done
        assert saved(vault, other).sprint_commit == before[other]
    assert git(repo, "show", "sprint/2:b.txt") == "fixed"
    review = asyncio.run(hub.sprint_review("demo", 2))
    own = next(r for r in review["steps"] if r["step"] == "202")
    # The step's diff is both merges: its first run's file, then the fix.
    assert own["diff"].count("diff --git a/b.txt b/b.txt") == 2
    assert "+202" in own["diff"] and "+fixed" in own["diff"]
    assert "a1.txt" not in own["diff"] and "c.txt" not in own["diff"]
    assert review["ready"]


def test_changes_on_step_2_of_3_reruns_only_it(vault: Path, repo: Path, merged: Hub) -> None:
    before = {i: saved(vault, i).sprint_commit for i in FILES}
    assert all(len(c) == 1 for c in before.values())
    asyncio.run(merged.request_changes("demo", "202", "rename the button"))
    assert [saved(vault, i).state for i in FILES] == [State.done, State.changes, State.done]
    rerun(merged, repo, "202", "fixed\n")
    assert merged.runner.resumed[-1][1] == "rename the button"
    check_rerun(vault, repo, merged, before)
    # Without "the whole sprint" the fix saw only its own work: no 203 file on its branch.
    assert not git(repo, "ls-tree", "--name-only", "step/202-b", "c.txt")


def test_changes_by_file_verdict_on_a_sprint_step(vault: Path, repo: Path, merged: Hub) -> None:
    before = {i: saved(vault, i).sprint_commit for i in FILES}
    write_review(merged, "202", "verdict: changes\ncomment: rename the button\n")
    assert [saved(vault, i).state for i in FILES] == [State.done, State.changes, State.done]
    assert merged.runner.resumed == []  # a file edit never starts a run
    rerun(merged, repo, "202", "fixed\n")
    check_rerun(vault, repo, merged, before)


def test_changes_from_the_whole_sprint_merges_it_first(
    vault: Path, repo: Path, merged: Hub
) -> None:
    before = {i: saved(vault, i).sprint_commit for i in FILES}
    r = TestClient(create_app(merged)).post(
        "/steps/demo/202/changes", json={"comment": "rename the button", "whole": True}
    )
    assert r.status_code == 200 and r.json()["state"] == "changes"
    git(repo, "merge-base", "--is-ancestor", "sprint/2", "step/202-b")  # 203's work is on it
    assert git(repo, "branch", "--show-current") == "main"
    rerun(merged, repo, "202", "fixed\n")
    check_rerun(vault, repo, merged, before)


def test_changes_whole_sprint_conflict_warns_and_goes_on(
    vault: Path, repo: Path, merged: Hub
) -> None:
    git(repo, "switch", "-q", "sprint/2")  # a hand fix on the sprint that 202's branch lacks
    (repo / "b.txt").write_text("hand\n")
    git(repo, "commit", "-q", "-am", "hand fix")
    git(repo, "switch", "-q", "main")
    work(repo, "step/202-b", "b.txt", "mine\n")
    tip = sha(repo, "step/202-b")
    asyncio.run(merged.request_changes("demo", "202", "rename the button", whole=True))
    assert saved(vault, "202").state == State.changes
    assert sha(repo, "step/202-b") == tip
    assert (
        merged.notifier.sent[-1][0] == "Merge conflict" and "b.txt" in merged.notifier.sent[-1][1]
    )
    asyncio.run(merged.start("demo", "202"))  # the run starts anyway
    assert saved(vault, "202").state == State.doing
