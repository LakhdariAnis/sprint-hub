"""A parallel sprint (1201): its own branch from base, its own folder, with real git repos."""

import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import Recorder

from hubd import worktree
from hubd.daemon import Hub, _branch_off
from hubd.model import State
from hubd.runners.fake import FakeRunner
from hubd.states import InvalidTransition
from hubd.vault import live_file, made_for, worktrees


def git(repo: Path, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def commit(repo: Path, message: str) -> None:
    git(repo, "commit", "-q", "--allow-empty", "-m", message)


@pytest.fixture
def plain(tmp_path: Path) -> Path:
    """A repo on main; sprint/2 is ahead of it, not approved."""
    repo = tmp_path / "plain"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@hubd.invalid")
    commit(repo, "start")
    git(repo, "switch", "-q", "-c", "sprint/2")
    commit(repo, "201 work")
    git(repo, "switch", "-q", "main")
    return repo


def test_a_parallel_sprint_starts_from_base(plain: Path) -> None:
    _branch_off(plain, "main", "sprint/3", "step/301-a", [3])
    assert git(plain, "rev-parse", "sprint/3", "step/301-a") == "\n".join(
        [git(plain, "rev-parse", "main")] * 2
    )


def test_a_normal_sprint_skips_a_parallel_one(plain: Path) -> None:
    git(plain, "switch", "-q", "-c", "sprint/3")
    commit(plain, "301 work")
    git(plain, "switch", "-q", "main")
    _branch_off(plain, "main", "sprint/4", "step/401-a", [3])
    assert git(plain, "rev-parse", "sprint/4") == git(plain, "rev-parse", "sprint/2")


@pytest.fixture
def ignoring(plain: Path) -> Path:
    """`plain`, with `sprint/`, the commands and the local settings there and ignored."""
    (plain / ".gitignore").write_text("sprint/\n.claude/commands/\n.claude/settings.local.json\n")
    git(plain, "add", ".gitignore")
    git(plain, "commit", "-q", "-m", "ignore")
    (plain / "sprint" / "progress").mkdir(parents=True)
    (plain / ".claude" / "commands").mkdir(parents=True)
    (plain / ".claude" / "commands" / "sprint-301.md").write_text("Do it\n")
    (plain / ".claude" / "settings.local.json").write_text("{}\n")
    git(plain, "branch", "step/301-a")
    git(plain, "branch", "step/302-b")
    return plain


def test_folder_links_what_git_ignores(ignoring: Path, tmp_path: Path) -> None:
    tree = worktree.path(tmp_path / "trees", "demo", 3)
    worktree.make(ignoring, tree, "step/301-a")
    assert tree == tmp_path / "trees" / "demo" / "sprint-3"
    assert git(tree, "branch", "--show-current") == "step/301-a"
    assert git(tree, "status", "--porcelain") == ""
    for name in worktree.LINKS:
        assert (tree / name).is_symlink() and (tree / name).resolve() == ignoring / name
    assert git(ignoring, "branch", "--show-current") == "main"
    assert git(ignoring, "status", "--porcelain") == ""


def test_folder_there_already_keeps_its_branch(ignoring: Path, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    worktree.make(ignoring, tree, "step/301-a")
    exclude = (ignoring / ".git" / "info" / "exclude").read_text()
    (tree / "work.md").write_text("half done\n")
    worktree.make(ignoring, tree, "step/302-b")
    assert git(tree, "branch", "--show-current") == "step/301-a"
    assert (tree / "work.md").read_text() == "half done\n"
    assert (ignoring / ".git" / "info" / "exclude").read_text() == exclude


def test_folder_deleted_by_hand_is_made_again(ignoring: Path, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    worktree.make(ignoring, tree, "step/301-a")
    shutil.rmtree(tree)
    worktree.make(ignoring, tree, "step/301-a")
    assert git(tree, "status", "--porcelain") == ""
    assert (ignoring / ".claude" / "commands" / "sprint-301.md").is_file()


def test_folder_of_something_else_is_refused_and_kept(ignoring: Path, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "notes.md").write_text("mine\n")
    with pytest.raises(InvalidTransition, match="already exists"):
        worktree.make(ignoring, tree, "step/301-a")
    assert [p.name for p in tree.iterdir()] == ["notes.md"]


def test_folder_branch_open_in_the_main_folder_is_refused(ignoring: Path, tmp_path: Path) -> None:
    git(ignoring, "switch", "-q", "step/301-a")
    with pytest.raises(InvalidTransition, match="step/301-a"):
        worktree.make(ignoring, tmp_path / "tree", "step/301-a")
    assert not (tmp_path / "tree").exists()


def test_folder_no_link_for_committed_files(plain: Path, tmp_path: Path) -> None:
    (plain / "sprint").mkdir()
    (plain / "sprint" / "301-a.md").write_text("# Step 301\n")
    git(plain, "add", "sprint")
    git(plain, "commit", "-q", "-m", "specs")
    git(plain, "branch", "step/301-a")
    exclude = plain / ".git" / "info" / "exclude"
    before = exclude.read_text() if exclude.exists() else None
    tree = tmp_path / "tree"
    worktree.make(plain, tree, "step/301-a")
    assert not (tree / "sprint").is_symlink()
    assert (tree / "sprint" / "301-a.md").read_text() == "# Step 301\n"
    assert git(tree, "status", "--porcelain") == ""
    assert (exclude.read_text() if exclude.exists() else None) == before


def test_folder_paths_with_spaces(ignoring: Path, tmp_path: Path) -> None:
    repo = ignoring.rename(tmp_path / "my repo")
    tree = tmp_path / "my trees" / "sprint-3"
    worktree.make(repo, tree, "step/301-a")
    worktree.make(repo, tree, "step/301-a")
    assert (tree / "sprint").resolve() == repo / "sprint"
    assert git(tree, "status", "--porcelain") == ""
    assert worktrees(repo) == [tree]


# The hub: sprint 2 is the project's normal one, sprint 3 runs in its own folder.


def step_file(step_id: str, branch: str) -> str:
    return (
        f"---\nstep: {step_id}\ntitle: Step {step_id}\nstate: todo\nby: claude\nmodel: sonnet\n"
        f"branch: {branch}\n---\n\n## Runs\n\n## Review\nverdict:\ncomment:\n"
    )


@pytest.fixture
def repo(vault: Path) -> Path:
    """demo-repo on main, `sprint/` ignored; 201, 202 and 301, 302 todo; `parallel: [3]`."""
    repo = vault / "demo-repo"
    (repo / ".gitignore").write_text("sprint/\n.claude/commands/\n")
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.name", "test")
    git(repo, "config", "user.email", "test@hubd.invalid")
    git(repo, "add", ".gitignore")
    git(repo, "commit", "-q", "-m", "start")
    for step_id in ("201", "202", "301", "302"):
        steps = vault / "projects" / "demo" / "steps"
        (steps / f"{step_id}.md").write_text(step_file(step_id, f"step/{step_id}-x"))
        spec = repo / "sprint" / f"{step_id}-x.md"
        spec.write_text(f"# Step {step_id}\n\n## Tasks\n- Do it\n")
    project = vault / "projects" / "demo" / "project.md"
    text = project.read_text()
    project.write_text(text.replace("merge:", "review: sprint\nparallel: [3]\nmerge:"))
    return repo


@pytest.fixture
def hub(vault: Path, repo: Path, tmp_path_factory: pytest.TempPathFactory) -> Hub:
    trees = tmp_path_factory.mktemp("trees")
    return Hub(vault, lambda ended: Where(ended, delay=0), Recorder(), folders=trees)


class Where(FakeRunner):
    """A FakeRunner that keeps the folder of each run."""

    async def start(self, step, session_id, model, cwd, *args, **kwargs) -> None:
        self.cwds = [*getattr(self, "cwds", []), cwd]
        await super().start(step, session_id, model, cwd, *args, **kwargs)

    async def resume(self, step, session_id, cwd, *args, **kwargs) -> None:
        self.cwds = [*getattr(self, "cwds", []), cwd]
        await super().resume(step, session_id, cwd, *args, **kwargs)


async def ended(hub: Hub, step_id: str) -> None:
    await asyncio.wait_for(asyncio.gather(*hub.runner.tasks.values()), 10)
    assert hub.entry("demo", step_id).step.state == State.done


def test_start_runs_a_parallel_sprint_in_its_folder(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await hub.start("demo", "201")
        await ended(hub, "201")
        git(repo, "switch", "-q", "sprint/2")
        commit(repo, "201 work")  # sprint 2 is ahead of main and not approved
        git(repo, "switch", "-q", "main")
        before = git(repo, "status", "--porcelain", "--branch"), git(repo, "rev-parse", "HEAD")
        await hub.start("demo", "301")
        await ended(hub, "301")
        after = git(repo, "status", "--porcelain", "--branch"), git(repo, "rev-parse", "HEAD")
        assert after == before

    asyncio.run(main())
    tree = hub.folders / "demo" / "sprint-3"
    assert hub.runner.cwds == [repo, tree]
    assert git(repo, "rev-parse", "sprint/3") == git(repo, "rev-parse", "main")
    assert git(tree, "branch", "--show-current") == "step/301-x"
    assert git(tree, "status", "--porcelain") == ""
    assert (repo / "sprint" / "progress" / "301.md").is_file()  # FakeRunner wrote it in the folder


def test_reopen_and_rerun_use_the_same_folder(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await hub.start("demo", "301")
        await ended(hub, "301")
        tree = hub.runner.cwds[0]
        shutil.rmtree(tree)  # gone: made again at the same path
        await hub.reopen("demo", "301")
        await ended(hub, "301")
        await hub.request_changes("demo", "301", "shorter")
        await hub.start("demo", "301")
        await ended(hub, "301")
        assert hub.runner.cwds == [tree] * 3

    asyncio.run(main())


def test_work_in_the_folder_merges_from_the_main_repo(hub: Hub, repo: Path) -> None:
    async def main() -> None:
        await hub.start("demo", "301")
        tree = hub.runner.cwds[0]
        commit(tree, "301 work")
        await ended(hub, "301")
        step = hub.entry("demo", "301").step
        assert step.sprint_commit and step.sprint_note is None
        assert "301 work" in git(repo, "log", "--format=%s", "sprint/3")
        # The rerun starts from the whole sprint, though its branch is open in the folder.
        blob = git(repo, "rev-parse", "main^{tree}")
        extra = git(repo, "commit-tree", blob, "-p", "sprint/3", "-m", "302 work")
        git(repo, "update-ref", "refs/heads/sprint/3", extra)
        await hub.request_changes("demo", "301", "again", whole=True)
        assert "302 work" in git(tree, "log", "--format=%s")
        assert "Not merged" not in [title for title, _ in hub.notifier.sent]

    asyncio.run(main())
    assert git(repo, "branch", "--show-current") == "main"


def test_commands_missing_in_the_folder_refuse_the_start(hub: Hub, repo: Path) -> None:
    seen = []

    def refusal(step_id: str, cwd: Path, *_: object) -> str | None:
        seen.append(cwd)
        return None if cwd == repo else "no command there"

    hub.runner.refusal = refusal
    with pytest.raises(InvalidTransition, match="no command there"):
        asyncio.run(hub.start("demo", "301"))
    assert seen == [repo, hub.folders / "demo" / "sprint-3"]
    assert hub.entry("demo", "301").step.state == State.todo


def test_a_project_without_parallel_runs_in_its_repo(hub: Hub, repo: Path) -> None:
    hub.index.projects["demo"].parallel = []
    asyncio.run(hub.start("demo", "301"))
    assert hub.runner.cwds == [repo]
    assert worktrees(repo) == [] and not (hub.folders / "demo").exists()


@pytest.mark.parametrize("kind", ["linked", "linked in the vault", "committed"])
def test_a_tick_in_the_folder_shows_once(hub: Hub, repo: Path, kind: str) -> None:
    if kind == "linked in the vault":  # the demo's: watched with the vault
        hub.folders = hub.vault / "worktrees"
    if kind == "committed":
        git(repo, "add", "-f", "sprint")
        git(repo, "commit", "-q", "-m", "specs")
    tree = hub.folders / "demo" / "sprint-3"
    git(repo, "branch", "step/301-x")
    worktree.make(repo, tree, "step/301-x")
    assert (tree / "sprint" in hub._repo_dirs()) == (kind == "committed")
    assert repo / "sprint" in hub._repo_dirs()

    async def main() -> list[dict]:
        stop = asyncio.Event()
        watch = asyncio.create_task(hub.watch(stop))
        await asyncio.sleep(0.5)
        path = tree / "sprint" / "progress" / "301.md"
        path.parent.mkdir(exist_ok=True)
        path.write_text("- [ ] one\n")
        await asyncio.sleep(1.5)
        got = []
        with hub.subscribe() as queue:
            path.write_text("- [x] one\n")
            await asyncio.sleep(1.5)
            while not queue.empty():
                got.append(queue.get_nowait())
        stop.set()
        await asyncio.wait_for(watch, 5)
        return got

    ticks = [e for e in asyncio.run(main()) if e["type"] == "tasks"]
    assert [(e["step"], e["tasks"][0]["state"]) for e in ticks] == [("301", "done")]


def test_the_checklist_of_another_step_is_not_read_there(repo: Path, tmp_path: Path) -> None:
    """A project that commits `sprint/`: the new folder's files are new, their text is old."""
    (repo / "sprint" / "progress").mkdir(exist_ok=True)
    (repo / "sprint" / "progress" / "202.md").write_text("- [x] a\n")
    git(repo, "add", "-f", "sprint")
    git(repo, "commit", "-q", "-m", "specs")
    git(repo, "branch", "step/201-x")
    tree = tmp_path / "step-201"
    worktree.make_own(repo, tree, "201", "step/201-x")
    assert made_for(tree) == ("201", git(repo, "rev-parse", "main"))
    (tree / "sprint" / "progress" / "201.md").write_text("- [ ] a\n")
    (tree / "sprint" / "progress" / "202.md").write_text("- [ ] old\n")
    assert live_file(repo, "progress", "202") == repo / "sprint" / "progress" / "202.md"
    assert live_file(repo, "progress", "201") == tree / "sprint" / "progress" / "201.md"
