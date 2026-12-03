"""Night push (812): what each project's base has that its upstream has not, and pushing it.

Read from local refs only, as of the last fetch: listing never touches the network.
"""

from datetime import UTC, datetime
from pathlib import Path

from hubd.importer import git
from hubd.model import Project

SHOWN = 20  # commit lines listed per project, then "and N more"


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
