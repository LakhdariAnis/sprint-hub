"""`phone/chats/<project>/<step>.json`: what was said in a step's chat, for the Android app
(docs/phone-format.md)."""

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

from hubd import phone_inbox
from hubd.daemon import Hub
from hubd.model import State
from hubd.runners.chat import transcript_roots
from hubd.transcript import Said
from hubd.vault import StepEntry, _write_atomic

log = logging.getLogger(__name__)

VERSION = 1
KEEP = 50  # messages
MAX_BYTES = 100_000
EVERY = 5.0  # seconds between two looks at the session files, so between two writes of a file
STARTING = timedelta(minutes=2)  # a new run may have no session file yet
# Why a chat is not readable, when it is not the account
NO_FILE = "Claude wrote nothing down for this chat: it did not start, or its file is gone"
NOT_READ = "hubd could not open the file Claude keeps this chat in"
UNKNOWN = "hubd does not know how to read the file Claude keeps this chat in. Read it on the laptop"

Key = tuple[str, str]  # project, step


class ChatFiles:
    """Keeps the chat file of every step that has a run and is not approved."""

    def __init__(self, hub: Hub, sessions: Path | None) -> None:
        """`sessions`: where Claude keeps its session files; None (demo and tests): no files."""
        self.hub, self.sessions = hub, sessions
        self.folder = hub.vault / "phone" / "chats"
        self.said: dict[Key, Said] = {}
        self.sent: dict[str, list[dict]] = {}  # session -> what Anis sent it through hubd
        self.wrote: dict[Key, dict] = {}  # what each file says, but `written_at`
        self.at = -EVERY  # `hub.clock` of the last look
        self.error = ""

    async def tick(self) -> bool:
        """Write what is new. True: a file came or went, so `state.json` says something else."""
        now = self.hub.clock()
        if self.sessions is None or now - self.at < EVERY:
            return False
        self.at = now
        # The internship project's chats can name companies and hold mails.
        shown = {
            p
            for p, s in self.hub.index.projects.items()
            if not s.archived and s.type != "internship"
        }
        wanted = self._wanted(shown)
        self.sent = self._sent()
        try:
            changed = await asyncio.to_thread(self._sync, wanted, shown)  # hubd goes on meanwhile
        except Exception as exc:  # the phone's files never stop hubd; tried again in `EVERY`
            if repr(exc) != self.error:
                log.error("phone: the chats were not written", exc_info=exc)
            self.error = repr(exc)
            return False
        self.error = ""
        return changed

    def _wanted(self, shown: set[str]) -> dict[Key, tuple[str, bool, str | None]]:
        """Each step's session, whether its run has just started, and what keeps Claude from
        starting (1305)."""
        return {
            (e.project, e.step.step): (
                e.step.runs[-1].session,
                self.hub.now() - e.step.runs[-1].started < STARTING,
                self._waits(e),
            )
            for e in self.hub.index.steps
            if e.project in shown
            and e.step.state != State.approved
            and e.step.runs
            and Path(e.step.step).name == e.step.step  # it becomes a file name
        }

    def _waits(self, entry: StepEntry) -> str | None:
        lacks = self.hub.lacks.get((entry.project, entry.step.step), {})
        # Without the hooks Claude does start.
        found = [lacks[k] for k in ("login", "trust") if k in lacks]
        return ". ".join(found) if found and entry.step.state == State.doing else None

    def _sent(self) -> dict[str, list[dict]]:
        """The messages each session got from hubd (1214), as messages of the file."""
        sent: dict[str, list[dict]] = {}
        for m in self.hub.messages.values():
            if m["state"] == "got":
                at = datetime.fromisoformat(m["ended"]).astimezone().isoformat(timespec="seconds")
                tap = m["id"] if re.fullmatch(phone_inbox.ID, m["id"]) else None
                message = {"from": "me", "at": at, "text": m["text"], "action": tap}
                sent.setdefault(m["session"], []).append(message)
        return sent

    def _sync(self, wanted: dict[Key, tuple[str, bool, str | None]], shown: set[str]) -> bool:
        # Made before the first chat and never removed: Syncthing does not watch a folder that was
        # removed and made again, so its chats came once an hour (1305).
        for project in shown:
            if _own(self.folder / project):
                (self.folder / project).mkdir(parents=True, exist_ok=True)
        there = {
            (p.parent.name, p.stem): p
            for p in self.folder.glob("*/*.json")
            if p.is_file() and _own(p.parent)
        }
        changed = False
        for key in there.keys() - wanted.keys():
            there[key].unlink(missing_ok=True)
            changed = True
        for key in (self.said.keys() | self.wrote.keys()) - wanted.keys():
            self.said.pop(key, None)
            self.wrote.pop(key, None)
        files = self._session_files({session for session, *_ in wanted.values()})
        for key, (session, starting, waits) in wanted.items():
            if not _own(self.folder / key[0]):
                continue
            new = self._chat(key, files.get(session), waits)
            if not new["readable"] and starting and not waits:
                continue
            if key in there and key not in self.wrote:
                self.wrote[key] = _read(there[key])  # by the hubd before this one
            if key in there and self.wrote[key] == new:
                continue
            self._write(key, new)
            self.wrote[key] = new
            changed |= key not in there
        return changed

    def _session_files(self, sessions: set[str]) -> dict[str, Path]:
        """`<folder>/<session>.jsonl`; a chat resumed in another folder has two: the newest."""
        found: dict[str, list[Path]] = {}
        for root in transcript_roots(self.sessions):
            for path in root.glob("*/*.jsonl"):
                if path.stem in sessions:
                    found.setdefault(path.stem, []).append(path)
        return {s: max(paths, key=_changed) for s, paths in found.items()}

    def _chat(self, key: Key, path: Path | None, waits: str | None = None) -> dict:
        said, why = self.said.get(key), NO_FILE
        if path is None:
            self.said.pop(key, None)
            said = None
        elif said is None or said.path != path:
            said = self.said[key] = Said(path, KEEP)
        if said:
            try:
                said.read()
            except OSError as exc:
                log.warning("phone: the chat of %s %s was not read (%s)", *key, exc)
                self.said.pop(key)
                said, why = None, NOT_READ
        readable = said is not None and said.known
        if said and not readable:
            why = UNKNOWN
        messages, cut = [], readable and said.cut
        if readable:
            mine = self.sent.get(path.stem, [])
            messages = _merged(list(said.messages), mine, cut)
            cut |= len(messages) > KEEP
            messages = messages[-KEEP:]
        chat = {
            "version": VERSION,
            "project": key[0],
            "step": key[1],
            "readable": readable,
            "why": None if readable else waits or why,
            "cut": cut,
            "messages": messages,
        }
        room = MAX_BYTES - 1000  # for the fields around the messages
        for n, message in enumerate(reversed(messages)):
            room -= len(_bytes(message)) + 1
            if room < 0:
                chat |= {"cut": True, "messages": messages[len(messages) - n :]}
                break
        return chat

    def _write(self, key: Key, chat: dict) -> None:
        project, step = key
        path = self.folder / project / f"{step}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        at = self.hub.now().astimezone().isoformat(timespec="seconds")
        _write_atomic(path, _bytes(chat | {"written_at": at}))


def _merged(said: list[dict], mine: list[dict], cut: bool) -> list[dict]:
    """`mine` put between what was said, by time; with `cut` not what is older."""
    out, rest = [], list(mine)
    for m in said:
        while m["at"] and rest and _at(rest[0]) < _at(m):
            first = rest.pop(0)
            if out or not cut:
                out.append(first)
        out.append(m)
    return out + rest


def _at(message: dict) -> datetime:
    return datetime.fromisoformat(message["at"])


def _own(folder: Path) -> bool:
    """A link in its place would have hubd write and remove files in another folder."""
    return folder.resolve() == folder


def _bytes(value: dict) -> bytes:
    # Half of an emoji can be in a session file: UTF-8 has no bytes for it.
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode(errors="replace")


def _read(path: Path) -> dict:
    try:
        chat = json.loads(path.read_bytes())
        return {k: v for k, v in chat.items() if k != "written_at"}
    except (OSError, ValueError, AttributeError):
        return {}


def _changed(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0
