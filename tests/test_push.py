"""Night push (812): what each project's base has that its upstream has not, and pushing it."""

import ast
import asyncio
import re
import shutil
from pathlib import Path

import pytest
from conftest import Recorder
from fastapi.testclient import TestClient
from test_sprint_branch import git, sha

from hubd.api import create_app
from hubd.daemon import Hub
from hubd.runners.fake import FakeRunner
from hubd.states import InvalidTransition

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


def remote_commit(tmp_path: Path, bare: Path, message: str) -> str:
    """A commit on the remote's main from another clone; the project does not fetch it."""
    clone = tmp_path / f"clone-{bare.stem}"
    git(tmp_path, "clone", "-q", "-b", "main", str(bare), str(clone))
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
        message,
    )
    git(clone, "push", "-q", "origin", "main")
    return sha(clone, "main")


def test_push_moves_remote_only_base(vault: Path, night_hub: Hub, remotes: dict[str, Path]) -> None:
    demo = vault / "demo-repo"
    git(demo, "config", "push.followTags", "true")
    for branch in ("sprint/2", "step/201-a"):
        git(demo, "branch", branch)
        commit(demo, f"work on {branch}", branch)
    commit(demo, "approved")
    git(demo, "tag", "-a", "v9", "-m", "v9")
    with night_hub.subscribe() as queue:
        row = asyncio.run(night_hub.push("demo"))
        event = queue.get_nowait()
    assert sha(remotes["demo"], "main") == sha(demo, "main")
    assert (row["ahead"], row["can_push"]) == (0, False)
    assert event["type"] == "push" and event["project"] == "demo"
    assert git(remotes["demo"], "for-each-ref", "--format=%(refname)") == "refs/heads/main"
    assert "demo" not in pushes(night_hub)


@pytest.mark.parametrize("why", ["local only", "no upstream", "behind: pull first", "nothing"])
def test_push_refused(
    tmp_path: Path, vault: Path, notifier: Recorder, remotes: dict[str, Path], why: str
) -> None:
    hub = make_hub(vault, notifier, "push: false\n" if why == "local only" else "")
    other = vault / "other-repo"
    if why != "nothing":
        commit(other, "local work")
    if why == "no upstream":
        git(other, "branch", "-q", "--unset-upstream")
    if why == "behind: pull first":
        remote_commit(tmp_path, remotes["other"], "theirs")
        git(other, "fetch", "-q")
    before = sha(remotes["other"], "main")
    reason = "nothing to push" if why == "nothing" else why
    with pytest.raises(InvalidTransition, match=f"other: {reason}"):
        asyncio.run(hub.push("other"))
    assert sha(remotes["other"], "main") == before
    with TestClient(create_app(hub)) as client:
        response = client.post("/projects/other/push")
    assert response.status_code == 409 and response.json()["detail"] == f"other: {reason}"
    assert sha(remotes["other"], "main") == before


def test_failed_push_gives_git_error_and_never_forces(
    tmp_path: Path, vault: Path, night_hub: Hub, remotes: dict[str, Path]
) -> None:
    theirs = remote_commit(tmp_path, remotes["demo"], "theirs")  # not fetched: hubd can't see it
    commit(vault / "demo-repo", "mine")
    assert pushes(night_hub)["demo"]["can_push"]
    with pytest.raises(InvalidTransition) as exc:
        asyncio.run(night_hub.push("demo"))
    assert exc.value.reason.startswith("error: failed to push")
    assert sha(remotes["demo"], "main") == theirs


def test_post_push_api(vault: Path, night_hub: Hub, remotes: dict[str, Path]) -> None:
    commit(vault / "other-repo", "ship it")
    with TestClient(create_app(night_hub)) as client:
        response = client.post("/projects/other/push")
        assert response.status_code == 200 and response.json()["ahead"] == 0
        assert client.get("/push").json()["projects"] == []
        assert client.post("/projects/nope/push").status_code == 404
    assert sha(remotes["other"], "main") == sha(vault / "other-repo", "main")


def test_push_all_goes_on_after_a_failure(
    tmp_path: Path, vault: Path, notifier: Recorder, remotes: dict[str, Path]
) -> None:
    (vault / "third-repo").mkdir()
    remotes["third"] = remote_for(tmp_path, vault / "third-repo")
    (vault / "projects" / "third").mkdir()
    (vault / "projects" / "third" / "project.md").write_text(
        OTHER.replace("other", "third").replace("---\nname", "---\npush: false\nname")
    )
    hub = make_hub(vault, notifier)
    remote_commit(tmp_path, remotes["demo"], "theirs")  # demo's push is rejected
    for name in ("demo", "other", "third"):
        commit(vault / f"{name}-repo", "mine")
    third = sha(remotes["third"], "main")
    with TestClient(create_app(hub)) as client:
        body = client.post("/push").json()
    rows = {r["project"]: r for r in body["projects"]}
    assert list(rows) == ["demo", "other"]  # third is local only: not tried
    assert not rows["demo"]["pushed"] and rows["demo"]["error"].startswith("error: failed")
    assert rows["other"]["pushed"] and rows["other"]["error"] is None
    assert sha(remotes["other"], "main") == sha(vault / "other-repo", "main")
    assert sha(remotes["third"], "main") == third


def test_git_push_only_in_the_push_function() -> None:
    """hubd never pushes by itself: `git push` is in `night.push` and nowhere else."""
    root = Path(__file__).parent.parent
    pattern = re.compile(r"""git push|git[^\n]*["']push["']""")
    hits = []
    for path in [*(root / "src").rglob("*.py"), *(root / "scripts").rglob("*.py")]:
        source = path.read_text()
        functions = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.FunctionDef)]
        for n, line in enumerate(source.splitlines(), 1):
            if pattern.search(line):
                inside = [f.name for f in functions if f.lineno <= n <= (f.end_lineno or 0)]
                hits.append((path.relative_to(root).as_posix(), inside[-1] if inside else None))
    assert hits and set(hits) == {("src/hubd/night.py", "push")}
