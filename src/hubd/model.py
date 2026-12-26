"""Typed models for the vault (docs/HUB-DESIGN.md section 4)."""

import re
from datetime import date, datetime
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationInfo,
    field_validator,
)

from hubd.icons import ICONS, suggest


class NotFound(Exception):
    pass


class State(StrEnum):
    todo = "todo"
    doing = "doing"
    done = "done"
    changes = "changes"
    approved = "approved"


class Merge(StrEnum):
    auto = "auto"
    manual = "manual"


class TaskState(StrEnum):
    # value = the checkbox mark in sprint/progress/<id>.md
    todo = " "
    doing = "~"
    done = "x"


# The theme colours a project can be given; TINTS: the default, by its place among the sorted ids,
# so up to six projects never share one.
COLORS = ("ac", "y", "o", "g", "m", "r")
TINTS = ("b", "g", "m", "y", "o", "c")


# The name of a Claude account, one of `accounts` in hub.toml. One that is not in it still loads:
# its project stays on the screens, and its runs are refused with the reason.
ACCOUNT = r"^[a-z][a-z0-9-]{0,19}$"
Account = Annotated[str, StringConstraints(pattern=ACCOUNT)]


class Project(BaseModel):
    """`projects/<project>/project.md` frontmatter."""

    name: str
    repo: Path | None = None
    # A folder that is not a git repo (`type: internship`): hubd reads it, and its steps run in it
    # (check replies, 1008) with no branch or merge.
    # Not `repo`: a repo gets a watcher, worktrees, graphs and the night push.
    path: Path | None = None
    base: str = "main"  # the branch approve merges into
    workspace: int | None = Field(None, ge=2, le=9)  # Hyprland workspace of its runs
    account: Account = "claude"  # of its runs and new chats
    model: str
    merge: Merge
    archived: bool = False  # hidden from the Projects list until "show archived"
    # `remote_control: true`: its runs show in the Claude phone app (a step can override).
    remote_control: bool = False
    graph: bool = False  # `graph: on`: hubd keeps a graphify code graph of the repo
    # Docs and URLs Anis had added to the graph in a chat (they cost tokens): a rebuild keeps them.
    graph_docs: list[str] = []
    # What kind of project its explainer teaches (660); None: Claude guesses and says so.
    # `internship`: the Internship tabs read `path` through an InternshipSource (1002).
    type: Literal["ml", "app", "robotics", "report", "internship"] | None = None
    # `sprint`: every step of a sprint runs on a branch made from `sprint/<n>` (801).
    review: Literal["step", "sprint"] = "step"
    # `parallel: [16]`: these sprints start from `base` and run in a folder of their own (1201).
    parallel: list[Annotated[int, Field(ge=1)]] = []
    # The client's name: set = a work project, its sprint review gets a client report (811a).
    client: str | None = None
    # `push: false`: local only, the night push lists it but never pushes it (812).
    push: bool = True
    # Its colour (a theme name) and short name on every screen; None: `looks` picks.
    color: str | None = None
    short: str | None = None
    icon: str | None = None  # a name in `icons.txt`; None: picked from the project's name

    # A typo must not break the project: an unknown value counts as not set.
    @field_validator("color", mode="before")
    @classmethod
    def _color(cls, color: object) -> str | None:
        return color if color in COLORS else None

    @field_validator("short", mode="before")
    @classmethod
    def _short(cls, short: object) -> str | None:
        return short if is_short(short) else None

    @field_validator("icon", mode="before")
    @classmethod
    def _icon(cls, icon: object) -> str | None:
        return icon if isinstance(icon, str) and icon in ICONS else None

    @field_validator("parallel")
    @classmethod
    def _own_branch(cls, parallel: list[int], info: ValidationInfo) -> list[int]:
        # After `review`, so its value is known here; missing = it was wrong itself.
        if parallel and info.data.get("review", "sprint") != "sprint":
            raise ValueError("a parallel sprint needs `review: sprint`")
        return parallel


def is_short(short: object) -> bool:
    return isinstance(short, str) and 1 <= len(short) <= 2 and short.isalpha()


def pixels(project: str, settings: Project) -> str:
    """The icon every client shows, as text."""
    return ICONS[settings.icon or suggest(settings.name, project)]


def looks(projects: dict[str, Project]) -> dict[str, tuple[str, str]]:
    """(colour, short name) of every project, by id.

    A default short name is the initials of an id with several words, else its first two letters;
    one already taken (set by hand, or by an earlier id) tries other letters.
    """
    ids = sorted(projects)
    taken = {p.short.lower() for p in projects.values() if p.short}
    out = {}
    for place, project in enumerate(ids):
        p = projects[project]
        if not (short := p.short):
            words = [w for w in re.split(r"[\W_]+", project.lower()) if w]
            joined = "".join(words) or project
            first = "".join(w[0] for w in words)[:3] if len(words) > 1 else joined[:2]
            tries = [first, joined[:3], *(joined[0] + c for c in joined[2:])]
            short = next((t for t in tries if t not in taken), None)
            n = 2
            while not short:
                short = f"{joined[0]}{n}" if f"{joined[0]}{n}" not in taken else None
                n += 1
            taken.add(short)
        out[project] = (p.color or TINTS[place % len(TINTS)], short)
    return out


class Task(BaseModel):
    """One checklist line in `sprint/progress/<id>.md`."""

    text: str
    state: TaskState


class Question(BaseModel):
    """One line in `sprint/questions/<id>.md`; `answer` is the text after ` → `."""

    text: str
    answered: bool
    answer: str | None = None


class Run(BaseModel):
    """One line under `## Runs` in a vault step file."""

    started: datetime
    model: str
    session: str
    minutes: int | None = None
    tokens: int | None = None
    task: str = "all"
    # The two below are under `## RAM`, not in the run's line: an older hubd refuses a new field.
    peak: float | None = None  # GB; None: not measured (no fence)
    # The kernel stopped a program of the run: at this limit of the run in GB, 0 = at all runs'.
    stopped: float | None = None


def one_line(text: str) -> str:
    """Pasted lines joined with a space: a review comment is one `comment:` line in the file."""
    return re.sub(r"\s*[\r\n]+\s*", " ", text).strip()


class Review(BaseModel):
    """The `## Review` section of a vault step file."""

    verdict: Literal["approve", "changes"] | None = None
    comment: str = ""
    # From files of before 1502, when an approve could be written here (`hours: 0.5`).
    hours: float | None = Field(None, ge=0)


class Step(BaseModel):
    """`projects/<project>/steps/<id>.md`: frontmatter, plus runs and review from the body."""

    # YAML reads `step: 101` as an int; keep ids as strings.
    # `step: 02` loads as 2 (YAML drops the zero); the loader puts the zero back.
    model_config = ConfigDict(coerce_numbers_to_str=True)

    step: str
    title: str
    state: State
    by: Literal["claude", "me"] = "claude"
    model: str | None = None
    account: Account | None = None  # its chat was moved to it (1706); None: the project's
    branch: str | None = None
    needs: list[str] = []
    sprint: int | None = None
    due: date | None = None
    runs: list[Run] = []
    review: Review | None = None
    # Anis's own time, not overlapping a run, given on approve; None = not recorded, not 0.
    own_hours: float | None = None
    remote_control: bool | None = None  # None: the project decides
    # `review: sprint`: the merge commits of this step into `sprint/<n>`, one per run end (802).
    # A file from before 808 holds one commit, not a list.
    sprint_commit: Annotated[
        list[str], BeforeValidator(lambda v: [v] if isinstance(v, str) else v or [])
    ] = []
    # Why that merge did not happen: `merge conflict in <files>`, `nothing to merge`, ...
    sprint_note: str | None = None
    # A `done` step Anis looked at (903): its with-me lane goes on. Not approve; any move clears it.
    checked: datetime | None = None


class Deadline(BaseModel):
    """One line of `deadlines.md`, or a step's `due:`."""

    date: date
    text: str
    done: bool = False
    tags: list[str] = []
    link: str | None = None  # `project/step`, from `[[project/step]]`


# `10-19`, `22-01`: whole hours, a shift past midnight ends the next day.
Shift = Annotated[str, StringConstraints(pattern=r"^([01]?\d|2[0-3])-([01]?\d|2[0-4])$")]
OWN_TIME = (0, 0.5, 1, 2, 3)  # hours; 3 = "3+"


class DayProject(BaseModel):
    """One lane of a day: a project, how Anis works on it, and the last step wanted."""

    model_config = ConfigDict(coerce_numbers_to_str=True)  # `goal: 903` is a step id

    project: str
    mode: Literal["with-me", "alone"]
    goal: str


class DayPlan(BaseModel):
    """`days/<YYYY-MM-DD>.md` frontmatter; the body is Anis's."""

    date: date
    # A shift left out is off; `{}` = a day off. No `shifts:` at all: the default day.
    shifts: dict[Literal["day", "night"], Shift] = {"day": "10-19", "night": "22-01"}
    projects: list[DayProject] = []  # in lane order: A, B, C...
    own_time: dict[str, float] = {}  # Anis's own hours per project, set the next evening

    @field_validator("projects")
    @classmethod
    def _once(cls, projects: list[DayProject]) -> list[DayProject]:
        names = [p.project for p in projects]
        if dup := next((n for n in names if names.count(n) > 1), None):
            raise ValueError(f"{dup} is in the day twice")
        return projects

    @field_validator("own_time")
    @classmethod
    def _steps(cls, own: dict[str, float]) -> dict[str, float]:
        if bad := next((k for k, v in own.items() if v not in OWN_TIME), None):
            raise ValueError(f"{bad}: own time is one of 0, 0.5, 1, 2, 3 (3+)")
        return own
