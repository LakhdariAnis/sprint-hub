"""Night push (812): what each project's base has that its upstream has not, and pushing it."""

import asyncio
import shutil
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_sprint_branch import git, sha

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.runners.fake import FakeRunner

OTHER = "---\nname: other\nrepo: other-repo\nmodel: sonnet\nmerge: manual\n---\n"


def remote_for(tmp_path: Path, repo: Path) -> Path:
    """`repo` on main with one commit, pushed to a bare remote `main` tracks."""
    repo.mkdir(exist_ok=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@hubd.invalid")
    git(repo, "commit", "-q", "--allow-empty", "-m", "start")
    bare = tmp_path / f"{repo.name}.git"
    git(tmp_path, "init", "-q", "--bare", str(bare))
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "push", "-q", "-u", "origin", "main")
    return bare


def commit(repo: Path, message: str, branch: str = "main") -> None:
    git(repo, "checkout", "-q", branch)
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    git(repo, "checkout", "-q", "main")


def make_hub(vault: Path, notifier: Recorder, front: str = "") -> Hub:
    """Projects demo and other, `front` added to other's frontmatter."""
    (vault / "projects" / "other").mkdir()
    (vault / "projects" / "other" / "project.md").write_text("---\n" + front + OTHER[4:])
    return Hub(vault, lambda ended: FakeRunner(ended, delay=0), notifier)


@pytest.fixture
def remotes(tmp_path: Path, vault: Path) -> dict[str, Path]:
    return {name: remote_for(tmp_path, vault / f"{name}-repo") for name in ("demo", "other")}


@pytest.fixture
def night_hub(vault: Path, notifier: Recorder, remotes: dict[str, Path]) -> Hub:
    return make_hub(vault, notifier)


def pushes(hub: Hub) -> dict[str, dict]:
    return {r["project"]: r for r in asyncio.run(hub.pushes())}


def test_push_lists_ahead_with_commits(vault: Path, night_hub: Hub) -> None:
    commit(vault / "demo-repo", "add the parser")
    rows = pushes(night_hub)
    assert list(rows) == ["demo"]  # other has nothing ahead: left out
    row = rows["demo"]
    assert row["base"] == "main" and row["upstream"] == "origin/main"
    assert (row["ahead"], row["behind"]) == (1, 0)
    assert [c.split(" ", 1)[1] for c in row["commits"]] == ["add the parser"]
    assert row["can_push"] and row["reason"] is None and row["more"] == 0


def test_push_caps_commit_lines(vault: Path, night_hub: Hub) -> None:
    for n in range(23):
        commit(vault / "demo-repo", f"c{n}")
    row = pushes(night_hub)["demo"]
    assert (row["ahead"], len(row["commits"]), row["more"]) == (23, 20, 3)
    assert row["commits"][0].endswith(" c22")


def test_push_no_upstream_behind_local_only(
    tmp_path: Path, vault: Path, notifier: Recorder, remotes: dict[str, Path]
) -> None:
    hub = make_hub(vault, notifier, "push: false\n")
    demo, other = vault / "demo-repo", vault / "other-repo"
    commit(demo, "mine")
    commit(other, "local work")
    rows = pushes(hub)
    assert rows["other"]["reason"] == "local only" and not rows["other"]["can_push"]
    # Behind: the remote got a commit, fetched; demo has its own: diverged.
    clone = tmp_path / "clone"
    git(tmp_path, "clone", "-q", "-b", "main", str(remotes["demo"]), str(clone))
    git(
        clone,
        "-c",
        "user.name=t",
        "-c",
        "user.email=t@t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "x",
    )
    git(clone, "push", "-q", "origin", "main")
    git(demo, "fetch", "-q")
    row = pushes(hub)["demo"]
    assert (row["ahead"], row["behind"]) == (1, 1)
    assert row["reason"] == "behind: pull first" and not row["can_push"]
    assert row["fetched_at"]
    # No upstream: ahead counts what no remote has.
    git(demo, "branch", "-q", "--unset-upstream")
    row = pushes(hub)["demo"]
    assert row["upstream"] is None and row["ahead"] == 1
    assert row["reason"] == "no upstream" and not row["can_push"]


def test_push_repo_missing_listed(vault: Path, night_hub: Hub) -> None:
    shutil.rmtree(vault / "other-repo")
    row = pushes(night_hub)["other"]
    assert row["reason"] == "repo missing" and not row["can_push"]


def test_get_push_api(vault: Path, night_hub: Hub) -> None:
    commit(vault / "other-repo", "ship it")
    with TestClient(create_app(night_hub)) as client:
        body = client.get("/push").json()
    assert body["as_of"] == "the last fetch"
    assert [r["project"] for r in body["projects"]] == ["other"]


def test_nothing_pushed_by_listing(vault: Path, night_hub: Hub, remotes: dict[str, Path]) -> None:
    before = sha(remotes["demo"], "main")
    commit(vault / "demo-repo", "x")
    pushes(night_hub)
    assert sha(remotes["demo"], "main") == before
