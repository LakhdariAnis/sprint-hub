"""A parallel sprint (1201): its own branch from base, its own folder, with real git repos."""

import shutil
import subprocess
from pathlib import Path

import pytest

from hubd import folder
from hubd.daemon import _branch_off
from hubd.states import InvalidTransition
from hubd.vault import worktrees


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
    tree = folder.path(tmp_path / "trees", "demo", 3)
    folder.make(ignoring, tree, "step/301-a")
    assert tree == tmp_path / "trees" / "demo" / "sprint-3"
    assert git(tree, "branch", "--show-current") == "step/301-a"
    assert git(tree, "status", "--porcelain") == ""
    for name in folder.LINKS:
        assert (tree / name).is_symlink() and (tree / name).resolve() == ignoring / name
    assert git(ignoring, "branch", "--show-current") == "main"
    assert git(ignoring, "status", "--porcelain") == ""


def test_folder_there_already_keeps_its_branch(ignoring: Path, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    folder.make(ignoring, tree, "step/301-a")
    exclude = (ignoring / ".git" / "info" / "exclude").read_text()
    (tree / "work.md").write_text("half done\n")
    folder.make(ignoring, tree, "step/302-b")
    assert git(tree, "branch", "--show-current") == "step/301-a"
    assert (tree / "work.md").read_text() == "half done\n"
    assert (ignoring / ".git" / "info" / "exclude").read_text() == exclude


def test_folder_deleted_by_hand_is_made_again(ignoring: Path, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    folder.make(ignoring, tree, "step/301-a")
    shutil.rmtree(tree)
    folder.make(ignoring, tree, "step/301-a")
    assert git(tree, "status", "--porcelain") == ""
    assert (ignoring / ".claude" / "commands" / "sprint-301.md").is_file()


def test_folder_of_something_else_is_refused_and_kept(ignoring: Path, tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    tree.mkdir()
    (tree / "notes.md").write_text("mine\n")
    with pytest.raises(InvalidTransition, match="already exists"):
        folder.make(ignoring, tree, "step/301-a")
    assert [p.name for p in tree.iterdir()] == ["notes.md"]


def test_folder_branch_open_in_the_main_folder_is_refused(ignoring: Path, tmp_path: Path) -> None:
    git(ignoring, "switch", "-q", "step/301-a")
    with pytest.raises(InvalidTransition, match="step/301-a"):
        folder.make(ignoring, tmp_path / "tree", "step/301-a")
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
    folder.make(plain, tree, "step/301-a")
    assert not (tree / "sprint").is_symlink()
    assert (tree / "sprint" / "301-a.md").read_text() == "# Step 301\n"
    assert git(tree, "status", "--porcelain") == ""
    assert (exclude.read_text() if exclude.exists() else None) == before


def test_folder_paths_with_spaces(ignoring: Path, tmp_path: Path) -> None:
    repo = ignoring.rename(tmp_path / "my repo")
    tree = tmp_path / "my trees" / "sprint-3"
    folder.make(repo, tree, "step/301-a")
    folder.make(repo, tree, "step/301-a")
    assert (tree / "sprint").resolve() == repo / "sprint"
    assert git(tree, "status", "--porcelain") == ""
    assert worktrees(repo) == [tree]
