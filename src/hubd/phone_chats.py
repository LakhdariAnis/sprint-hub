"""`phone/chats/<project>/<step>.json` and `phone/free-chats/<chat>.json`: what was said in a step's
chat, and in a chat without a step, for the Android app (docs/phone-format.md)."""

import asyncio
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from hubd import folders, permits, phone_inbox
from hubd.chats import Chat, Chats
from hubd.daemon import Hub
from hubd.model import State
from hubd.runners.chat import transcript_roots
from hubd.transcript import Said
from hubd.vault import StepEntry, _write_atomic

log = logging.getLogger(__name__)

VERSION = 1
KEEP = 50  # messages
MAX_BYTES = 100_000
FREE = "free-chats"  # the folder of the chats without a step
MOST = 20  # of them
DAYS = timedelta(days=7)  # a closed one goes this long after its last message
EVERY = 5.0  # seconds between two looks at the session files, so between two writes of a file
STARTING = timedelta(minutes=2)  # a new run may have no session file yet
# Why a chat is not readable, when it is not the account
NO_FILE = "Claude wrote nothing down for this chat: it did not start, or its file is gone"
NOT_READ = "hubd could not open the file Claude keeps this chat in"
UNKNOWN = "hubd does not know how to read the file Claude keeps this chat in. Read it on the laptop"

Key = Path  # of the file, in `phone/`


@dataclass
class Source:
    """What one chat file is made of."""

    head: dict[str, str]  # its first fields: which chat it is
    session: str
    starting: bool  # it has just begun: Claude's file may still come
    waits: str | None  # what keeps Claude from starting (1305)
    # What Anis sent it through hubd. A step's Claude gets it in a text of hubd's own; in a chat
    # without a step (`own` False) it is in Claude's file like any other message.
    sent: list[dict]
    own: bool = True
    asks: list[dict] = field(default_factory=list)  # Claude's permission questions that wait
    calls: dict[str, dict] = field(default_factory=dict)  # request -> the input Claude itself gave


def visible(hub: Hub) -> set[str]:
    """The projects whose chats go to the phone. The internship project's can name companies and
    hold mails."""
    projects = hub.index.projects.items()
    return {p for p, s in projects if not s.archived and s.type != "internship"}


def recent(hub: Hub, chats: Chats, internship: bool = False) -> list[Chat]:
    """The chats without a step that the phone gets, the last used first. `internship`: those of
    that project instead, of which only the reports go (1705)."""
    shown, since = visible(hub), hub.now() - DAYS
    if internship:
        projects = hub.index.projects.items()
        shown = {p for p, s in projects if not s.archived and s.type == "internship"}

    def ours(c: Chat) -> bool:
        if c.project is not None:
            return c.project in shown
        return internship == bool(c.folder and hub.of_internship(c.cwd))

    return sorted(
        (c for c in chats.chats.values() if c.saved and ours(c) and (c.open or c.stamp >= since)),
        key=lambda c: c.stamp,
        reverse=True,
    )[:MOST]


def recent_folders(hub: Hub, chats: Chats) -> list[str]:
    """Where the last chats ran, as `~/…`: the phone offers them for a new one (1611c)."""
    ran = [f for f in chats.folders() if not hub.of_internship(f)]
    return folders.suggest(ran, hub.home, hub.vault)


def failed(chat: Chat) -> str | None:
    """Why the last message got no whole answer, such as a Claude that did not start."""
    events = chat.turns[-1]["events"] if chat.turns else []
    why = next((e["message"] for e in reversed(events) if e["kind"] == "error"), None)
    return why if why is None or len(why) <= 300 else why[:299] + "…"


def questions(chat: Chat) -> list[dict]:
    """The permission cards of a chat without a step that wait for Anis."""
    waiting = [(r, wide, call) for r, (f, wide, call) in chat.asking.items() if not f.done()]
    why = _why(chat) if waiting else None
    return [permits.question(chat.id, r, call, why, wide) for r, wide, call in waiting]


def _why(chat: Chat) -> str | None:
    """What Claude wrote right before the tool it asks for."""
    turn = next((t for t in chat.turns if not t["done"]), None)
    for event in reversed(turn["events"] if turn else []):
        if event["kind"] == "text":
            return event["text"]
        if event["kind"] == "tool_result":  # what is before it was about another tool
            return None
    return None


class ChatFiles:
    """Keeps the chat file of every step that has a run and is not approved, and of the last chats
    without a step."""

    def __init__(
        self,
        hub: Hub,
        sessions: Path | None,
        chats: Chats | None = None,
        said: Callable[[], dict[str, list[dict]]] = dict,
    ) -> None:
        """`sessions`: where Claude keeps its session files; None (demo and tests): no files.
        `chats`: those without a step, and `said` what Anis wrote in each from the phone."""
        self.hub, self.sessions, self.free, self.from_phone = hub, sessions, chats, said
        self.folder = hub.vault / "phone"
        self.said: dict[Key, Said] = {}
        self.sent: dict[str, list[dict]] = {}  # session of a step -> what Anis sent it
        self.wrote: dict[Key, dict] = {}  # what each file says, but `written_at`
        self.at = -EVERY  # `hub.clock` of the last look
        self.error = ""

    async def tick(self) -> bool:
        """Write what is new. True: a file came or went, so `state.json` says something else."""
        now = self.hub.clock()
        if self.sessions is None or now - self.at < EVERY:
            return False
        self.at = now
        shown = visible(self.hub)
        self.sent = self._sent()
        wanted = self._wanted(shown) | self._wanted_free()
        try:
            changed = await asyncio.to_thread(self._sync, wanted, shown)  # hubd goes on meanwhile
        except Exception as exc:  # the phone's files never stop hubd; tried again in `EVERY`
            if repr(exc) != self.error:
                log.error("phone: the chats were not written", exc_info=exc)
            self.error = repr(exc)
            return False
        self.error = ""
        return changed

    def _wanted(self, shown: set[str]) -> dict[Key, Source]:
        out = {}
        for e in self.hub.index.steps:
            step = e.step
            if e.project not in shown or step.state == State.approved or not step.runs:
                continue
            if Path(step.step).name != step.step:  # it becomes a file name
                continue
            run = step.runs[-1]
            waiting = self.hub.permits.waiting(run.session)
            out[Path("chats", e.project, f"{step.step}.json")] = Source(
                {"project": e.project, "step": step.step},
                run.session,
                self.hub.now() - run.started < STARTING,
                self._waits(e),
                self.sent.get(run.session, []),
                asks=[
                    permits.question(run.session, r, a.call, None, False)
                    for r, a in waiting.items()
                ],
                calls={r: a.tool_input for r, a in waiting.items() if not a.agent},
            )
        return out

    def _wanted_free(self) -> dict[Key, Source]:
        if self.free is None:
            return {}
        said, now = self.from_phone(), self.hub.now()
        return {
            Path(FREE, f"{c.id}.json"): Source(
                {"chat": c.id},
                c.id,
                now - c.created < STARTING,
                failed(c),
                said.get(c.id, []),
                own=False,
                asks=questions(c),
            )
            for c in recent(self.hub, self.free)
            if Path(c.id).name == c.id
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
                message["pictures"] = len(m.get("pictures", []))
                sent.setdefault(m["session"], []).append(message)
        return sent

    def _sync(self, wanted: dict[Key, Source], shown: set[str]) -> bool:
        # Made before the first chat and never removed: Syncthing does not watch a folder that was
        # removed and made again, so its chats came once an hour (1305).
        folders = [self.folder / "chats" / project for project in shown]
        if self.free is not None:
            folders.append(self.folder / FREE)
        for folder in folders:
            if _own(folder):
                folder.mkdir(parents=True, exist_ok=True)
        there = {
            p.relative_to(self.folder): p
            for pattern in ("chats/*/*.json", f"{FREE}/*.json")
            for p in self.folder.glob(pattern)
            if p.is_file() and _own(p.parent)
        }
        changed = False
        for key in there.keys() - wanted.keys():
            there[key].unlink(missing_ok=True)
            changed = True
        for key in (self.said.keys() | self.wrote.keys()) - wanted.keys():
            self.said.pop(key, None)
            self.wrote.pop(key, None)
        files = self._session_files({source.session for source in wanted.values()})
        for key, source in wanted.items():
            if not _own((self.folder / key).parent):
                continue
            new = self._chat(key, files.get(source.session), source)
            if not new["readable"] and source.starting and not source.waits:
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

    def _chat(self, key: Key, path: Path | None, source: Source) -> dict:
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
                log.warning("phone: %s was not written, its chat was not read (%s)", key, exc)
                self.said.pop(key)
                said, why = None, NOT_READ
        readable = said is not None and said.known
        if said and not readable:
            why = UNKNOWN
        messages, cut = [], readable and said.cut
        if readable:
            messages, mine = list(said.messages), source.sent
            if not source.own:
                messages, mine = _named(messages, mine)
            messages = _merged(messages, mine, cut)
            cut |= len(messages) > KEEP
            messages = messages[-KEEP:]
        asks = [
            a | {"why": permits.cut_why(said.why(source.calls[a["request"]]))}
            if said and a["request"] in source.calls
            else a
            for a in source.asks[: permits.PHONE_ASKS]
        ]
        chat = {
            "version": VERSION,
            **source.head,
            "readable": readable,
            "why": None if readable else source.waits or why,
            "cut": cut,
            "asks": asks,
            "messages": messages,
        }
        room = MAX_BYTES - 1000 - len(_bytes(asks))  # 1000: the other fields
        for n, message in enumerate(reversed(messages)):
            room -= len(_bytes(message)) + 1
            if room < 0:
                chat |= {"cut": True, "messages": messages[len(messages) - n :]}
                break
        return chat

    def _write(self, key: Key, chat: dict) -> None:
        path = self.folder / key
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


def _named(said: list[dict], sent: list[dict]) -> tuple[list[dict], list[dict]]:
    """`said` with the tap that each message from the phone came with, and those of `sent` that are
    not in it (yet)."""
    out, rest = [], list(sent)
    for m in said:
        if m["from"] == "me":
            fits = (s for s in rest if s["text"] == m["text"] and (not m["at"] or _at(s) <= _at(m)))
            if one := next(fits, None):
                rest.remove(one)
                m = m | {"action": one["action"]}
        out.append(m)
    return out, rest


def _at(message: dict) -> datetime:
    return datetime.fromisoformat(message["at"])


def _own(folder: Path) -> bool:
    """A link in its place would have hubd write and remove files in another folder."""
    return folder.resolve() == folder


def _bytes(value: dict | list) -> bytes:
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
