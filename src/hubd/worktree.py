"""The folder of a parallel sprint (1201): a git worktree, with the project's local files linked in.

Its path never changes: Claude finds a chat to resume by the folder it ran in.
It is set up once by the project's `sprint/setup.sh`, and removed after the sprint's approve (1202).

The same for the chat of a finished step whose folder another step holds (1611b): `step_path`.
"""

import asyncio
import os
import signal
import subprocess
from contextlib import suppress
from pathlib import Path

from hubd import session
from hubd.importer import git
from hubd.states import InvalidTransition
from hubd.vault import STEP_FOLDER

ROOT = Path.home() / ".local" / "share" / "sprint-hub" / "worktrees"
# What a worktree lacks when git ignores it, and a path that tells whether git does.
LINKS = {
    "sprint": "sprint/x.md",
    ".claude/commands": ".claude/commands/x.md",
    ".claude/settings.local.json": ".claude/settings.local.json",
}

SETUP = "sprint/setup.sh"  # in the repo, never in the vault: a synced file must not be a command
SETUP_MINUTES = 10


class NeedsSetup(Exception):
    """`folder` is made, its `sprint/setup.sh` has not run yet: too long to run under a lock."""

    def __init__(self, repo: Path, folder: Path):
        super().__init__(f"{folder} is not set up")
        self.repo, self.folder = repo, folder


def path(root: Path, project: str, sprint: int) -> Path:
    return root / project / f"sprint-{sprint}"


def step_path(root: Path, project: str, step_id: str) -> Path:
    return root / project / f"step-{step_id}"


def make(repo: Path, folder: Path, branch: str, detach: bool = False) -> None:
    """The worktree `folder` of `repo`, made on `branch` unless it is there already, and its links.

    A folder that is there keeps its branch and files: a run switches by itself. `detach`: at the
    branch's commit, not on it.
    """
    repo = repo.resolve()  # the links point at it
    try:
        if not _ours(repo, folder):
            folder.parent.mkdir(parents=True, exist_ok=True)
            if not folder.exists():  # deleted by hand: git still has it on its list
                git(repo, "worktree", "remove", str(folder))
            _add(repo, folder, branch, detach)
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


def make_own(repo: Path, folder: Path, step_id: str, branch: str) -> None:
    """`make` for the chat of one finished step. Git opens a branch in one folder only: while it is
    still open in another one, the chat works beside it, and `land` moves the branch afterwards."""
    was = git(repo, "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}")
    open_ = f"branch refs/heads/{branch}" in git(repo, "worktree", "list", "--porcelain")
    make(repo, folder, branch, detach=open_)
    if not (mark := _git_dir(folder) / STEP_FOLDER).exists():
        mark.write_text(f"{step_id}\n{was}\n")


def let_go(folder: Path, branch: str) -> None:
    """The chat opened `branch` itself: free it for a merge, its files stay as they are."""
    if git(folder, "branch", "--show-current") == branch:
        git(folder, "checkout", "-q", "--detach")


def land(folder: Path, branch: str) -> None:
    """Commits made beside `branch` (`make_own`) go on it; refuses while it is open elsewhere."""
    if git(folder, "branch", "--show-current"):
        return
    if git(folder, "rev-list", "--count", f"refs/heads/{branch}..HEAD") == "0":
        return
    done = subprocess.run(  # moves it forward only, and never a branch another folder has open
        ["git", "fetch", "-q", "--no-write-fetch-head", ".", f"HEAD:refs/heads/{branch}"],
        cwd=folder,
        capture_output=True,
        text=True,
    )
    if done.returncode:
        used = f"branch refs/heads/{branch}" in git(folder, "worktree", "list", "--porcelain")
        why = "is open in another folder" if used else "has other commits by now"
        raise InvalidTransition(f"{branch} {why}, the chat's commits are in {folder}")


def changed(folder: Path) -> str | None:
    """`uncommitted changes in a.txt, b.txt`; None: everything is committed."""
    if not (lines := git(folder, "status", "--porcelain").splitlines()):
        return None
    return f"uncommitted changes in {', '.join(c.split(maxsplit=1)[1] for c in lines)}"


def _add(repo: Path, folder: Path, branch: str, detach: bool) -> None:
    done = subprocess.run(
        ["git", "worktree", "add", "-q", *(["--detach"] if detach else []), str(folder), branch],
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


def _git_dir(folder: Path) -> Path:
    """Git's own folder of this worktree: gone with it, so a new one is set up again."""
    return Path(git(folder, "rev-parse", "--path-format=absolute", "--git-dir"))


def needs_setup(repo: Path, folder: Path) -> bool:
    return (repo / SETUP).is_file() and not (_git_dir(folder) / "hubd-setup-done").exists()


async def setup(repo: Path, folder: Path) -> None:
    """Run the repo's `sprint/setup.sh` in `folder`; refuses with its last line when it fails."""
    repo = repo.resolve()
    env = {**await asyncio.to_thread(session.env), "MAIN_REPO": str(repo)}
    env.pop("VIRTUAL_ENV", None)  # hubd's own: `uv pip` would install into it
    log = _git_dir(folder) / "hubd-setup.log"
    try:
        with log.open("wb") as out:
            process = await asyncio.create_subprocess_exec(
                "bash",
                str(repo / SETUP),
                cwd=folder,
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=out,
                start_new_session=True,
            )
        try:
            code = await asyncio.wait_for(process.wait(), SETUP_MINUTES * 60)
        except BaseException as exc:  # too long, or hubd stops
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGKILL)
            await process.wait()
            if not isinstance(exc, TimeoutError):
                raise
            why = f"over {SETUP_MINUTES} minutes"
            raise InvalidTransition(f"{SETUP} failed: {why}; all of it: {log}") from exc
        if code:
            lines = log.read_text(errors="replace").strip().splitlines()
            why = lines[-1].strip() if lines else f"exit code {code}"
            raise InvalidTransition(f"{SETUP} failed: {why}; all of it: {log}")
        (log.parent / "hubd-setup-done").touch()
    except OSError as exc:
        raise InvalidTransition(f"{SETUP} did not run: {exc}") from exc


def remove(repo: Path, folder: Path) -> str | None:
    """Remove the worktree `folder`, its links first; why it stays, None when it is gone.

    Git refuses with uncommitted changes. What git ignores in it goes too, a link's target never.
    """
    repo = repo.resolve()
    if not _ours(repo, folder):
        return None
    try:
        for name in LINKS:
            if (link := folder / name).is_symlink():
                link.unlink()
        done = subprocess.run(
            ["git", "worktree", "remove", str(folder)], cwd=repo, capture_output=True, text=True
        )
        if not done.returncode:
            return None
        why = (done.stderr or done.stdout).strip() or "git worktree remove failed"
        why = changed(folder) or why
        _link(repo, folder)  # it stays: usable as before
        return why
    except OSError as exc:
        return str(exc)
