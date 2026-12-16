"""The one interface hubd uses for the internship folder (docs/ROADMAP.md rule 4, step 1002).

The folder's layout is Anis's: `outreach/<folder>/*.md` (his `send_mail.py` reads them too),
`tracker.csv` and `search-log.md`. `FolderInternship` reads the real folder; `FakeInternship` is
a copy of the test fixture, for tests and `hubd --demo`.
Missing files read as empty, never an exception: the folder is edited by hand.
"""

import csv
import re
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

FOLDERS = ("to-check", "to-send", "sent", "replies")  # as in send_mail.py
# A status that ends a row: it is no longer a lead. Every other status is open (new, sent, ...).
CLOSED = {"rejected", "dropped", "closed"}
FIXTURE = Path(__file__).parents[2] / "tests" / "fixtures" / "internship"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_FILE = re.compile(r"(followups/)?[\w.-]+\.md")  # a mail's name under its folder, no `..`
_BODY = re.compile(r"^## Body\s*\n(.*?)(?=^## |\Z)", re.M | re.S)
_SEPARATOR = re.compile(r"^\|[\s|:-]+\|$")


@dataclass(frozen=True)
class Mail:
    folder: str  # one of FOLDERS
    file: str  # under the folder: `name.md`, or `followups/name.md` for a follow-up
    followup: bool
    to: str
    subject: str
    body: str
    row: int | None  # the tracker row (0 = first data line) whose `contact` holds the To address


@dataclass(frozen=True)
class Row:
    cells: dict[str, str]  # every column of tracker.csv, unknown ones too, as written
    # Applications: no email in `contact`, so its link is a form or portal to fill in.
    application: bool
    # Leads: every open row (status not in CLOSED), applications too.
    lead: bool


@dataclass(frozen=True)
class Tracker:
    columns: list[str]
    rows: list[Row]


@dataclass(frozen=True)
class Search:
    """One table row of `search-log.md`."""

    date: str  # the cell as written: `2026-12-07 (2) (big raw pass)`
    what: str
    new: str


class InternshipSource(Protocol):
    def mails(self) -> list[Mail]:
        """Every mail of every folder, follow-ups too, in FOLDERS order then by file."""
        ...

    def mail(self, folder: str, file: str) -> Mail | None:
        """One mail; None when there is no such file (or the name is not a mail's)."""
        ...

    def tracker(self) -> Tracker: ...

    def searches(self) -> list[Search]:
        """Newest first, as the log is written."""
        ...


class FolderInternship:
    def __init__(self, root: Path):
        self.root = root

    def mails(self) -> list[Mail]:
        rows = self.tracker().rows
        out = self.root / "outreach"
        return [
            parse_mail(path, folder, path.relative_to(out / folder).as_posix(), rows)
            for folder in FOLDERS
            for path in sorted(
                [*(out / folder).glob("*.md"), *(out / folder).glob("followups/*.md")]
            )
        ]

    def mail(self, folder: str, file: str) -> Mail | None:
        if folder not in FOLDERS or not _FILE.fullmatch(file):
            return None
        path = self.root / "outreach" / folder / file
        return parse_mail(path, folder, file, self.tracker().rows) if path.is_file() else None

    def tracker(self) -> Tracker:
        path = self.root / "tracker.csv"
        if not path.is_file():
            return Tracker([], [])
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f, restval="")
            rows = [row_of({k: v for k, v in r.items() if k is not None}) for r in reader]
            return Tracker(list(reader.fieldnames or []), rows)

    def searches(self) -> list[Search]:
        path = self.root / "search-log.md"
        if not path.is_file():
            return []
        return parse_searches(path.read_text(encoding="utf-8"))


class FakeInternship(FolderInternship):
    """The test fixture copied to `root`: demo writes change the copy, never the fixture.

    shortcut: the demo data is the test fixture, so it only runs from a source checkout.
    """

    def __init__(self, root: Path):
        shutil.copytree(FIXTURE, root, dirs_exist_ok=True)
        super().__init__(root)


def parse_mail(path: Path, folder: str, file: str, rows: list[Row]) -> Mail:
    """A mail file as `send_mail.py` reads it: `**To:**`, `**Subject:**` and `## Body`."""
    text = path.read_text(encoding="utf-8")

    def field(name: str) -> str:
        m = re.search(rf"^\*\*{name}:\*\*\s*(.+)$", text, re.M)
        return m.group(1).strip() if m else ""

    to = field("To")
    body = m.group(1).strip() if (m := _BODY.search(text)) else ""
    return Mail(
        folder, file, file.startswith("followups/"), to, field("Subject"), body, link(to, rows)
    )


def link(to: str, rows: list[Row]) -> int | None:
    """The first tracker row whose `contact` holds the address; None without one."""
    if not to:
        return None
    to = to.lower()
    return next(
        (i for i, r in enumerate(rows) if to in _EMAIL.findall(r.cells.get("contact", "").lower())),
        None,
    )


def row_of(cells: dict[str, str]) -> Row:
    application = not _EMAIL.search(cells.get("contact", ""))
    return Row(cells, application, cells.get("status", "").strip() not in CLOSED)


def parse_searches(text: str) -> list[Search]:
    """The table rows under the header; a commented-out row (`<!-- | … -->`) is not one."""
    lines = [s for line in text.splitlines() if (s := line.strip()).startswith("|")]
    rows = [s for s in lines if not _SEPARATOR.match(s)][1:]  # [0] is the header
    out = []
    for line in rows:
        cells = [c.strip() for c in line.strip("|").split("|", 2)]
        if len(cells) == 3:
            out.append(Search(*cells))
    return out
