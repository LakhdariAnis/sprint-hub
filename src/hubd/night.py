"""Night push (812): what each project's base has that its upstream has not, and pushing it.

Read from local refs only, as of the last fetch: listing never touches the network.
"""

import os
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from hubd.importer import git
from hubd.model import Project
from hubd.states import InvalidTransition

SHOWN = 20  # commit lines listed per project, then "and N more"
TIMEOUT = 120  # seconds a push may take


def state(name: str, repo: Path, settings: Project) -> dict:
    """`base` against its upstream: ahead, behind, the commits, `can_push` or why not."""
    base = settings.base
    row = {
        "project": name,
        "base": base,
        "upstream": None,
        "ahead": 0,
        "behind": 0,
        "commits": [],
        "more": 0,
        "fetched_at": None,
        "can_push": False,
        "reason": None,
    }
    if not repo.is_dir():
        return row | {"reason": "repo missing"}
    if not git(repo, "rev-parse", "--verify", "-q", f"refs/heads/{base}"):
        return row | {"reason": f"no branch {base}"}
    upstream = git(repo, "rev-parse", "--abbrev-ref", f"{base}@{{upstream}}") or None
    local = git(repo, "config", f"branch.{base}.remote") == "."
    # No upstream: ahead is what no remote branch has.
    span = [f"{upstream}..{base}"] if upstream else [base, "--not", "--remotes"]
    ahead = int(git(repo, "rev-list", "--count", *span) or 0)
    behind = int(git(repo, "rev-list", "--count", f"{base}..{upstream}") or 0) if upstream else 0
    fetch_head = repo / git(repo, "rev-parse", "--git-path", "FETCH_HEAD")
    reason = (
        "local only"
        if not settings.push
        else "no upstream"
        if not upstream
        else f"upstream {upstream} is a local branch"
        if local
        else "behind: pull first"
        if behind
        else None
    )
    return row | {
        "upstream": upstream,
        "ahead": ahead,
        "behind": behind,
        "commits": git(repo, "log", f"-{SHOWN}", "--format=%h %s", *span).splitlines(),
        "more": max(ahead - SHOWN, 0),
        "fetched_at": datetime.fromtimestamp(fetch_head.stat().st_mtime, UTC).isoformat(
            timespec="seconds"
        )
        if fetch_head.is_file()
        else None,
        "can_push": reason is None and ahead > 0,
        "reason": reason,
    }


def push(repo: Path, base: str) -> None:
    """The one `git push` hubd runs: `base` to its upstream, fast-forward only, no tags.

    Only `refs/heads/<base>` goes: no other branch, never `--force`. A refusal raises git's
    last error line; the remote is unchanged.
    """
    remote = git(repo, "config", f"branch.{base}.remote")
    into = git(repo, "config", f"branch.{base}.merge")
    if not remote or remote == "." or not into:
        raise InvalidTransition(f"{base} has no remote upstream")
    try:
        result = subprocess.run(
            ["git", "push", "--no-follow-tags", remote, f"refs/heads/{base}:{into}"],
            cwd=repo,
            capture_output=True,
            text=True,
            timeout=TIMEOUT,
            env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},  # no password prompt: it fails
        )
    except subprocess.TimeoutExpired:
        raise InvalidTransition(f"git push: no answer in {TIMEOUT} s") from None
    if result.returncode:
        lines = [x for x in (result.stderr or result.stdout).splitlines() if x.strip()]
        errors = [x for x in lines if not x.startswith("hint:")] or ["git push failed"]
        raise InvalidTransition(errors[-1].strip())
