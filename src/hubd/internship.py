"""The one interface hubd uses for the internship folder (docs/ROADMAP.md rule 4, step 1002).

The folder's layout is Anis's: `outreach/<folder>/*.md` (his `send_mail.py` reads them too),
`tracker.csv` and `search-log.md`. `FolderInternship` reads the real folder; `FakeInternship` is
a copy of the test fixture, for tests and `hubd --demo`.
Missing files read as empty, never an exception: the folder is edited by hand.
Writes (1003) change only what they must: a tracker cell keeps every other byte of the file.
"""

import csv
import io
import re
import shutil
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from hubd.states import InvalidTransition
from hubd.vault import _write_atomic

FOLDERS = ("to-check", "to-send", "sent", "replies")  # as in send_mail.py
# A status that ends a row: it is no longer a lead. Every other status is open (new, sent, ...).
CLOSED = {"rejected", "dropped", "closed"}
FIXTURE = Path(__file__).parents[2] / "tests" / "fixtures" / "internship"

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_FILE = re.compile(r"(followups/)?[\w.-]+\.md")  # a mail's name under its folder, no `..`
_BODY = re.compile(r"^## Body\s*\n(.*?)(?=^## |\Z)", re.M | re.S)
_SEPARATOR = re.compile(r"^\|[\s|:-]+\|$")
_CELL = re.compile(r'"(?:[^"]|"")*"|[^,\r\n]*')  # a CSV cell as written, its quotes kept
_EOL = re.compile(r"\r\n|\n|\r|\Z")


class Conflict(InvalidTransition):
    """The write does not fit the files as they are now (409); nothing was changed."""


@dataclass(frozen=True)
class Mail:
    folder: str  # one of FOLDERS
    file: str  # under the folder: `name.md`, or `followups/name.md` for a follow-up
    followup: bool
    to: str
    subject: str
    body: str
    row: int | None  # the tracker row (0 = first data line) whose `contact` holds the To address
    attachments: list[
        str
    ]  # the paths in `**Attachments:**`, as written (relative to the folder above)
    # What Anis runs from the folder above the internship folder; only a mail in `to-send/` has one.
    command: str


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

    def edit(self, row: int, company: str, role: str, changes: dict[str, str]) -> Row:
        """Set cells of one tracker row; `company` + `role` must still be that row's (1003)."""
        ...

    def check(self, file: str) -> Mail | None:
        """Anis checked a draft: `to-check/` to `to-send/`. None when no folder has the file."""
        ...

    def sent(self, file: str) -> Mail | None:
        """Anis ran `send_mail.py --send`: to `sent/` once `sent-log.csv` has the file."""
        ...


class FolderInternship:
    def __init__(self, root: Path):
        self.root = root

    def mails(self) -> list[Mail]:
        rows = self.tracker().rows
        out = self.root / "outreach"
        return [
            parse_mail(
                path, folder, path.relative_to(out / folder).as_posix(), rows, self.root.name
            )
            for folder in FOLDERS
            for path in sorted(
                [*(out / folder).glob("*.md"), *(out / folder).glob("followups/*.md")]
            )
        ]

    def mail(self, folder: str, file: str) -> Mail | None:
        if folder not in FOLDERS or not _FILE.fullmatch(file):
            return None
        path = self.root / "outreach" / folder / file
        return (
            parse_mail(path, folder, file, self.tracker().rows, self.root.name)
            if path.is_file()
            else None
        )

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

    def edit(self, row: int, company: str, role: str, changes: dict[str, str]) -> Row:
        rows = self.tracker().rows
        if not 0 <= row < len(rows) or (rows[row].cells["company"], rows[row].cells["role"]) != (
            company,
            role,
        ):
            raise Conflict(f"row {row} is not {company} / {role} any more: reload the tracker")
        if (status := changes.get("status")) is not None:
            known = sorted({s for r in rows if (s := r.cells.get("status", "").strip())})
            if status not in known:
                raise Conflict(f"unknown status {status!r}: one of {', '.join(known)}")
        edit_tracker(self.root / "tracker.csv", {row: changes})
        return self.tracker().rows[row]

    def check(self, file: str) -> Mail | None:
        if not (where := self._where(file)):
            return None
        if "to-check" not in where:
            raise Conflict(f"{file} is in {where[0]}/, not to-check/")
        return self._move(file, "to-check", "to-send", {"drafted": "planned"})

    def sent(self, file: str) -> Mail | None:
        if not (where := self._where(file)):
            return None
        if not (src := next((f for f in where if f in ("to-check", "to-send")), None)):
            if where[0] == "sent":  # `send_mail.py --send` moves the file itself
                return self.mail("sent", file)
            raise Conflict(f"{file} is in {where[0]}/")
        log = self.root / "sent-log.csv"
        with suppress(FileNotFoundError), log.open(newline="", encoding="utf-8") as f:
            if any(r.get("file") == f"sent/{file}" for r in csv.DictReader(f)):
                return self._move(file, src, "sent", {})
        raise Conflict("not in sent-log yet")

    def _where(self, file: str) -> list[str]:
        return [
            f
            for f in FOLDERS
            if _FILE.fullmatch(file) and (self.root / "outreach" / f / file).is_file()
        ]

    def _move(self, file: str, src: str, dest: str, status: dict[str, str]) -> Mail | None:
        """Move a mail (`followups/` kept), then point the tracker's notes at its new path and
        change its row's status by `status` (old -> new). A tracker that cannot be written moves
        the mail back."""
        mail = self.mail(src, file)
        assert mail
        source, target = (self.root / "outreach" / f / file for f in (src, dest))
        if target.exists():
            raise Conflict(f"{dest}/{file} is there already")
        old, new = f"outreach/{src}/{file}", f"outreach/{dest}/{file}"
        rows = self.tracker().rows
        edits = {
            i: {"notes": r.cells["notes"].replace(old, new)}
            for i, r in enumerate(rows)
            if old in r.cells.get("notes", "")
        }
        if mail.row is not None and (s := rows[mail.row].cells.get("status", "").strip()) in status:
            edits.setdefault(mail.row, {})["status"] = status[s]
        target.parent.mkdir(exist_ok=True)
        source.rename(target)
        try:
            if edits:
                edit_tracker(self.root / "tracker.csv", edits)
        except BaseException:
            target.rename(source)
            raise
        return self.mail(dest, file)


class FakeInternship(FolderInternship):
    """The test fixture copied to `root`: demo writes change the copy, never the fixture.

    shortcut: the demo data is the test fixture, so it only runs from a source checkout.
    """

    def __init__(self, root: Path):
        shutil.copytree(FIXTURE, root, dirs_exist_ok=True)
        super().__init__(root)


def parse_mail(path: Path, folder: str, file: str, rows: list[Row], root: str) -> Mail:
    """A mail file as `send_mail.py` reads it: `**To:**`, `**Subject:**` and `## Body`."""
    text = path.read_text(encoding="utf-8")

    def field(name: str) -> str:
        m = re.search(rf"^\*\*{name}:\*\*\s*(.+)$", text, re.M)
        return m.group(1).strip() if m else ""

    to = field("To")
    body = m.group(1).strip() if (m := _BODY.search(text)) else ""
    # hubd only builds the line: it never runs it
    command = f"python3 {root}/send_mail.py --send {root}/outreach/to-send/{file}"
    return Mail(
        folder,
        file,
        file.startswith("followups/"),
        to,
        field("Subject"),
        body,
        link(to, rows),
        re.findall(r"`([^`]+)`", field("Attachments")),
        command if folder == "to-send" else "",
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


def edit_tracker(path: Path, edits: dict[int, dict[str, str]]) -> None:
    """Set cells of data rows (0 = first, as `tracker()` counts them) and nothing else.

    Every other byte stays: quoting, line ends (Anis's file is CRLF), column order. The new file is
    read back with `csv` and must be the old rows with only those cells changed, else no write.
    """
    text = path.read_bytes().decode("utf-8")
    records = _records(text)
    columns = [_value(c) for c in records[0][0]] if records else []
    data = [cells for cells, _ in records[1:] if cells != [""]]  # csv skips blank lines too
    want = [r for r in _parse(text)[1:]]
    for i, changes in edits.items():
        if not 0 <= i < len(data):
            raise Conflict(f"tracker.csv has no row {i}")
        for name, value in changes.items():
            if name not in columns:
                raise Conflict(f"tracker.csv has no column {name}")
            j = columns.index(name)
            for row in (data[i], want[i]):
                row.extend([""] * (j + 1 - len(row)))
            data[i][j], want[i][j] = _quote(value), value
    new = "".join(",".join(cells) + eol for cells, eol in records)
    if _parse(new)[1:] != want:
        raise Conflict("tracker.csv: the write would change other rows, nothing written")
    _write_atomic(path, new.encode("utf-8"))


def _records(text: str) -> list[tuple[list[str], str]]:
    """Each CSV record as written: its cells, quotes kept, and its line end."""
    out, pos = [], 0
    while pos < len(text):
        cells = []
        while True:
            m = _CELL.match(text, pos)
            assert m  # the unquoted branch matches the empty string
            cells.append(m.group())
            pos = m.end()
            if text.startswith(",", pos):
                pos += 1
            elif e := _EOL.match(text, pos):
                out.append((cells, e.group()))
                pos = e.end()
                break
            else:
                raise Conflict(f"tracker.csv: cannot read the cell at character {pos}")
    return out


def _parse(text: str) -> list[list[str]]:
    return [r for r in csv.reader(io.StringIO(text, newline="")) if r]


def _value(cell: str) -> str:
    return cell[1:-1].replace('""', '"') if cell.startswith('"') else cell


def _quote(value: str) -> str:
    """As `csv` writes a cell: quoted only when it must be."""
    return '"' + value.replace('"', '""') + '"' if re.search(r'[,"\r\n]', value) else value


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
