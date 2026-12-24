"""The files Claude made for Anis (1608): one folder per step, beside its report, and one per chat.

Syncthing leaves these folders on the laptop (`syncthing.NEEDED`): `phone_files` copies what may go.
"""

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from hubd import step_report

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


def view(vault: Path, where: Path, left: dict[Path, str]) -> list[dict]:
    """The folder's files for the PC app; `why`: it is only on the laptop."""
    return [
        {
            "name": f.path.name,
            "size": f.size,
            "at": f.at,
            "why": left.get(f.path) or (TOO_BIG if f.size > EACH else None),
        }
        for f in made(vault, where)
    ]


def find(vault: Path, where: Path, name: str) -> Path | None:
    return next((f.path for f in made(vault, where) if f.path.name == name), None)
