"""Load the vault into an in-memory index (docs/HUB-DESIGN.md section 4)."""

import json
import math
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import Enum
from pathlib import Path

import frontmatter
import yaml
from pydantic import ValidationError

from hubd.model import DayPlan, Deadline, Project, Question, Review, Run, Step, Task

_HEADING = re.compile(r"^## (.+?)\s*$")
# ` # ...` after a value is a YAML-style comment, e.g. `verdict: changes  # approve | changes`.
# Not on the `comment:` line: a review comment is free text, ` #important` is part of it.
_COMMENT = re.compile(r"\s+#.*$")
_SIZE = {"k": 1_000, "M": 1_000_000}
_TASK = re.compile(r"^- \[(?P<mark>[ ~x])\] (?P<text>.+)$", re.M)
_QUESTION = re.compile(r"^- \[(?P<mark>[ x])\] (?P<text>.+?)(?: → (?P<answer>.*))?$", re.M)
_STEP_DIGITS = re.compile(r"^\d+")
_ARCHIVE_SPRINT = re.compile(r"sprint-(\d+)")
_FIELD = re.compile(r"^(?P<key>\w+):(?P<rest>.*?)(?P<eol>\r?)$")
_FRONTMATTER_FIELDS = (
    "state",
    "by",
    "model",
    "branch",
    "needs",
    "due",
    "own_hours",
    "sprint_commit",
    "sprint_note",
    "checked",
)
# `- [ ] 2026-11-05 PFE report draft #school [[sprint-hub v2/301]]`; the checkbox is optional.
_DEADLINE = re.compile(r"^- (?:\[(?P<mark>[ xX])\] )?(?P<date>\S+)(?P<rest>.*)$")
_TAG = re.compile(r"(?<!\S)#([\w/-]+)")
_LINK = re.compile(r"\[\[([^\]]+)\]\]")
_COMMAND_HEAD = re.compile(r"---\n(.*?)^---", re.S | re.M)


@dataclass
class FileError:
    path: Path
    line: int | None
    message: str


@dataclass
class StepEntry:
    """A vault step joined with its repo spec and live checklist."""

    project: str
    path: Path
    step: Step
    spec: Path | None = None
    tasks: list[Task] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    # When hubd saw each task (by text) reach its state; only changes seen while it runs.
    seen: dict[str, datetime | None] = field(default_factory=dict)
    # `doing`, but hubd found no live session for it when it started: `f` gets it out.
    run_gone: bool = False
    # `hours:` of the step's command file; None when it has none.
    planned: float | None = None


@dataclass
class Index:
    projects: dict[str, Project] = field(default_factory=dict)
    steps: list[StepEntry] = field(default_factory=list)
    deadlines: list[Deadline] = field(default_factory=list)
    days: dict[date, DayPlan] = field(default_factory=dict)  # `days/<date>.md`
    errors: list[FileError] = field(default_factory=list)


def split_sections(body: str) -> dict[str, list[str]]:
    """`## Name` heading -> the lines under it, up to the next `## ` heading."""
    sections: dict[str, list[str]] = {}
    lines: list[str] | None = None
    for line in body.splitlines():
        if m := _HEADING.match(line):
            lines = sections.setdefault(m[1], [])
        elif lines is not None:
            lines.append(line)
    return sections


def parse_run(line: str) -> Run:
    """`- 2026-10-15 22:10 · sonnet · session 7b1e…a04 · 42 min · 1.2M tokens · task all`."""
    started, model, *rest = (part.strip() for part in line.removeprefix("- ").split("·"))
    fields: dict[str, object] = {"started": started, "model": model}
    for part in rest:
        key, _, value = part.partition(" ")
        if key in ("session", "task"):
            fields[key] = value
        elif value == "min":
            fields["minutes"] = key
        elif value == "tokens":
            num, unit = (key[:-1], key[-1]) if key[-1] in _SIZE else (key, "")
            fields["tokens"] = round(float(num) * _SIZE.get(unit, 1))
        else:
            raise ValueError(f"unknown run field {part!r}")
    return Run.model_validate(fields)


def format_run(run: Run) -> str:
    """The inverse of `parse_run`; minute precision, like the file."""
    parts = [f"{run.started:%Y-%m-%d %H:%M}", run.model, f"session {run.session}"]
    if run.minutes is not None:
        parts.append(f"{run.minutes} min")
    if run.tokens is not None:
        parts.append(f"{run.tokens} tokens")
    parts.append(f"task {run.task}")
    return "- " + " · ".join(parts)


def parse_review(lines: list[str]) -> Review:
    """`key: value` lines; an empty value means not set."""
    fields = {}
    for line in lines:
        if not line.startswith("comment:"):
            line = _COMMENT.sub("", line)
        key, sep, value = line.partition(":")
        if sep and (value := value.strip()):
            fields[key.strip()] = value
    return Review.model_validate(fields)


def parse_body(body: str) -> tuple[list[Run], Review | None]:
    sections = split_sections(body)
    runs = [parse_run(line) for line in sections.get("Runs", []) if line.startswith("- ")]
    for line in sections.get("RAM", []):
        if line.startswith("- "):
            _read_ram(line, runs)
    review = parse_review(sections["Review"]) if "Review" in sections else None
    return runs, review


def _ram_key(run: Run) -> str:
    return f"{run.started:%Y-%m-%d %H:%M} · session {run.session}"


def _read_ram(line: str, runs: list[Run]) -> None:
    """`- 2026-10-15 22:10 · session 7b1e…a04 · peak 1.23 GB · stopped at 4.5 GB` (or `stopped by
    all runs`): added to its run."""
    started, session, *rest = (part.strip() for part in line.removeprefix("- ").split("·"))
    run = next((r for r in runs if _ram_key(r) == f"{started} · {session}"), None)
    for part in rest:
        words = part.split()
        if run and words[0] == "peak":
            run.peak = float(words[1])
        elif run and words[0] == "stopped":
            run.stopped = float(words[2]) if words[1] == "at" else 0.0


def _format_ram(run: Run) -> str:
    parts = [_ram_key(run)]
    if run.peak is not None:
        parts.append(f"peak {run.peak:g} GB")
    if run.stopped is not None:
        parts.append(f"stopped at {run.stopped:g} GB" if run.stopped else "stopped by all runs")
    return "- " + " · ".join(parts)


def parse_tasks(text: str) -> list[Task]:
    return [Task(state=m["mark"], text=m["text"]) for m in _TASK.finditer(text)]


def parse_questions(text: str) -> list[Question]:
    # An open line is all question, a ` → ` in it too: nobody answered it yet.
    return [
        Question(text=m["text"], answered=True, answer=m["answer"] or None)
        if m["mark"] == "x"
        else Question(text=m[0][6:].rstrip(), answered=False)
        for m in _QUESTION.finditer(text)
    ]


def answer_question(path: Path, question: str, answer: str) -> None:
    """`- [ ] question` becomes `- [x] question → answer`; every other byte stays.

    ValueError: no open line says exactly that. An answered line is never changed.
    """
    lines = path.read_bytes().decode().split("\n")
    for i, line in enumerate(lines):
        bare = line.removesuffix("\r")
        if bare.startswith("- [ ] ") and bare[6:].rstrip() == question:
            lines[i] = f"- [x] {question} → {answer}" + line[len(bare) :]
            _write_atomic(path, "\n".join(lines).encode())
            return
    asked = question.split(" → ")[0]  # an answered line is cut at its first ` → `
    if any(q.answered and q.text == asked for q in parse_questions("\n".join(lines))):
        raise ValueError("this question is answered already")
    raise ValueError("this question is not there any more: it was changed or removed")


def step_tasks(path: Path) -> list[Task]:
    """The checklist of a `by: me` step: the `## Tasks` section of its vault step file."""
    return parse_tasks("\n".join(split_sections(path.read_text()).get("Tasks", [])))


def tick_task(path: Path, n: int) -> None:
    """Toggle task `n` (0-based) of `## Tasks` between `[ ]` and `[x]`; every other byte stays."""
    lines = path.read_bytes().decode().split("\n")
    heading = _find_heading(lines, "Tasks")
    tasks: list[int] = []  # line numbers of the task lines
    for i in range(len(lines) if heading is None else heading + 1, len(lines)):
        if _HEADING.match(lines[i]):
            break
        if _TASK.match(lines[i]):
            tasks.append(i)
    if not 0 <= n < len(tasks):
        raise ValueError(f"{path}: no task {n}")
    line = lines[tasks[n]]  # `- [m] text`: the mark is at index 3
    lines[tasks[n]] = line[:3] + (" " if line[3] == "x" else "x") + line[4:]
    _write_atomic(path, "\n".join(lines).encode())


def synced(path: Path) -> bool:
    """False for Syncthing's conflict copies and Obsidian's folders: never vault files."""
    return ".sync-conflict-" not in path.name and not {".obsidian", ".trash"} & set(path.parts)


def load_vault(path: Path) -> Index:
    """Read every project and step under `path/projects`. A broken file becomes one FileError."""
    index = Index()
    index.deadlines, index.errors = load_deadlines(path / "deadlines.md")
    for day_path in sorted((path / "days").glob("*.md")):
        if synced(day_path) and (plan := _guard(index, day_path, load_day)):
            index.days[plan.date] = plan
    if not (path / "projects").is_dir():
        return index  # first run, not a broken file: the app says to run `hubd init`
    for project_dir in sorted(p for p in (path / "projects").iterdir() if p.is_dir()):
        project = _guard(index, project_dir / "project.md", _load_project)
        if project:
            index.projects[project_dir.name] = project
        repo = path / project.repo if project and project.repo else None
        for step_path in sorted((project_dir / "steps").glob("*.md")):
            if not synced(step_path):
                continue
            step = _guard(index, step_path, _load_step)
            if step:
                index.steps.append(_join(project_dir.name, step_path, step, repo))
    return index


def load_deadlines(path: Path) -> tuple[list[Deadline], list[FileError]]:
    """Every `- ` line of `deadlines.md`; a bad line is skipped with a FileError. No file = none."""
    if not path.is_file():
        return [], []
    deadlines, errors = [], []
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if not line.startswith("- "):
            continue  # headings, notes and blank lines
        try:
            deadlines.append(parse_deadline(line))
        except ValueError as exc:
            errors.append(FileError(path, number, str(exc)))
    return deadlines, errors


def parse_deadline(line: str) -> Deadline:
    m = _DEADLINE.match(line.rstrip())
    if not m:
        raise ValueError("not a deadline line")
    try:
        when = date.fromisoformat(m["date"])
    except ValueError:
        raise ValueError(f"bad date {m['date']!r}, use YYYY-MM-DD") from None
    rest = m["rest"]
    links = _LINK.findall(rest)
    tags = _TAG.findall(_LINK.sub("", rest))
    text = " ".join(_TAG.sub("", _LINK.sub("", rest)).split())
    if not text:
        raise ValueError("no text after the date")
    return Deadline(
        date=when,
        text=text,
        done=m["mark"] in ("x", "X"),
        tags=tags,
        link=links[0] if links else None,
    )


def tick_deadline(path: Path, when: date, text: str) -> None:
    """Tick the open line of `deadlines.md` with this date and text; every other byte stays.

    ValueError: no open line says that any more.
    """
    lines = path.read_bytes().decode().split("\n") if path.is_file() else []
    ticked = False
    for i, line in enumerate(lines):
        if not line.startswith("- "):
            continue
        try:
            deadline = parse_deadline(line)
        except ValueError:
            continue
        if (deadline.date, deadline.text) != (when, text):
            continue
        if deadline.done:
            ticked = True
            continue  # the same one may be there again, still open
        rest = line[6:] if line.startswith("- [ ] ") else line[2:]
        lines[i] = f"- [x] {rest}"
        _write_atomic(path, "\n".join(lines).encode())
        return
    if ticked:
        raise ValueError("this deadline is ticked already")
    raise ValueError("this deadline is not in deadlines.md any more: it was changed or removed")


def load_day(path: Path) -> DayPlan:
    """`days/<date>.md`: the frontmatter is the plan; its `date:` must be the file's name."""
    meta = frontmatter.load(path).metadata
    plan = DayPlan.model_validate({"date": path.stem, **meta})
    if plan.date.isoformat() != path.stem:
        raise ValueError(f"date: {plan.date} in a file named {path.name}")
    return plan


def save_day(vault: Path, plan: DayPlan) -> Path:
    """Write `days/<date>.md`: the frontmatter is the plan, Anis's body text stays."""
    path = vault / "days" / f"{plan.date}.md"
    path.parent.mkdir(exist_ok=True)
    try:
        body = frontmatter.load(path).content
    except (OSError, yaml.YAMLError):  # none yet, or broken: the plan replaces it
        body = ""
    data = plan.model_dump(mode="json")
    data["date"] = plan.date  # a YAML date, not a quoted string
    head = yaml.safe_dump(data, sort_keys=False, default_flow_style=None, allow_unicode=True)
    _write_atomic(path, (f"---\n{head}---\n" + (f"{body}\n" if body else "")).encode())
    return path


def _load_project(path: Path) -> Project:
    return Project.model_validate(frontmatter.load(path).metadata)


def save_workspace(path: Path, workspace: int | None) -> None:
    """Set or remove `workspace:` in a `project.md` frontmatter; every other byte stays."""
    _save_field(path, "workspace", None if workspace is None else str(workspace))


def save_account(path: Path, account: str) -> None:
    """Set `account:` in a `project.md` frontmatter (`claude`, the default, removes it)."""
    _save_field(path, "account", None if account == "claude" else account)


def save_archived(path: Path, archived: bool) -> None:
    """Set `archived: true` in a `project.md` frontmatter (false removes it)."""
    _save_field(path, "archived", "true" if archived else None)


def save_graph(path: Path, on: bool) -> None:
    """Set `graph: on` in a `project.md` frontmatter (off removes it)."""
    _save_field(path, "graph", "on" if on else None)


def save_type(path: Path, kind: str) -> None:
    """Set `type:` in a `project.md` frontmatter (ml, app, robotics or report)."""
    _save_field(path, "type", kind)


def save_look(path: Path, name: str, value: str | None) -> None:
    """Set or remove `color:` or `short:` in a `project.md` frontmatter."""
    # Quoted: YAML reads a bare `no` or `on` as a bool.
    _save_field(path, name, None if value is None else json.dumps(value, ensure_ascii=False))


def save_parallel(path: Path, sprints: list[int]) -> None:
    """Set `parallel: [16]` in a `project.md` frontmatter (none removes it)."""
    _save_field(path, "parallel", str(sorted(sprints)) if sprints else None)


def save_sprint(path: Path, sprint: int) -> None:
    """Set `sprint:` in a step file (`save_step` never writes it); every other byte stays."""
    _save_field(path, "sprint", str(sprint))


def _save_field(path: Path, name: str, value: str | None) -> None:
    lines = path.read_bytes().decode().split("\n")
    if lines[0].rstrip() != "---":
        raise ValueError(f"{path}: no frontmatter")
    end = next(i for i, line in enumerate(lines[1:], 1) if line.rstrip() == "---")
    eol = "\r" if lines[0].endswith("\r") else ""
    _set_fields(lines, 1, end, {name: value}, eol)
    _write_atomic(path, "\n".join(lines).encode())


def _load_step(path: Path) -> Step:
    post = frontmatter.load(path)
    meta = dict(post.metadata)
    # YAML reads `step: 02` as 2; the file name keeps the zero.
    if isinstance(meta.get("step"), int) and path.stem.isdigit() and int(path.stem) == meta["step"]:
        meta["step"] = path.stem
    meta["runs"], meta["review"] = parse_body(post.content)
    return Step.model_validate(meta)


def save_step(path: Path, step: Step) -> None:
    """Write the changed frontmatter fields of `step` back to `path`; every other byte stays."""
    current = _load_step(path)
    lines = path.read_bytes().decode().split("\n")
    if lines[0].rstrip() != "---":
        raise ValueError(f"{path}: no frontmatter")
    end = next(i for i, line in enumerate(lines[1:], 1) if line.rstrip() == "---")
    eol = "\r" if lines[0].endswith("\r") else ""
    changed = {
        name: _format(getattr(step, name))
        for name in _FRONTMATTER_FIELDS
        if getattr(step, name) != getattr(current, name)
    }
    if changed.get("sprint_note"):  # git's reasons hold `: ` and `#`: quoted, YAML reads it back
        changed["sprint_note"] = json.dumps(step.sprint_note, ensure_ascii=False)
    _set_fields(lines, 1, end, changed, eol, raw={"sprint_note"})
    if step.runs != current.runs:
        old, new = _run_lines(current.runs), _run_lines(step.runs)
        if old != new:
            _save_runs(lines, old, new, eol)
        _save_ram(lines, step.runs, eol)
    if step.review and step.review != current.review:
        _save_review(lines, step.review, eol)
    _write_atomic(path, "\n".join(lines).encode())


def move_chat(path: Path, old: str, new: str, account: str) -> None:
    """The step's chat `old` goes on as `new` in another account: in its run and RAM lines."""
    lines = path.read_bytes().decode().split("\n")
    end = next(i for i, line in enumerate(lines[1:], 1) if line.rstrip() == "---")
    eol = "\r" if lines[0].endswith("\r") else ""
    for i in range(end, len(lines)):
        if lines[i].startswith("- "):
            lines[i] = re.sub(rf" session {re.escape(old)}(?=\s|$)", f" session {new}", lines[i])
    _set_fields(lines, 1, end, {"account": account}, eol)
    _write_atomic(path, "\n".join(lines).encode())


def _run_lines(runs: list[Run]) -> list[Run]:
    """The runs with only what their lines under `## Runs` say."""
    return [r.model_copy(update={"peak": None, "stopped": None}) for r in runs]


def _save_ram(lines: list[str], runs: list[Run], eol: str) -> None:
    """Rewrite the lines of `## RAM`; a new section goes before `## Review`."""
    new = [_format_ram(r) + eol for r in runs if r.peak is not None or r.stopped is not None]
    heading = _find_heading(lines, "RAM")
    if heading is None:
        if not new:
            return
        at = _find_heading(lines, "Review")
        if at is None:
            at = len(lines) - 1 if lines[-1] == "" else len(lines)
        lines[at:at] = [f"## RAM{eol}", *new, eol]
        return
    end = next((i for i in range(heading + 1, len(lines)) if _HEADING.match(lines[i])), len(lines))
    kept = [line for line in lines[heading + 1 : end] if not line.startswith("- ")]
    lines[heading + 1 : end] = [*new, *kept]


def _save_runs(lines: list[str], old: list[Run], new: list[Run], eol: str) -> None:
    """Append the runs in `new` after `old`, or set the end of the latest run.

    Any other change to an existing run line is refused.
    """
    if len(new) == len(old) and old and new[:-1] == old[:-1]:
        last, was = new[-1], old[-1]
        if last.model_copy(update={"minutes": was.minutes}) == was:
            heading = _find_heading(lines, "Runs")
            end = next(
                (i for i in range(heading + 1, len(lines)) if _HEADING.match(lines[i])), len(lines)
            )
            at = max(i for i in range(heading + 1, end) if lines[i].startswith("- "))
            lines[at] = format_run(last) + eol
            return
    if new[: len(old)] != old:
        raise ValueError("runs can only be appended")
    added = [format_run(run) + eol for run in new[len(old) :]]
    heading = _find_heading(lines, "Runs")
    if heading is None:
        at = _find_heading(lines, "Review")
        if at is None:
            at = len(lines) - 1 if lines[-1] == "" else len(lines)
        lines[at:at] = [f"## Runs{eol}", *added, eol]
        return
    at = heading + 1
    for i in range(heading + 1, len(lines)):
        if _HEADING.match(lines[i]):
            break
        if lines[i].startswith("- "):
            at = i + 1
    lines[at:at] = added


def _find_heading(lines: list[str], name: str) -> int | None:
    return next(
        (i for i, line in enumerate(lines) if (m := _HEADING.match(line)) and m[1] == name), None
    )


def _save_review(lines: list[str], review: Review, eol: str) -> None:
    if "\n" in review.comment:
        raise ValueError("review comment must be one line")
    values = {"verdict": review.verdict or "", "comment": review.comment}
    heading = _find_heading(lines, "Review")
    if heading is None:
        at = len(lines) - 1 if lines[-1] == "" else len(lines)
        fields = [f"{k}: {v}".rstrip() + eol for k, v in values.items()]
        lines[at:at] = ["", f"## Review{eol}", *fields]
        return
    end = next((i for i in range(heading + 1, len(lines)) if _HEADING.match(lines[i])), len(lines))
    _set_fields(lines, heading + 1, end, values, eol, raw={"comment"})


def _format(value: object) -> str | None:
    """A field value as it is written in the file; None = remove the line."""
    if value is None:
        return None
    if isinstance(value, Enum):
        return str(value.value)
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, list):
        # Quoted, or YAML reads the step id `02` as 2.
        items = [f"'{v}'" if re.fullmatch(r"0\d+", str(v)) else str(v) for v in value]
        return "[" + ", ".join(items) + "]"
    return str(value)


def _set_fields(
    lines: list[str],
    start: int,
    end: int,
    values: dict[str, str | None],
    eol: str,
    raw: frozenset[str] | set[str] = frozenset(),
) -> None:
    """Set `key: value` lines in `lines[start:end]` in place; keeps spacing and `# ...` comments.

    A key in `raw` has no trailing comment: its old text after the value is replaced whole.
    """
    for key, value in values.items():
        for i in range(start, end):
            m = _FIELD.match(lines[i])
            if m and m["key"] == key:
                break
        else:
            if value:
                at = end
                while at > start and not lines[at - 1].strip():
                    at -= 1
                lines.insert(at, f"{key}: {value}{eol}")
                end += 1
            continue
        if value is None:
            del lines[i]
            end -= 1
            continue
        rest = m["rest"]
        comment = c[0] if key not in raw and (c := _COMMENT.search(rest)) else ""
        if not _COMMENT.sub("", rest).strip():  # a block list: drop its `- x` lines
            while i + 1 < end and re.match(r"\s*- ", lines[i + 1]):
                del lines[i + 1]
                end -= 1
        lead = rest[: len(rest) - len(rest.lstrip())] or " "
        lines[i] = f"{key}:{lead if value else ''}{value}{comment}{m['eol']}"


def _write_atomic(path: Path, data: bytes) -> None:
    """Write to a temp file in the same folder, then rename over `path`."""
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f"{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if path.exists():
            shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def vault_path() -> Path:
    return Path(os.environ.get("HUB_VAULT", Path.home() / "Hub"))


def sprint_of(step_id: str) -> int | None:
    """Sprint of a step id: the digits before the last two (`213a` -> 2); None under 3 digits."""
    digits = m[0] if (m := _STEP_DIGITS.match(step_id)) else ""
    return int(digits[:-2]) if len(digits) > 2 else None


STEP_FOLDER = "hubd-step"  # git's own folder of a worktree has it: made for this one step


def worktrees(repo: Path) -> list[Path]:
    """The linked worktrees of `repo` that are on disk; the same files `git worktree list` reads.

    No git process: the watcher asks every second, per project (gitrepository-layout(5)).
    shortcut: a repo that is itself a linked worktree lists none, read its common dir if needed.
    """
    found = []
    for gitdir in (repo / ".git" / "worktrees").glob("*/gitdir"):
        try:
            tree = (gitdir.parent / gitdir.read_text().strip()).parent  # the path may be relative
        except OSError:
            continue  # removed just now
        if tree.is_dir():
            found.append(tree)
    return sorted(found)


def made_for(tree: Path) -> tuple[str, str] | None:
    """The step a worktree was made for (1611b), and the commit its branch was on then."""
    try:
        gitdir = Path((tree / ".git").read_text().removeprefix("gitdir:").strip())
        step_id, commit = (tree / gitdir / STEP_FOLDER).read_text().split()
    except (OSError, ValueError):
        return None
    return step_id, commit


def live_file(repo: Path, folder: str, step_id: str) -> Path | None:
    """`sprint/<folder>/<id>.md` of the repo or one of its worktrees: the newest file wins.

    Not from the worktree of another step: what it has of this one is old, though the file is new.
    """
    mine = [t for t in worktrees(repo) if not (own := made_for(t)) or own[0] == step_id]
    trees = [repo, *mine]
    paths = [d / "sprint" / folder / f"{step_id}.md" for d in trees]
    return max((p for p in paths if p.is_file()), key=lambda p: p.stat().st_mtime, default=None)


def command_line(repo: Path, step_id: str, name: str) -> str | None:
    """The text after `name:` in the frontmatter of the step's `sprint-<id>.md` command."""
    commands = [repo / ".claude/commands" / f"sprint-{step_id}.md"]
    commands += sorted((repo / "sprint").glob(f"archive/**/commands/sprint-{step_id}.md"))
    path = next((p for p in commands if p.is_file()), None)
    if path is None:
        return None
    # Line by line: `description: Sprint 402 - Project screen: ...` is not valid YAML.
    try:
        head = _COMMAND_HEAD.match(path.read_text())
    except (OSError, ValueError) as exc:
        print(f"warning: {path}: {exc}", file=sys.stderr)
        return None
    m = re.search(rf"^{name}:(.*)$", head[1], re.M) if head else None
    return m[1].strip() if m else None


def command_field(repo: Path, step_id: str, name: str) -> str | None:
    """A one-word `name:` value of the step's command; anything else = None."""
    value = command_line(repo, step_id, name)
    return value if value and re.fullmatch(r"[\w.-]+", value) else None


def command_needs(repo: Path, step_id: str) -> list[str] | None:
    """`needs: [1105, 1106]` of the step's command; None = it says nothing, `[]` = no needs."""
    value = _COMMENT.sub("", f" {command_line(repo, step_id, 'needs') or ''}").strip()
    return re.findall(r"\w+", value) if value else None


def planned_hours(repo: Path, step_id: str) -> float | None:
    """`hours:` of the step's command; missing or not a number of hours = None."""
    try:
        hours = float(command_field(repo, step_id, "hours") or "")
    except ValueError:
        return None
    return hours if math.isfinite(hours) and hours >= 0 else None


def time_line(step: Step) -> str:
    """The `Time:` line of a step's PROGRESS entry; a run with no end counts 0."""
    agent = sum(r.minutes or 0 for r in step.runs) / 60
    a = f"{round(agent, 2):g}"
    if step.own_hours is None:
        return f"Time: {a} h (agent {a} h, Anis not recorded)"
    return f"Time: {round(agent + step.own_hours, 2):g} h (agent {a} h)"


def save_time(path: Path, step: Step, merged: str | None, today: date) -> None:
    """Set the `Time:` line in the step's newest `sprint/PROGRESS.md` entry; no other line changes.

    No entry: add one on top, in the file's format. `merged`: its "Merged into ..." sentence.
    """
    path.touch()
    lines = path.read_text().split("\n")
    line = time_line(step)
    heading = re.compile(rf"^## .*— Step {re.escape(step.step)}\b")
    at = next((i for i, text in enumerate(lines) if heading.match(text)), None)
    if at is None:
        branch = f" (branch {step.branch})" if step.branch else ""
        entry = [f"## {today} — Step {step.step} approved{branch}", ""]
        entry += [merged, ""] if merged else []
        entry += [line, ""]
        add_on_top(lines, entry)
    else:
        end = next((i for i in range(at + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
        old = next((i for i in range(at + 1, end) if lines[i].startswith("Time: ")), None)
        if old is not None:
            lines[old] = line
        else:
            gap = [""] if at + 1 < len(lines) and lines[at + 1].strip() else []
            lines[at + 1 : at + 1] = ["", line, *gap]
    _write_atomic(path, "\n".join(lines).encode())


def add_on_top(lines: list[str], entry: list[str]) -> None:
    """Put a PROGRESS entry (its lines, ending with a blank one) above the newest one."""
    top = next((i for i, text in enumerate(lines) if text.startswith("## ")), None)
    if top is None:  # no entry at all: after what the file has, with one blank line between
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", *entry] if lines else ["# Progress", "", *entry]
    else:
        lines[top:top] = entry


def _join(project: str, path: Path, step: Step, repo: Path | None) -> StepEntry:
    entry = StepEntry(project=project, path=path, step=step)
    archived: Path | None = None  # a file taken from `sprint/archive/sprint-<n>/`
    if step.by == "me":
        entry.tasks = step_tasks(path)
    if repo:
        entry.planned = planned_hours(repo, step.step)
        sprint = repo / "sprint"
        entry.spec = next(iter(sorted(sprint.glob(f"{step.step}-*.md"))), None)
        progress = live_file(repo, "progress", step.step)
        if entry.spec is None:
            entry.spec = archived = next(
                iter(sorted(sprint.glob(f"archive/*/{step.step}-*.md"))), None
            )
        if progress is None:
            progress = next(iter(sorted(sprint.glob(f"archive/**/progress/{step.step}.md"))), None)
            archived = archived or progress
        if progress and step.by == "claude":
            entry.tasks = parse_tasks(progress.read_text())
        if questions := live_file(repo, "questions", step.step):
            entry.questions = parse_questions(questions.read_text())
    # Derived here, never in `_load_step`, so a saved step cannot write it back.
    step.sprint = step.sprint or _archive_sprint(archived) or sprint_of(step.step)
    return entry


def _archive_sprint(path: Path | None) -> int | None:
    """`.../archive/sprint-2/203-x.md` or `.../sprint-2/progress/203.md` -> 2."""
    if path is None:
        return None
    for parent in path.parents:
        # Only under `archive/`: `archive/steps/` has no sprint, and the repo may be `sprint-hub`.
        if parent.parent.name == "archive" and (m := _ARCHIVE_SPRINT.fullmatch(parent.name)):
            return int(m[1])
    return None


def _guard[T](index: Index, path: Path, load: Callable[[Path], T]) -> T | None:
    """Run `load(path)`; on a broken file record one FileError and return None."""
    try:
        return load(path)
    except (OSError, yaml.YAMLError, ValueError) as exc:
        index.errors.append(_file_error(path, exc))
        return None


def _file_error(path: Path, exc: Exception) -> FileError:
    if isinstance(exc, yaml.MarkedYAMLError) and exc.problem_mark:
        # python-frontmatter keeps the newline after `---`, so the 0-based mark + 1 = file line
        return FileError(path, exc.problem_mark.line + 1, f"bad YAML: {exc.problem}")
    if isinstance(exc, ValidationError):
        errors = exc.errors()
        first = errors[0]["loc"][0] if errors[0]["loc"] else None
        message = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'file'}: {e['msg']}" for e in errors)
        return FileError(path, _field_line(path, first), message)
    return FileError(path, None, str(exc))


def _field_line(path: Path, name: object) -> int | None:
    """Line of `name:` in the file, or None if the field is missing."""
    for number, line in enumerate(path.read_text().splitlines(), 1):
        if line.startswith(f"{name}:"):
            return number
    return None
