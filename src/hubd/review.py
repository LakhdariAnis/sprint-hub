"""One sprint review (805): the whole diff of `sprint/<n>`, and each step's own part of it.

Reads git and repo files only, writes nothing.
"""

from pathlib import Path

from hubd.bulk import decisions
from hubd.close import _id_key, step_times
from hubd.context import _entries, cap
from hubd.importer import git
from hubd.model import Step
from hubd.vault import StepEntry

CAP = 1_000_000  # bytes of one diff the page gets; the stat is never cut


def diff(repo: Path, *refs: str) -> dict:
    """`git diff` and `git diff --stat` of `refs`, the diff cut at `CAP` on a whole line.

    A binary file is one `Binary files … differ` line and one `Bin` stat line, as git gives them.
    """
    text = git(repo, "diff", *refs)
    kept = cap(text, CAP)
    return {"diff": kept, "stat": git(repo, "diff", "--stat", *refs), "truncated": kept != text}


def merges(repo: Path, commits: list[str]) -> dict:
    """A step's own diff: the sum of its merges into the sprint, each against its first parent.

    One diff after the other, as git gives them: a file changed by two runs shows twice.
    """
    text = "\n".join(git(repo, "diff", f"{c}^1", c) for c in commits)
    kept = cap(text, CAP)
    stat = "\n".join(git(repo, "diff", "--stat", f"{c}^1", c) for c in commits)
    return {"diff": kept, "stat": stat, "truncated": kept != text}


def sprint(repo: Path, base: str, number: int, entries: list[StepEntry]) -> dict:
    """The review of `sprint/<number>`: `entries` are the sprint's steps."""
    path = repo / "sprint" / "PROGRESS.md"
    progress = path.read_text(errors="replace") if path.is_file() else ""
    times = step_times(progress)
    branch = f"sprint/{number}"
    steps = []
    for entry in sorted(entries, key=lambda e: _id_key(e.step.step)):
        s, commit = entry.step, entry.step.sprint_commit
        steps.append(
            {
                "step": s.step,
                "title": s.title,
                "state": s.state,
                "branch": s.branch,
                "report": "\n\n".join(_entries(progress, {s.step.lower()})),
                "tasks": [{"text": t.text, "state": t.state.name} for t in entry.tasks],
                "hours": times.get(s.step),
                "sprint_commit": commit,
                "note": "nothing to merge" if _own(s) else s.sprint_note,
                "decisions": _decisions(repo, s.step),
                # Each merge commit's first parent is `sprint/<n>` before it: only its own work.
                **(
                    merges(repo, commit)
                    if commit
                    else {"diff": None, "stat": None, "truncated": False}
                ),
            }
        )
    return {
        "project": entries[0].project,
        "sprint": number,
        "base": base,
        "branch": branch,
        **diff(repo, f"{base}...{branch}"),
        "ready": all(merged(e) for e in entries),
        "steps": steps,
    }


def not_ready(entries: list[StepEntry]) -> str | None:
    """Why the sprint can't be approved yet, one step after the other; None when it is ready."""
    why = []
    for entry in sorted(entries, key=lambda e: _id_key(e.step.step)):
        s = entry.step
        if s.state != "done":
            why.append(f"step {s.step} is {s.state}")
        elif not merged(entry):
            why.append(f"step {s.step}: {s.sprint_note or 'not merged into the sprint'}")
    return "; ".join(why) or None


def merged(entry: StepEntry) -> bool:
    """`done`, merged into the sprint or with no code to merge (1109), no conflict or failure."""
    s = entry.step
    if s.sprint_note == "nothing to merge" or _own(s):
        return s.state == "done"
    return s.state == "done" and bool(s.sprint_commit) and s.sprint_note is None


def _own(step: Step) -> bool:
    """Anis's own step, with no branch: ticked by hand, so no run ever wrote its note."""
    return step.by == "me" and not step.branch


def _decisions(repo: Path, step_id: str) -> list[str]:
    """The lines of the step's bulk decisions file (803), empty ones left out; none if no file."""
    path = decisions(repo, step_id)
    text = path.read_text(errors="replace") if path.is_file() else ""
    return [line.strip() for line in text.splitlines() if line.strip()]
