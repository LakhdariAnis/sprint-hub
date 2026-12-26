"""The files Claude made for Anis (1608): one folder per step, beside its report, and one per chat.

Syncthing leaves these folders on the laptop (`syncthing.NEEDED`): `phone_files` copies what may go.
"""

import os
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from hubd import step_report
from hubd.step_report import FILE, MEDIA

FOLDER = "files"  # in a report's folder, in `chats/scratch/` and in `phone/`
EACH = 20_000_000  # bytes of one file on the phone
TOO_BIG = "too big: only on the laptop"

RULES = """\
When you make a file that Anis asked for or will send on (a report for a client, a PDF, a \
picture), put it in {folder}/ (make the folder): he opens it and shares it from his phone. Only \
finished files that are meant for him or for whom he sends them to: never code, secrets, logs or \
files you only work with. Straight in that folder, with a name that says what it is; links and \
folders in it are not taken. A new version keeps its name. A file over 20 MB stays on the laptop: \
make it smaller when that does no harm.
"""

# The report of a chat (1705): the parts of a step's report, without what only a step has.
REPORT = """\
When Anis asks for a report, also in the middle of the work, and when a longer piece of work is \
done, write {folder}/report.md (make the folder), its pictures and videos next to it. He reads it \
on the PC and on his phone: short, plain words. `# <title>`, one sentence that says it all, then \
only those of these parts that fit: `## What changed`, `## See it`, `## Not checked`, \
`## Needs from you`, `## Details`. A picture or video stands on a line of its own, \
`![<what to look at>](1.png)`, only bare file names. Pictures under 1 MB, videos mp4 or webm under \
5 MB, no secrets. A new version replaces the old one.
"""


@dataclass(frozen=True)
class Made:
    path: Path
    size: int
    changed: int  # ns

    @property
    def at(self) -> str:
        at = datetime.fromtimestamp(self.changed / 1e9)
        return at.astimezone().isoformat(timespec="seconds")


def of_step(vault: Path, project: str, step_id: str) -> Path:
    return step_report.folder(vault, project, step_id) / FOLDER


def of_chat(vault: Path, chat_id: str) -> Path:
    """Inside the folder that a chat with no project may write in (`permits.refuse`)."""
    return vault / "chats" / "scratch" / FOLDER / chat_id


def rules(where: Path) -> str:
    return RULES.format(folder=where)


def report_rules(where: Path) -> str:
    return REPORT.format(folder=where)


def report_folder_in(text: str) -> Path | None:
    """The folder `report_rules` names: how FakeChat, like Claude, learns it."""
    m = re.search(r"write (.+)/report\.md \(make", text)
    return Path(m[1]) if m else None


def made(vault: Path, where: Path) -> list[Made]:
    """The files straight in the folder. Never a link, nor a folder reached through one: what it
    points to was not put here for Anis. Nor a hidden or half-written file."""
    try:
        with os.scandir(where) as found:
            files = [
                Made(where / f.name, stat.st_size, stat.st_mtime_ns)
                for f in found
                if f.is_file(follow_symlinks=False)
                and not f.name.startswith(".")
                and not f.name.endswith(".tmp")
                and f.name.isprintable()  # also: it can be written as UTF-8
                and (stat := f.stat(follow_symlinks=False)).st_size
            ]
    except (FileNotFoundError, NotADirectoryError):
        return []
    if files and where.resolve() != vault.resolve() / where.relative_to(vault):
        return []
    return sorted(files, key=lambda f: (f.changed, f.path.name))


def report_of(made: list[Made]) -> list[Made]:
    """Of a chat's files: `report.md` and the pictures and videos it shows; none without one."""
    report = next((f for f in made if f.path.name == FILE), None)
    if report is None:
        return []
    try:
        shown = step_report.shown(report.path.read_text(errors="replace"))
    except OSError:  # it went meanwhile
        return []
    return [
        report,
        *(f for f in made if f.path.suffix.lower() in MEDIA and f.path.name in shown),
    ]


def to_send(made: list[Made]) -> list[Made]:
    """Of a chat's files those that are not its report."""
    report = report_of(made)
    return [f for f in made if f not in report]


def view(files: list[Made], left: dict[Path, str]) -> list[dict]:
    """The files for the PC app; `why`: it is only on the laptop."""
    return [
        {
            "name": f.path.name,
            "size": f.size,
            "at": f.at,
            "why": left.get(f.path) or (TOO_BIG if f.size > EACH else None),
        }
        for f in files
    ]


def find(vault: Path, where: Path, name: str) -> Path | None:
    return next((f.path for f in made(vault, where) if f.path.name == name), None)
