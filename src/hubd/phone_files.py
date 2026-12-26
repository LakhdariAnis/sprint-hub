"""`phone/files/` and `phone/files.json`: the files Claude made for Anis, and `phone/chat-reports/`:
the reports of the chats without a step (1705), for the Android app (docs/phone-format.md). The
limits, the links and the internship project are decided here, before anything leaves the laptop."""

import asyncio
import hashlib
import json
import logging
import os
import shutil
from contextlib import suppress
from pathlib import Path

from hubd import files, phone_chats, step_report, syncthing
from hubd.chats import Chat, Chats
from hubd.daemon import Hub
from hubd.vault import _write_atomic

log = logging.getLogger(__name__)

VERSION = 1
REPORTS = "chat-reports"  # `<chat>/report.md` with its pictures and videos
ALL = 200_000_000  # bytes of all the copies: the newest files go first
NAME = 200  # bytes of a picture's name: it keeps its own, and `.tmp` has to fit behind it
MOST = 300  # rows of the list, the newest
EVERY = 5.0  # seconds between two looks
NO_ROOM = "no room for more: only on the laptop"


def chat_rules(hub: Hub, chat: Chat) -> str:
    """Its report, and the files for Anis unless they never go to the phone."""
    where = files.of_chat(hub.vault, chat.id)
    rules = files.report_rules(where)
    if chat.project is not None and chat.project not in phone_chats.visible(hub):
        return rules
    return f"{rules}\n{files.rules(where)}"


class PhoneFiles:
    """Keeps `phone/files/` and `phone/files.json` as the folders are."""

    def __init__(self, hub: Hub, chats: Chats | None = None) -> None:
        self.hub, self.chats = hub, chats
        self.folder = hub.vault / "phone" / files.FOLDER
        self.reports: dict[str, dict] = {}  # chat -> `report` of its row in `state.json`
        self.at = -EVERY  # `hub.clock` of the last look
        self.ignored = False  # Syncthing leaves Claude's own folders alone
        self.error = ""

    async def tick(self) -> bool:
        """True: a report of a chat is new or went, so `state.json` says something else."""
        now, was = self.hub.clock(), self.reports
        if now - self.at < EVERY:
            return False
        self.at = now
        owners, chats = self._owners(), self._report_chats()
        try:
            self.hub.left_out = await asyncio.to_thread(self._sync, owners, chats)
            self.error = ""
        except Exception as exc:  # the phone's files never stop hubd; tried again in `EVERY`
            if repr(exc) != self.error:
                log.error("phone: the files were not copied", exc_info=exc)
            self.error = repr(exc)
        return self.reports != was

    def _report_chats(self) -> list[str]:
        """Those in `chats`, and the internship's: only their reports go (Anis, 2026-12-25)."""
        if self.chats is None:
            return []
        found = [c for own in (False, True) for c in phone_chats.recent(self.hub, self.chats, own)]
        return [c.id for c in found if Path(c.id).name == c.id]

    def _owners(self) -> list[tuple[dict, Path]]:
        """Whose files may go: the steps and chats of the projects the phone sees."""
        vault, shown = self.hub.vault, phone_chats.visible(self.hub)
        out = [
            (
                {"project": e.project, "step": e.step.step, "chat": None},
                files.of_step(vault, e.project, e.step.step),
            )
            for e in self.hub.index.steps
            if e.project in shown and Path(e.step.step).name == e.step.step
        ]
        for c in phone_chats.recent(self.hub, self.chats) if self.chats else []:
            if Path(c.id).name == c.id:
                out.append(
                    ({"project": c.project, "step": None, "chat": c.id}, files.of_chat(vault, c.id))
                )
        return out

    def _sync(self, owners: list[tuple[dict, Path]], chats: list[str]) -> dict[Path, str]:
        """Copy, list, remove. The files that stay on the laptop, and why."""
        vault = self.hub.vault
        if not self.ignored:  # before the first copy: else Syncthing takes the big ones too
            syncthing.ensure_stignore(vault)
            self.ignored = True
        if not phone_chats._own(self.folder):
            return {}
        # Made once and never removed: Syncthing does not watch a folder that was made again.
        self.folder.mkdir(parents=True, exist_ok=True)
        room = self._sync_reports(chats)
        found = []
        for owner, where in owners:
            made = files.made(vault, where)
            found += [(owner, f) for f in (files.to_send(made) if owner["chat"] else made)]
        found.sort(key=lambda x: (-x[1].changed, str(x[1].path)))
        rows, left, kept = [], {}, set()
        for owner, f in found[:MOST]:
            path = why = None
            if f.size > files.EACH:
                why = files.TOO_BIG
            elif f.size > room:
                why = NO_ROOM
            else:
                # No name of Claude's: two can be the same, and Android's storage refuses some.
                name = hashlib.sha256(str(f.path.relative_to(vault)).encode()).hexdigest()[:16]
                if not _copy(f, self.folder / name):
                    continue  # Claude still writes it: the next look
                room -= f.size
                kept.add(name)
                path = f"phone/{files.FOLDER}/{name}"
            if why:
                left[f.path] = why
            file = {"name": f.path.name, "size": f.size, "at": f.at, "path": path, "why": why}
            rows.append(owner | file)
        data = json.dumps(
            {"version": VERSION, "files": rows}, ensure_ascii=False, separators=(",", ":")
        ).encode()
        listing = self.folder.with_name("files.json")
        if not listing.is_file() or listing.read_bytes() != data:
            _write_atomic(listing, data)
        for old in self.folder.iterdir():  # after the list that does not name it any more
            if old.name not in kept and not old.is_dir():
                old.unlink(missing_ok=True)
        return left

    def _sync_reports(self, chats: list[str]) -> int:
        """Copy the reports of these chats and remove the others. The bytes left for the files."""
        vault, room, rows = self.hub.vault, ALL, {}
        root = self.hub.vault / "phone" / REPORTS
        if not phone_chats._own(root):
            self.reports = {}
            return room
        root.mkdir(parents=True, exist_ok=True)
        found = {c: files.report_of(files.made(vault, files.of_chat(vault, c))) for c in chats}
        kept: set[Path] = set()
        written = [(chat, parts) for chat, parts in found.items() if parts]
        for chat, parts in sorted(written, key=lambda x: -x[1][0].changed):
            folder, here = root / chat, []
            if not phone_chats._own(folder):
                continue
            folder.mkdir(exist_ok=True)
            for f in parts:
                to = folder / f.path.name
                if f.size > min(files.EACH, room) or len(os.fsencode(to.name)) > NAME:
                    continue
                _copy(f, to)
                if to.is_file():  # else Claude still writes it: the next look
                    here.append(to)
                    room -= f.size
            kept.update(here)
            if folder / step_report.FILE in here:
                videos = sum(f.suffix.lower() in step_report.VIDEOS for f in here)
                rows[chat] = {
                    "path": f"phone/{REPORTS}/{chat}/{step_report.FILE}",
                    "at": parts[0].at,
                    "pictures": len(here) - 1 - videos,
                    "videos": videos,
                }
        # The folder of a chat stays, empty: Syncthing does not watch one that was made again.
        for old in root.glob("*/*"):
            if old not in kept and phone_chats._own(old.parent) and not old.is_dir():
                old.unlink(missing_ok=True)
        self.reports = rows
        return room


def _copy(made: files.Made, to: Path) -> bool:
    """False: it changed or went meanwhile, nothing done. The copy has the time of the file."""
    was = (made.changed, made.size)
    with suppress(FileNotFoundError):
        there = to.stat(follow_symlinks=False)
        if (there.st_mtime_ns, there.st_size) == was:
            return True
    part = to.with_name(f"{to.name}.tmp")
    try:
        # NOFOLLOW: it can have become a link since `made` looked.
        fd = os.open(made.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return False
    with open(fd, "rb") as file, part.open("wb") as out:
        shutil.copyfileobj(file, out)
        now = os.fstat(fd)
    if (now.st_mtime_ns, now.st_size) != was:
        part.unlink()
        return False
    os.utime(part, ns=(made.changed, made.changed))
    os.replace(part, to)
    return True
