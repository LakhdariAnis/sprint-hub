"""A parallel sprint (1201): its own branch from base, its own folder, with real git repos."""

import subprocess
from pathlib import Path

import pytest

from hubd.daemon import _branch_off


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
