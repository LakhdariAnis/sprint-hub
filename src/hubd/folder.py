"""The folder of a parallel sprint (1201): a git worktree, with the project's local files linked in.

Its path never changes: Claude finds a chat to resume by the folder it ran in.
"""

import subprocess
from pathlib import Path

from hubd.importer import git
from hubd.states import InvalidTransition

ROOT = Path.home() / ".local" / "share" / "sprint-hub" / "worktrees"
# What a worktree lacks when git ignores it, and a path that tells whether git does.
LINKS = {
    "sprint": "sprint/x.md",
    ".claude/commands": ".claude/commands/x.md",
    ".claude/settings.local.json": ".claude/settings.local.json",
}


def path(root: Path, project: str, sprint: int) -> Path:
    return root / project / f"sprint-{sprint}"


def make(repo: Path, folder: Path, branch: str) -> None:
    """The worktree `folder` of `repo`, made on `branch` unless it is there already, and its links.

    A folder that is there keeps its branch and files: a run switches by itself.
    """
    repo = repo.resolve()  # the links point at it
    try:
        if not _ours(repo, folder):
            folder.parent.mkdir(parents=True, exist_ok=True)
            if not folder.exists():  # deleted by hand: git still has it on its list
                git(repo, "worktree", "remove", str(folder))
            _add(repo, folder, branch)
        _link(repo, folder)
    except OSError as exc:
        raise InvalidTransition(f"folder {folder} not made: {exc}") from exc


def _ours(repo: Path, folder: Path) -> bool:
    """`folder` is on disk and a worktree of `repo`."""
    if not (folder / ".git").is_file():
        return False
    listed = git(repo, "worktree", "list", "--porcelain").splitlines()
    trees = [Path(t.removeprefix("worktree ")) for t in listed if t.startswith("worktree ")]
    return folder.resolve() in [t.resolve() for t in trees]


def _add(repo: Path, folder: Path, branch: str) -> None:
    done = subprocess.run(
        ["git", "worktree", "add", "-q", str(folder), branch],
        cwd=repo,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        why = (done.stderr or done.stdout).strip() or "git worktree add failed"
        raise InvalidTransition(f"folder {folder} not made: {why}")


def _link(repo: Path, folder: Path) -> None:
    """Link what git ignores in `repo`; files the project commits are in the worktree already."""
    exclude = []
    for name, probe in LINKS.items():
        target, link = repo / name, folder / name
        if not target.exists() or git(repo, "ls-files", "--", name):
            continue
        if not git(repo, "check-ignore", probe):
            continue
        if not link.exists() and not link.is_symlink():
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(target)
        # `sprint/` in a .gitignore matches a folder, not a link.
        if link.is_symlink() and not git(folder, "check-ignore", name):
            exclude.append(f"/{name}")
    if exclude:  # one file for the repo and all its worktrees
        file = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-path", "info/exclude"))
        file.parent.mkdir(parents=True, exist_ok=True)
        text = file.read_text() if file.is_file() else ""
        gap = "\n" if text and not text.endswith("\n") else ""
        file.write_text(text + gap + "\n".join(exclude) + "\n")
