"""The one interface hubd uses for the internship folder (docs/ROADMAP.md rule 4, step 1002).

The folder's layout is Anis's: `outreach/<folder>/*.md` (his `send_mail.py` reads them too),
`tracker.csv` and `search-log.md`. The check-replies step (1008) writes
`outreach/replies/<date>.md`: suggested status changes, none applied until Anis confirms it.
`FolderInternship` reads the real folder; `FakeInternship` is a copy of the test fixture, for
tests and `hubd --demo`.
Missing files read as empty, never an exception: the folder is edited by hand.
Writes (1003) change only what they must: a tracker cell keeps every other byte of the file.
"""

import csv
import io
import re
import shutil
from contextlib import suppress
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from hubd.states import InvalidTransition
from hubd.vault import _write_atomic

FOLDERS = ("to-check", "to-send", "sent", "replies")  # as in send_mail.py
# A status that ends a row: it is no longer a lead. Every other status is open (new, sent, ...).
CLOSED = {"rejected", "dropped", "closed"}
FIXTURE = Path(__file__).parents[2] / "tests" / "fixtures" / "internship"
# The check-replies step's command (1008): hubd writes it as `.claude/commands/sprint-<id>.md` in
# the internship folder. parse_replies reads the format it asks for.
CHECK_REPLIES = """---
description: Check replies to the internship mails (sprint-hub template check-replies)
---
# Check replies

Read Anis's Gmail through the Gmail connector and write the replies to his internship mails as
suggestions for sprint-hub. Nothing changes until Anis confirms each one in the hub.

Rules:
- Gmail is read only: use only its search and read tools (search threads, get a thread or a
  message). Never send, reply, forward, draft, label, unlabel, archive, trash or mark as spam.
- Write only `outreach/replies/<today>.md` (today as YYYY-MM-DD). Never change `tracker.csv`,
  `sent-log.csv` or a mail, never run `send_mail.py`. The folder is not a git repo: no commit.

1. Since: the date in the name of the newest `outreach/replies/YYYY-MM-DD.md`; with none, the
   first date in `sent-log.csv`.
2. Addresses: the `to` column of `sent-log.csv`.
3. Search Gmail for mail from those addresses, and in the threads of those mails, received on or
   after Since. Leave out the mails Anis sent. An auto-reply or out-of-office counts: say so.
4. Find each reply's tracker row: the first data row of `tracker.csv` whose `contact` holds the
   sender's address, else the row of that company. Row 0 is the first line under the header:
   count with Python's `csv` module, never by hand. A reply with no row goes in the notes above
   the first `## `, not in a section.
5. Write the file in exactly this format, one `## ` section per reply, oldest first:

# Replies <today>

Checked Gmail from <since> to <today>: <n> replies. <notes: replies with no row, anything unsure>

## <company, exactly as in the row's `company` cell>
- row: <the row number>
- from: <sender address>
- date: <YYYY-MM-DD the reply came>
- says: <what it says, in one line>
- suggest: status <the row's status now, as written> → <new status>
- follow_up_date: <YYYY-MM-DD; only when the reply gives a date to come back to>

   The new status is one already used in the `status` column (`rejected`, `processing`, ...).
   A reply that changes no status suggests the same one (`status processing → processing`),
   with a follow-up date if it gives one. Only the keys above, each once, in `- key: value` lines.
6. Today's file already there: keep its sections and their `- done:` lines exactly as they are,
   add only the new replies. Never write a `- done:` line: sprint-hub writes it.
7. Say how many replies you found and stop.
"""

# The tracker columns the search on claude.ai is not asked for: Anis's own record of each row.
PRIVATE = {"status", "date_applied", "follow_up_date", "notes"}
# The lines of SEARCH-STATE.md's Scope that go to claude.ai; the rest is about mails and Anis.
SCOPE = ("- Countries", "- Funded")
# Pointers to files claude.ai does not have: "(see X)", "(…: see X)", "against … in CLAUDE.md".
_SEE = re.compile(r"\s*\((?:[^()]*: )?see [^()]*\)| against [^:\n]*\.md\b")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_FILE = re.compile(r"(followups/)?[\w.-]+\.md")  # a mail's name under its folder, no `..`
_BODY = re.compile(r"^## Body\s*\n(.*?)(?=^## |\Z)", re.M | re.S)
_SEPARATOR = re.compile(r"^\|[\s|:-]+\|$")
_CELL = re.compile(r'"(?:[^"]|"")*"|[^,\r\n]*')  # a CSV cell as written, its quotes kept
_EOL = re.compile(r"\r\n|\n|\r|\Z")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}")
_ITEM = re.compile(r"- (\w+):\s*(.*)")
_SUGGEST = re.compile(r"status (\S+) (?:→|->) (\S+)")
REPLY_KEYS = ("row", "from", "date", "says", "suggest")  # each section has them all
ANSWERS = ("confirmed", "skipped")  # a `- done:` line hubd adds when Anis answers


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


@dataclass(frozen=True)
class Reply:
    """One `## <company>` section of a replies file: a suggested status change."""

    id: str  # `<date>-<n>`: the file's date, then the n-th section of it
    file: str  # `2026-12-15.md` under `outreach/replies/`
    line: int  # of its `## ` heading
    company: str
    row: int  # the tracker row, 0 = first data line
    sender: str  # `- from:`
    date: str
    says: str
    old: str
    new: str
    follow_up_date: str  # "" when the reply gives none
    state: str  # open, or one of ANSWERS
    answered: str = ""  # the day of its `- done:` line, "" while open


@dataclass(frozen=True)
class RepliesError:
    file: str
    line: int
    error: str


@dataclass(frozen=True)
class Replies:
    replies: list[Reply]  # newest file first
    errors: list[RepliesError]  # one per broken file: none of its suggestions is shown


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

    def search_prompt(self) -> str:
        """What `r` on Search runs copies for claude.ai, built from the files each time."""
        ...

    def replies(self) -> Replies:
        """The suggestions of every `outreach/replies/<date>.md`; other files there are mails."""
        ...

    def answer(self, reply_id: str, confirm: bool) -> Reply | None:
        """Confirm (the tracker row changes) or skip an open suggestion; None: no such id."""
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
                path,
                folder,
                path.name if path.parent.name == folder else f"followups/{path.name}",
                rows,
                self.root.name,
            )
            for folder in FOLDERS
            for path in sorted(
                [*(out / folder).glob("*.md"), *(out / folder).glob("followups/*.md")]
            )
            if not _is_replies(folder, path.name)
        ]

    def mail(self, folder: str, file: str) -> Mail | None:
        if folder not in FOLDERS or not _FILE.fullmatch(file) or _is_replies(folder, file):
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

    def search_prompt(self) -> str:
        def read(name: str) -> str:
            path = self.root / name
            return path.read_text(encoding="utf-8") if path.is_file() else ""

        tracker = self.tracker()
        return search_prompt(read("SEARCH.md"), read("SEARCH-STATE.md"), tracker)

    def replies(self) -> Replies:
        replies, errors = [], []
        for path in sorted((self.root / "outreach" / "replies").glob("*.md"), reverse=True):
            if _is_replies("replies", path.name):
                found, error = parse_replies(path.name, path.read_text(encoding="utf-8"))
                replies += found
                errors += [error] if error else []
        return Replies(replies, errors)

    def answer(self, reply_id: str, confirm: bool) -> Reply | None:
        if not (reply := next((r for r in self.replies().replies if r.id == reply_id), None)):
            return None
        if reply.state != "open":
            raise Conflict(f"{reply.company}: {reply.state} already")
        if confirm:
            rows = self.tracker().rows
            cells = rows[reply.row].cells if reply.row < len(rows) else {}
            if cells.get("company", "").strip().casefold() != reply.company.casefold():
                raise Conflict(f"tracker row {reply.row} is not {reply.company}")
            if (status := cells.get("status", "").strip()) != reply.old:
                raise Conflict(f"{reply.company}: status is {status} now, not {reply.old}")
            changes = {"status": reply.new}
            if reply.follow_up_date:
                changes["follow_up_date"] = reply.follow_up_date
            self.edit(reply.row, cells["company"], cells["role"], changes)
        path = self.root / "outreach" / "replies" / reply.file
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        end = reply.line  # after the section's last non-blank line
        for i in range(reply.line, len(lines)):
            if lines[i].startswith("## "):
                break
            if lines[i].strip():
                end = i + 1
        state = ANSWERS[0] if confirm else ANSWERS[1]
        eol = "\r\n" if lines[0].endswith("\r\n") else "\n"
        if not lines[end - 1].endswith(("\n", "\r")):
            lines[end - 1] += eol
        lines.insert(end, f"- done: {state} {date.today().isoformat()}{eol}")
        _write_atomic(path, "".join(lines).encode("utf-8"))
        return next(r for r in self.replies().replies if r.id == reply_id)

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

    def reset(self) -> None:
        """Back to the fixture: each e2e run of the internship flow (1011a) starts the same."""
        shutil.rmtree(self.root)
        shutil.copytree(FIXTURE, self.root)

    def log_sent(self, file: str) -> Mail | None:
        """What `send_mail.py --send` logs for a `to-send/` mail. None: no such mail."""
        if not (mail := self.mail("to-send", file)):
            return None
        with (self.root / "sent-log.csv").open("a", newline="", encoding="utf-8") as f:
            row = [date.today().isoformat(), f"sent/{file}", mail.to, mail.subject]
            csv.writer(f).writerow(row)
        return mail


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
        (i for i, r in enumerate(rows) if to in _emails(r.cells.get("contact", ""))),
        None,
    )


@lru_cache(maxsize=4096)  # Now asks for every mail and every row each time
def _emails(contact: str) -> list[str]:
    return _EMAIL.findall(contact.lower())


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


def search_prompt(rules: str, state: str, tracker: Tracker) -> str:
    """Only SEARCH.md's look-for, exclude and fit sections, the scope lines, each row's company
    and role, and the public column names: no other cell of the tracker."""

    def section(text: str, title: str) -> str:
        m = re.search(rf"^## (?:\d+\. )?{title}[^\n]*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
        return _SEE.sub("", m[1]).strip() if m else ""

    scope = [s for s in section(state, "Scope").splitlines() if s.startswith(SCOPE)]
    skip = dict.fromkeys(
        f"- {r.cells.get('company', '').strip()}: {r.cells.get('role', '').strip()}"
        for r in tracker.rows
    )
    columns = [c for c in tracker.columns if c not in PRIVATE]
    parts = [
        ("", "Search the web for internships for me. Read official pages and open each link. "
         "Never invent a role, a link or an email: write UNSURE."),
        ("What to look for", section(rules, "What to look for")),
        ("What to leave out", section(rules, "Exclude")),
        ("Scope", "\n".join(scope)),
        ("Fit and chance", section(rules, "Score fit")),
        ("Already known: skip these", "\n".join(skip)),
        ("Result", "One markdown table, one row per role, best chance first, with these columns:\n"
         f"| {' | '.join(columns)} |" if columns else "One markdown table, one row per role."),
    ]  # fmt: skip
    return "\n\n".join(f"## {t}\n{body}" if t else body for t, body in parts if body) + "\n"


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


def _is_replies(folder: str, name: str) -> bool:
    """`replies/<date>.md` is a check-replies file, not a mail."""
    return folder == "replies" and _DAY.fullmatch(name.removesuffix(".md")) is not None


def _day(value: str) -> bool:
    try:
        return bool(_DAY.fullmatch(value)) and date.fromisoformat(value) is not None
    except ValueError:
        return False


def parse_replies(file: str, text: str) -> tuple[list[Reply], RepliesError | None]:
    """A check-replies file: `## <company>` sections of `- key: value` lines (the format is in
    CHECK_REPLIES). Lines above the first `## ` are free. The first error breaks the whole file:
    a half-read file could confirm the wrong row."""
    sections: list[tuple[int, str, dict[str, tuple[str, int]]]] = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if line.startswith("## "):
            sections.append((n, line[3:].strip(), {}))
        elif not sections or not line:
            continue
        elif not (m := _ITEM.fullmatch(line)):
            return [], RepliesError(file, n, "not a `- key: value` line")
        elif m[1] not in (*REPLY_KEYS, "follow_up_date", "done"):
            return [], RepliesError(file, n, f"unknown key `{m[1]}`")
        elif m[1] in sections[-1][2]:
            return [], RepliesError(file, n, f"`{m[1]}` twice")
        else:
            sections[-1][2][m[1]] = (m[2].strip(), n)
    out = []
    for i, (n, company, fields) in enumerate(sections, 1):
        if missing := [k for k in REPLY_KEYS if not fields.get(k, ("",))[0]]:
            return [], RepliesError(file, n, f"{company}: no `- {missing[0]}:`")
        value = {k: v for k, (v, _) in fields.items()}
        at = {k: line for k, (_, line) in fields.items()}
        if not value["row"].isdigit():
            return [], RepliesError(file, at["row"], "row: a tracker row number")
        for key in ("date", "follow_up_date"):
            if value.get(key) and not _day(value[key]):
                return [], RepliesError(file, at[key], f"{key}: a date, YYYY-MM-DD")
        if not (suggest := _SUGGEST.fullmatch(value["suggest"])):
            return [], RepliesError(file, at["suggest"], "suggest: `status <old> → <new>`")
        state = value.get("done", "open").split(" ")[0]
        if state not in ("open", *ANSWERS):
            return [], RepliesError(file, at["done"], f"done: {' or '.join(ANSWERS)}")
        out.append(
            Reply(
                f"{file.removesuffix('.md')}-{i}",
                file,
                n,
                company,
                int(value["row"]),
                value["from"],
                value["date"],
                value["says"],
                suggest[1],
                suggest[2],
                value.get("follow_up_date", ""),
                state,
                value.get("done", "").partition(" ")[2],
            )
        )
    return out, None
