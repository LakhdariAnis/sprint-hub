"""`phone/inbox/`: what Anis tapped on the phone (docs/phone-format.md)."""

import hashlib
import hmac
import json
import logging
import re
import secrets
import shutil
import stat
import uuid
from collections.abc import Callable
from contextlib import suppress
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

from hubd import bulk, permits, pictures, screen, session
from hubd.chats import Chat, Chats, Full
from hubd.context import Context
from hubd.daemon import Hub, NotFound, gone
from hubd.messages import LONGEST
from hubd.model import DayProject, State, one_line
from hubd.moves import Moves
from hubd.states import InvalidTransition
from hubd.vault import StepEntry, _write_atomic, synced

log = logging.getLogger(__name__)

KEY = Path("~/.config/sprint-hub/phone.key").expanduser()
LETTERS = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # no I, L, O, U
VERSION = 1
ID = r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}"
MAX_BYTES = 32 * 1024
MAX_AGE = timedelta(days=7)
SCREEN = timedelta(minutes=5)  # the screen share: the most powerful thing a tap can ask for
FRESH = timedelta(minutes=30)  # a start, a stop, something new: never done hours later
KEEP = timedelta(days=30)  # ids: longer than `MAX_AGE`, Syncthing can bring a file back
LOOKS = timedelta(minutes=2)  # a page that said it is open longer ago may be closed
AHEAD = timedelta(hours=1)  # the phone's clock can be a bit off
MAX_PICTURE = 3 * 1024 * 1024
COMING = "its pictures are not on the laptop yet"
NEVER_CAME = "its pictures did not reach the laptop within 30 minutes: send it again"

# What a new chat gets when Anis did not choose: the same as on the PC's New chat page.
MODEL, EFFORT = "sonnet", "medium"

# Added to what the first chat of a new project is told: the rest says that its files are missing.
NEW_HERE = (
    "Anis made this project just now, on his phone. The folder is empty: a git repo with no commit "
    "yet and no remote. His first message says what it should be. Ask him what you need to know "
    "before you write the first files. Do not make a GitHub repository and do not push."
)

Sha256 = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]


class Dropped(Exception):
    """hubd cannot know that the file came from Anis: it goes, with no ack."""


class Refused(Exception):
    """It came from Anis, but it cannot be done; the text says why."""


class Tap(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: int
    id: str
    made_at: AwareDatetime
    action: str


class StepTap(Tap):
    project: str
    step: str
    done_at: AwareDatetime | None  # of the result Anis was looking at


class Checked(StepTap):
    action: Literal["checked"]


class CheckedSteps(Tap):
    action: Literal["checked_steps"]
    project: str
    steps: dict[str, AwareDatetime | None]


class Changes(StepTap):
    action: Literal["changes"]
    comment: str


class ApproveStep(StepTap):
    action: Literal["approve_step"]


class ApproveSprint(Tap):
    action: Literal["approve_sprint"]
    project: str
    sprint: int
    steps: dict[str, AwareDatetime | None]


class Answer(Tap):
    action: Literal["answer"]
    project: str
    step: str
    question: str
    answer: str


class TickDeadline(Tap):
    action: Literal["deadline"]
    date: date
    text: str


class PlanLane(Tap):
    action: Literal["plan"]
    date: date
    project: str
    mode: Literal["with-me", "alone"]
    goal: str | None  # None: out of the day

    def lane(self) -> DayProject | None:
        if self.goal is None:
            return None
        return DayProject(project=self.project, mode=self.mode, goal=self.goal)


class Picture(BaseModel):
    """A file of its own in `phone/pictures/`: `name` is never a path."""

    model_config = ConfigDict(extra="forbid", strict=True)

    name: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}\.(jpg|png|webp)$")]
    size: Annotated[int, Field(ge=1, le=MAX_PICTURE)]
    sha256: Sha256


Pictures = Annotated[list[Picture], Field(max_length=4)]


class Message(Tap):
    action: Literal["message"]
    project: str
    step: str
    text: str
    pictures: Pictures = []  # the app of 0.9.0 does not send it


class SetProfile(Tap):
    action: Literal["profile"]
    choice: Literal["auto", "away", "laptop"]


class StartStep(Tap):
    """Also makes a stopped step go on. No model: the step file decides."""

    action: Literal["start_step"]
    project: str
    step: str


class StartBulk(Tap):
    action: Literal["start_bulk"]
    project: str
    sprint: int
    steps: Annotated[list[str], Field(min_length=1)]

    @model_validator(mode="after")
    def _once_each(self) -> "StartBulk":
        if len(set(self.steps)) != len(self.steps):
            raise ValueError("a step is named twice")
        return self


class StopStep(Tap):
    action: Literal["stop_step"]
    project: str
    step: str


class StopBulk(Tap):
    action: Literal["stop_bulk"]
    project: str
    sprint: int
    running: Literal["finish", "stop"]  # what the step that runs now does


class StopChat(Tap):
    action: Literal["stop_chat"]
    chat: str


class ChatModel(Tap):
    """The model of a chat without a step, from its next message on."""

    action: Literal["chat_model"]
    chat: str
    model: Literal["opus", "sonnet", "haiku"]
    effort: Literal["low", "medium", "high", "xhigh", "max"]


class MoveChat(Tap):
    """A chat without a step, or the chat of a step, goes on in another Claude account (1706)."""

    action: Literal["move_chat"]
    chat: str | None = None
    project: str | None = None
    step: str | None = None
    account: str

    @model_validator(mode="after")
    def _one_chat(self) -> "MoveChat":
        step = self.project is not None and self.step is not None
        if step == (self.chat is not None) or (self.project is None) != (self.step is None):
            raise ValueError("`move_chat` names a chat or a step, one of the two")
        return self


class ProjectAccount(Tap):
    """The Claude account of a project's runs and chats (1709)."""

    action: Literal["project_account"]
    project: str
    account: str


class Written(Tap):
    """What Anis wrote in a message field, with its pictures."""

    text: Annotated[str, StringConstraints(max_length=LONGEST)]
    pictures: Pictures

    @model_validator(mode="after")
    def _something(self) -> "Written":
        if not (self.text.strip() or self.pictures):
            raise ValueError("write something first")
        return self


class ChatMessage(Written):
    action: Literal["chat_message"]
    chat: str


class NewChat(Written):
    action: Literal["new_chat"]
    project: str | None
    place: str | None  # a general folder's name, hubd knows its path
    folder: str | None = None  # or any folder of the PC, `~/…` (1611c)
    model: Literal["opus", "sonnet", "haiku"] | None  # None: `MODEL`, and `EFFORT`
    effort: Literal["low", "medium", "high", "xhigh", "max"] | None
    account: str | None = None  # None: that of its project, `claude` without one (1709)

    @model_validator(mode="after")
    def _one_place(self) -> "NewChat":
        if sum(x is not None for x in (self.project, self.place, self.folder)) != 1:
            raise ValueError("a new chat has a project, a place or a folder, one of the three")
        return self


class NewProject(Written):
    action: Literal["new_project"]
    # One name, not a path: nothing hidden, no `/`, no line break.
    name: Annotated[str, StringConstraints(max_length=60, pattern=r"^[^\s./\\\pC][^/\\\pC]*$")]
    kind: Literal["personal", "work"]


class Permission(Tap):
    """Anis's answer to the permission card `request` of `chat`, which he saw as `hash`."""

    action: Literal["permission"]
    chat: str
    request: str
    hash: Sha256
    answer: Literal["allow", "chat", "deny"]  # chat: allow for this chat


class ScreenOn(Tap):
    """Share the PC's screen: to try what the report of a step names, for an app, or all of it."""

    action: Literal["screen_on"]
    project: str | None = None
    step: str | None = None
    show: screen.Show | None = None
    app: str | None = None  # an id of `apps` in state.json, or of `apps.ALWAYS`

    @model_validator(mode="after")
    def _one_thing(self) -> "ScreenOn":
        step = None not in (self.project, self.step, self.show)
        alone = self.project is None and self.step is None
        app = alone and self.app is not None and self.show in (None, "apart")
        whole = alone and self.show == "whole"
        if not (app if self.app is not None else step or whole):
            raise ValueError(
                "`screen_on` names a step, an app or the whole screen, one of the three"
            )
        return self


class ScreenOff(Tap):
    """Never too old: off is the safe side."""

    action: Literal["screen_off"]


class UsageOpen(Tap):
    """The usage page is open: it gets new numbers for `LOOKS` more. Changes nothing, so no ack."""

    action: Literal["usage_open"]


# Done later than the tap: the ack says `waiting` until then (`Inbox._follow`).
LATER = Message | MoveChat
# Done soon or not at all: the laptop may have slept since.
SOON = (
    StartStep | StartBulk | StopStep | StopBulk | StopChat | NewChat | NewProject | ProjectAccount
)
ACTIONS: dict[str, type[Tap]] = {
    "checked": Checked,
    "checked_steps": CheckedSteps,
    "changes": Changes,
    "approve_step": ApproveStep,
    "approve_sprint": ApproveSprint,
    "answer": Answer,
    "deadline": TickDeadline,
    "plan": PlanLane,
    "message": Message,
    "profile": SetProfile,
    "start_step": StartStep,
    "start_bulk": StartBulk,
    "stop_step": StopStep,
    "stop_bulk": StopBulk,
    "stop_chat": StopChat,
    "chat_message": ChatMessage,
    "new_chat": NewChat,
    "chat_model": ChatModel,
    "move_chat": MoveChat,
    "project_account": ProjectAccount,
    "new_project": NewProject,
    "permission": Permission,
    "usage_open": UsageOpen,
    "screen_on": ScreenOn,
    "screen_off": ScreenOff,
}


def pair(path: Path = KEY) -> str:
    """Make a new key, only Anis can read the file; returns the code to type on the phone."""
    key = "".join(secrets.choice(LETTERS) for _ in range(20))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)  # else the new file takes over the old one's mode
    _write_atomic(path, f"{key}\n".encode())
    return "-".join(re.findall("....", key))


def load_key(path: Path | None) -> str | None:
    """Read each time: `hubd phone pair` works while hubd runs. None: not paired."""
    try:
        key = path.read_text().strip() if path else ""
    except (OSError, ValueError):
        return None
    return key if re.fullmatch(f"[{LETTERS}]{{20}}", key) else None


def sign(key: str, text: str) -> str:
    return hmac.new(key.encode(), text.encode(), hashlib.sha256).hexdigest()


def key_check(key: str | None) -> str | None:
    return sign(key, "key")[:8] if key else None


def signed(path: Path, key: str | None) -> tuple[str, str]:
    """The id and the payload of an inbox file that Anis's phone signed; `Dropped` if it did not."""
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        raise Dropped("not a normal file")
    if info.st_size > MAX_BYTES:
        raise Dropped("over 32 KB")
    if key is None:
        raise Dropped("no phone is paired")
    try:
        file = json.loads(path.read_bytes())
        payload, sig = file["payload"], file["sig"]
        good = len(file) == 2 and hmac.compare_digest(sign(key, payload), sig)
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        raise Dropped("not a signed tap") from None
    if not good:
        raise Dropped("a wrong signature")
    try:
        tap_id = json.loads(payload)["id"]
        known = re.fullmatch(ID, tap_id)
    except (ValueError, TypeError, KeyError, RecursionError):
        known = None
    if not known:  # signed, but there is no id to answer to
        raise Dropped("no usable id")
    return tap_id, payload


def parse(name: str, payload: str) -> Tap:
    """The tap in a signed payload of the file `<name>.json`; `Refused` if hubd cannot read it."""
    raw = json.loads(payload)
    version, action = raw.get("version"), raw.get("action")
    if type(version) is int and version > VERSION:
        raise Refused("the app is newer than hubd: update hubd")
    if type(version) is not int or version != VERSION:
        raise Refused("hubd does not know this version of the format")
    if raw["id"] != name:
        raise Refused("the file's name is not its id")
    if not isinstance(action, str) or action not in ACTIONS:
        raise Refused(f"hubd does not know the action {action!r}")
    try:
        return ACTIONS[action].model_validate_json(payload)
    except ValidationError as exc:
        error = exc.errors()[0]
        if not error["loc"]:  # a rule over several fields says it itself
            raise Refused(str(error["ctx"]["error"])) from None
        field = ".".join(map(str, error["loc"]))
        what = {"missing": "is missing", "extra_forbidden": "is not known"}
        raise Refused(f"`{field}` {what.get(error['type'], 'has a wrong value')}") from None


def chat_id(tap_id: str) -> str:
    """The id of the chat that this `new_chat` tap opens: always the same, so never two chats."""
    return str(uuid.UUID(bytes=hashlib.sha256(tap_id.encode()).digest()[:16], version=4))


def in_time(tap: Tap, now: datetime) -> None:
    if now - tap.made_at > MAX_AGE:
        raise Refused("older than 7 days")
    if isinstance(tap, SOON) and now - tap.made_at > FRESH:
        raise Refused("older than 30 minutes, the laptop saw it too late: tap again")
    if isinstance(tap, ScreenOn) and abs(now - tap.made_at) > SCREEN:
        raise Refused("not made in the last 5 minutes, by the clock of the laptop: tap again")
    if tap.made_at - now > AHEAD:
        raise Refused("made in the future: look at the clock of the phone")


class Inbox:
    """Does each tap once. `path`: where the ids done are kept (None, demo and tests: memory)."""

    def __init__(
        self,
        hub: Hub,
        path: Path | None,
        shown: Callable[[StepEntry], str | None],
        chats: Chats | None = None,
        looks: Callable[[], None] = lambda: None,
        screen: screen.Screen | None = None,
        moves: Moves | None = None,
    ):
        """`shown`: a step's `done_at` as `state.json` has it. `chats`: those without a step.
        `looks`: called when the phone says that its usage page is open.
        `screen`: the share of the PC's screen; None: it cannot be shared.
        `moves`: takes a chat to another Claude account; None: none can."""
        self.hub, self.path, self.shown, self.chats = hub, path, shown, chats
        self.looks, self.screen, self.moves = looks, screen, moves
        self.key = ""  # of the phone whose taps are read now
        self.folder = hub.vault / "phone" / "inbox"
        self.pictures = hub.vault / "phone" / "pictures"
        # id -> its ack; `result` None: begun, and hubd stopped before it knew how it ended. A plan
        # that is done has its `lane` too, and what was written in a chat without a step its `said`.
        # One that waits for its pictures has its `payload`: hubd does not need its file any more.
        self.done: dict[str, dict] | None = None

    def acks(self) -> dict[str, dict]:
        self._follow()
        since = self._now() - MAX_AGE
        return {
            k: {"result": a["result"], "reason": a["reason"], "at": a["at"]}
            for k, a in (self.done or {}).items()
            if a["result"] and _at(a) >= since
        }

    def said(self) -> dict[str, list[dict]]:
        """What Anis wrote from the phone in each chat without a step, as messages of its file."""
        out: dict[str, list[dict]] = {}
        for tap_id, ack in sorted((self.done or {}).items()):
            if said := ack.get("said"):
                message = {"from": "me", "at": said["at"], "text": said["text"], "action": tap_id}
                message["pictures"] = said.get("pictures", 0)
                out.setdefault(self._now_of(said["chat"]), []).append(message)
        return out

    def opened(self) -> dict[str, str]:
        """Chat -> the `new_chat` tap that opened it."""
        chats = {k: a["said"]["chat"] for k, a in (self.done or {}).items() if a.get("said")}
        return {
            self._now_of(chat): tap_id for tap_id, chat in chats.items() if chat == chat_id(tap_id)
        }

    def _now_of(self, chat: str) -> str:
        """Its id now: a move to another account gave it a new one."""
        return self.chats.get(chat).id if self.chats and self.chats.knows(chat) else chat

    def waiting(self) -> dict[str, str]:
        """The taps whose pictures are not all there, id -> payload, in the order he made them."""
        return {k: a["payload"] for k, a in sorted((self.done or {}).items()) if "payload" in a}

    async def read(self, key: str | None) -> list[Path]:
        """Act on every file, in the order of the taps. Returns those to remove once their ack is
        in `state.json`."""
        self.key = key or ""
        if self.done is None:  # a broken file raises: better no tap than one done twice
            known = self.path is not None and self.path.is_file()
            self.done = json.loads(self.path.read_text()) if known else {}
        acked = []
        for tap_id, payload in self.waiting().items():
            await self._once(tap_id, tap_id, payload)
            if tap_id not in self.waiting():  # its file went long ago, but its ack is new
                acked.append(self.folder / f"{tap_id}.json")
        # A link in place of the folder would have hubd empty another one.
        if not self.folder.is_dir() or self.folder.resolve() != self.folder:
            return acked
        for path in sorted(self.folder.glob("*.json")):
            if path.name.startswith(".") or not synced(path):
                continue
            try:
                tap_id, payload = signed(path, key)
            except Dropped as exc:
                log.warning("phone: %r dropped: %s", path.name, exc)
                remove(path)
                continue
            except OSError as exc:  # gone again, or not readable: the others go on
                log.warning("phone: %r not read: %s", path.name, exc)
                continue
            if self._page_open(path.stem, payload):
                remove(path)
                continue
            await self._once(tap_id, path.stem, payload)
            acked.append(path)
        return acked

    def _page_open(self, name: str, payload: str) -> bool:
        """Is it a `usage_open`? One comes every minute: an ack for each would write `state.json`
        again, and doing one twice does nothing."""
        try:
            tap = parse(name, payload)
        except Refused:  # `_once` says so
            return False
        if isinstance(tap, UsageOpen) and -AHEAD <= self._now() - tap.made_at < LOOKS:
            self.looks()
        return isinstance(tap, UsageOpen)

    async def _once(self, tap_id: str, name: str, payload: str) -> None:
        known = self.done.get(tap_id)
        if known and known["result"] and "payload" not in known:
            return
        begun = known if known and not known["result"] else None
        tap = None
        try:
            tap = parse(name, payload)
            if not (begun and self._happened(tap)):
                if begun and (repo := begun.get("repo")):
                    raise Refused(self._halfway(tap, Path(repo), "hubd stopped in the middle"))
                found = self._pictures(tap, known)
                in_time(tap, self._now())
                self._as_shown(tap)
                if found is None:
                    if known is None:
                        self._keep(tap_id, "waiting", COMING, payload=payload)
                    return
                self._keep(tap_id, None)
                await self._act(tap, found)
            result, why = "waiting" if isinstance(tap, LATER) else "done", None
        except (Refused, InvalidTransition, NotFound, Full, pictures.Bad) as exc:
            result, why = "refused", str(exc)
        except Exception as exc:  # one tap never stops the others
            log.exception("phone: %s failed", tap_id)
            # A chat can be saved and its message still not sent: then he writes it again.
            sure = tap is not None and not isinstance(tap, Written)
            happened = sure and self._happened(tap)
            there = "waiting" if isinstance(tap, LATER) else "done"
            result, why = (there, None) if happened else ("refused", f"hubd failed: {exc!r}")
        more = {}
        if result == "done" and isinstance(tap, PlanLane):
            more = {"lane": _lane(tap)}
        elif result == "done" and isinstance(tap, Written):
            at = self.done[tap_id]["at"]  # before it was sent: Claude's own file has it later
            more = {"said": {"chat": _chat_of(tap), "at": at, "text": tap.text.strip()}}
            more["said"]["pictures"] = len(tap.pictures)
        self._keep(tap_id, result, why, **more)
        level = logging.WARNING if why else logging.INFO
        log.log(level, "phone: %s %s %s", tap_id, result, why or tap.action)
        if self.pictures.resolve() == self.pictures:  # else hubd would empty another folder
            for picture in getattr(tap, "pictures", []):  # it has its own copy, or wants none
                remove(self.pictures / picture.name)

    def _pictures(self, tap: Tap, known: dict | None) -> list[bytes] | None:
        """The pictures of the tap; None: Syncthing did not bring them all yet."""
        wanted = getattr(tap, "pictures", [])
        if wanted and self.pictures.resolve() != self.pictures:
            raise Refused("phone/pictures is a link on the laptop")
        found = [pictures.read(self.pictures / p.name, p.size, p.sha256) for p in wanted]
        if None not in found:
            return found
        if known and self._now() - (tap.made_at if isinstance(tap, SOON) else _at(known)) > FRESH:
            raise Refused(NEVER_CAME)
        return None

    def tidy(self) -> None:
        """Old pictures, and those nobody signed for, go."""
        named = {
            p.name
            for tap_id, payload in self.waiting().items()
            for p in getattr(parse(tap_id, payload), "pictures", [])
        }
        now = self._now()
        for path in pictures.unsigned(self.pictures, named, now):
            log.warning("phone: %r removed: no tap names this picture", path.name)
            remove(path)
        for path in pictures.old(self.hub.pictures, now):
            remove(path)
            with suppress(OSError):  # not empty
                path.parent.rmdir()

    def _stopped(self, stop: StopStep | StopBulk | StopChat) -> None:
        """What he wrote before the stop, and waits for its pictures, would start Claude again."""
        if isinstance(stop, StopBulk):
            sprint = stop.project, stop.sprint
            now = stop.running == "stop"
            steps = [
                e.step.step for e in self.hub.index.steps if (e.project, e.step.sprint) == sprint
            ]
        for tap_id, payload in self.waiting().items():
            match stop, parse(tap_id, payload):
                case StopChat(), ChatMessage() as tap:
                    hit = self._now_of(tap.chat) == self._now_of(stop.chat)
                case StopStep(), Message() as tap:
                    hit = (tap.project, tap.step) == (stop.project, stop.step)
                case StopBulk(), Message() as tap:
                    hit = now and tap.project == stop.project and tap.step in steps
                case _:
                    hit = False
            if hit and tap_id < stop.id:
                self._keep(tap_id, "refused", "you stopped Claude before its pictures came")

    async def _act(self, tap: Tap, found: list[bytes]) -> None:
        """The hub's own methods, as the web app calls them: same rules, same refusals. `found`: its
        pictures."""
        match tap:
            case Checked():
                await self.hub.checked(tap.project, tap.step)
            case CheckedSteps():
                await self.hub.checked_steps(tap.project, tap.steps)
            case Changes():
                await self.hub.request_changes(tap.project, tap.step, tap.comment)
            case ApproveStep():
                await self.hub.approve(tap.project, tap.step)
            case ApproveSprint():
                await self.hub.approve_sprint(tap.project, tap.sprint, write=True)
            case Answer():
                await self.hub.answer_question(tap.project, tap.step, tap.question, tap.answer)
            case TickDeadline():
                await self.hub.tick_deadline(tap.date, tap.text)
            case PlanLane():
                # Syncthing can bring the newer of two first: the older one is over then.
                lane = _lane(tap)
                if not any(k > tap.id and a.get("lane") == lane for k, a in self.done.items()):
                    await self.hub.plan_lane(tap.date, tap.project, tap.lane())
            case Message():  # only kept: Claude gets it later, `_follow` says when
                written = tap.made_at.astimezone().replace(tzinfo=None)
                kept = self._keep_pictures(f"{tap.project}/{tap.step}", tap, found)
                await self.hub.message(tap.project, tap.step, tap.text, tap.id, written, kept)
            case SetProfile():
                self.hub.choose(tap.choice, tap.made_at)
            # shortcut: a start whose folder needs its setup first holds the other taps and
            # `state.json` up to 10 minutes. A task per start if that hurts.
            case StartStep():
                await self.hub.start(tap.project, tap.step)
            case StartBulk():
                await self.hub.bulk(tap.project, sprint=tap.sprint, steps=tap.steps)
            case StopStep():
                await self.hub.stop(tap.project, tap.step)
                self._stopped(tap)
            case StopBulk():
                await self.hub.bulk_stop(tap.project, tap.sprint, now=tap.running == "stop")
                self._stopped(tap)
            case ProjectAccount():
                await self.hub.set_account(tap.project, tap.account)
            case NewChat():
                if tap.account and (why := session.unknown(tap.account)):
                    raise Refused(why)
                folder, project, own = self._where(tap)
                context = await self.hub.context(project, None, None) if project else None
                how = (tap.place, tap.model, tap.effort, own, tap.account)
                await self._open(tap, found, folder, context, project, *how)
            case NewProject():
                await self._new_project(tap, found)
            case ChatMessage():
                await self._say(self._chat(tap.chat), tap, found)
            case ChatModel():  # refused while Claude answers: a restart would cut it
                await self.chats.update(self._chat(tap.chat).id, tap.model, tap.effort)
            case MoveChat():  # only asked for: `_follow` says how it ended
                if self.moves is None:
                    raise Refused("this hubd cannot move a chat")
                if tap.chat is not None:
                    self._chat(tap.chat)
                await self.moves.ask(tap.account, tap.chat, tap.project, tap.step, tap.id)
            case StopChat():
                chat = self._chat(tap.chat)
                if not self.chats.live(chat.id):
                    raise Refused("Claude does not run in this chat")
                await self.chats.stop(chat.id)
                self._stopped(tap)
            case ScreenOn():
                if self.screen is None:
                    raise Refused("this hubd cannot share the screen")
                if tap.app is not None:
                    await self.screen.open(tap.app, self.key)
                elif tap.step is not None:
                    await self.screen.turn_on(tap.project, tap.step, tap.show, self.key)
                else:
                    await self.screen.whole(self.key)
            case ScreenOff():
                if self.screen:
                    await self.screen.turn_off("a tap on the phone")
            case Permission():  # `_as_shown` compared its hash just now
                if self.chats and self.chats.knows(tap.chat):
                    self.chats.answer(tap.chat, tap.request, tap.answer)
                else:
                    await self.hub.answer_permission(tap.chat, tap.request, tap.answer)

    def _where(self, tap: NewChat) -> tuple[Path, str | None, str | None]:
        """Where a new chat runs, its project, and the folder it keeps when it has none."""
        if tap.folder is None:
            return self.hub.new_chat_dir(tap.project, tap.place), tap.project, None
        folder, project = self.hub.chat_folder(tap.folder)
        if project:  # the folder is its repo: the rules of its chats
            return self.hub.new_chat_dir(project, None), project, None
        if self.hub.of_internship(folder):
            raise Refused("the chats of the internship folder stay on the laptop")
        return folder, None, str(folder)

    async def _open(
        self,
        tap: NewChat | NewProject,
        found: list[bytes],
        folder: Path,
        context: Context | None,
        project: str | None,
        place: str | None = None,
        model: str | None = None,
        effort: str | None = None,
        own: str | None = None,
        account: str | None = None,
    ) -> None:
        """A new chat with the text of the tap as its first message."""
        model, effort, new = model or MODEL, effort or EFFORT, chat_id(tap.id)
        chat = await self.chats.open(
            project,
            folder,
            model,
            effort,
            context,
            place=place,
            chat_id=new,
            folder=own,
            account=account,
        )
        await self._say(chat, tap, found)

    async def _new_project(self, tap: NewProject, found: list[bytes]) -> None:
        name = one_line(tap.name)
        repo = self.hub.new_project_dir(name, tap.kind)
        self._keep(tap.id, None, repo=str(repo))  # from here on the folder is of this tap
        try:
            await self.hub.new_project(name, repo)
            context = await self.hub.context(repo.name, None, None)
            context.text += f"\n{NEW_HERE}\n"
            await self._open(tap, found, repo, context, repo.name)
        except Exception as exc:
            log.exception("phone: %s: the project was not finished", tap.id)
            raise Refused(self._halfway(tap, repo, str(exc) or repr(exc))) from exc

    def _halfway(self, tap: NewProject, repo: Path, why: str) -> str:
        """What is there of a project that was not finished. hubd never removes any of it."""
        chat = self.chats.chats.get(chat_id(tap.id))
        project = repo.name in self.hub.index.projects
        parts = {
            f"the folder {self.hub.tilde(repo)}": repo.is_dir(),
            "its git": (repo / ".git").exists(),
            "the project in Sprint Hub": project,
            "the chat": bool(chat and chat.saved),
        }
        there = ", ".join(p for p, made in parts.items() if made) or "nothing"
        missing = ", ".join(p for p, made in parts.items() if not made)
        more = f" Not made: {missing}." if missing else ""
        go_on = " Write to Claude on the project's page." if project else ""
        return f"{why.rstrip('.')}. Made: {there}.{more}{go_on}"

    async def _say(self, chat: Chat, tap: Written, found: list[bytes]) -> None:
        kept = self._keep_pictures(chat.id, tap, found)
        await self.chats.send(chat.id, tap.text, shown=False, images=kept)
        if not self.chats.live(chat.id):
            raise Refused("Claude did not start: the chat on the laptop says why")

    def _keep_pictures(self, chat: str, tap: Tap, found: list[bytes]) -> list[str]:
        return [str(p) for p in pictures.keep(self.hub.pictures, chat, tap.id, found)]

    def _chat(self, chat: str) -> Chat:
        """A chat the phone may write to: not one of the internship project."""
        found = self.chats.get(chat)
        if found.project:
            self.hub.new_chat_dir(found.project, None)
        if not found.cwd.is_dir():
            raise Refused("the folder of this chat is not on the laptop any more")
        return found

    def _follow(self) -> None:
        """The acks of messages say `waiting` until Claude got them, or cannot any more."""
        for tap_id, ack in list((self.done or {}).items()):
            if ack["result"] != "waiting" or "payload" in ack:  # waits for its pictures, not Claude
                continue
            if move := self.hub.moves.get(tap_id):
                result = move["state"] if move["ended"] else "waiting"
                if (result, move["reason"]) != (ack["result"], ack["reason"]):
                    self._keep(tap_id, result, move["reason"])
                continue
            message = self.hub.messages.get(tap_id)
            if message is None:
                self._keep(tap_id, "refused", "hubd lost this message: send it again")
            elif result := {"got": "done", "refused": "refused"}.get(message["state"]):
                self._keep(tap_id, result, message["reason"])
            elif message["reason"] != ack["reason"]:
                self._keep(tap_id, "waiting", message["reason"])

    def _asked(self, tap: Permission) -> str | None:
        """The exact call Claude waits with, in a chat without a step or in a step's."""
        if self.chats and self.chats.knows(tap.chat):
            return self.chats.asked(tap.chat, tap.request)
        asked = self.hub.permits.waiting(tap.chat).get(tap.request)
        return asked.call if asked else None

    def _as_shown(self, tap: Tap) -> None:
        """Refuse a tap on something Anis has not seen: the step ran again since, or Claude does not
        ask this (any more)."""
        if isinstance(tap, Permission):
            call = self._asked(tap)
            if call is None:
                raise Refused(permits.OVER)
            if permits.call_hash(call) != tap.hash:  # another app can write what the phone shows
                raise Refused(
                    "Claude asks something else than the phone showed: answer it on the laptop"
                )
            if permits.too_long(call):  # the phone did not get it
                raise Refused("too long for the phone: answer it on the laptop")
        if isinstance(tap, StepTap):
            entry = self.hub.entry(tap.project, tap.step)
            # Not `done`: the hub refuses it, and says what it is now.
            if entry.step.state == State.done and self._done_at(entry) != tap.done_at:
                raise Refused(f"step {tap.step} ran again since: look at its new result first")
        if isinstance(tap, CheckedSteps):
            if not tap.steps:
                raise Refused("no step is named")
            entries = {s: self.hub.entry(tap.project, s) for s in tap.steps}
            if new := sorted(
                s
                for s, e in entries.items()
                if e.step.state != State.done or self._done_at(e) != tap.steps[s]
            ):
                raise Refused(
                    f"{', '.join(new)} changed since, nothing is checked: look at it first"
                )
        if isinstance(tap, ApproveSprint):
            now = {
                e.step.step: self._done_at(e)
                for e in self.hub.index.steps
                if (e.project, e.step.sprint) == (tap.project, tap.sprint)
                and e.step.state != State.approved
            }
            missing = object()
            if new := sorted(
                s for s in now | tap.steps if now.get(s, missing) != tap.steps.get(s, missing)
            ):
                raise Refused(f"sprint {tap.sprint} changed since: look at {', '.join(new)} first")

    def _happened(self, tap: Tap) -> bool:
        """hubd stopped after the tap was begun: is what it asks for there?"""
        if isinstance(tap, Message):
            return tap.id in self.hub.messages
        if isinstance(tap, MoveChat):
            return tap.id in self.hub.moves
        if isinstance(tap, Permission):
            return False  # a question that was answered does not wait any more
        if isinstance(tap, ScreenOn | ScreenOff):
            return False  # it went off with hubd; doing it again changes nothing
        if isinstance(tap, StopChat):
            return bool(self.chats) and not self.chats.live(self._now_of(tap.chat))
        if isinstance(tap, Written):  # a `Message` is not one
            # hubd saves the chat with this moment, and sends the message right after it.
            known = self.chats and self.chats.knows(_chat_of(tap))
            chat = self.chats.get(_chat_of(tap)) if known else None
            begun = _at(self.done[tap.id])
            return bool(chat and chat.saved) and chat.stamp.astimezone() >= begun
        if isinstance(tap, ProjectAccount):
            settings = self.hub.index.projects.get(tap.project)
            return bool(settings) and settings.account == tap.account
        if isinstance(tap, SetProfile):
            return False  # doing it again changes nothing, and a later choice stands
        if isinstance(tap, TickDeadline):
            wanted = (tap.date, tap.text, True)
            return any((d.date, d.text, d.done) == wanted for d in self.hub.index.deadlines)
        if isinstance(tap, PlanLane):
            plan = self.hub.index.days.get(tap.date)
            lanes = [x for x in plan.projects if x.project == tap.project] if plan else []
            return lanes == ([lane] if (lane := tap.lane()) else [])
        if isinstance(tap, StartBulk):
            runs = [r for r in self.hub.last_bulks(tap.project) if r["sprint"] == tap.sprint]
            return any(r["state"] != "stopped" and {*tap.steps} <= {*r["steps"]} for r in runs)
        if isinstance(tap, StopBulk):
            return not self.hub.bulk_going(tap.project, tap.sprint, tap.running == "stop")
        try:
            if isinstance(tap, ApproveSprint):
                steps = [self.hub.entry(tap.project, s).step for s in tap.steps]
                return bool(steps) and all(s.state == State.approved for s in steps)
            if isinstance(tap, CheckedSteps):
                entries = {s: self.hub.entry(tap.project, s) for s in tap.steps}
                return bool(entries) and all(
                    e.step.checked is not None and self._done_at(e) == tap.steps[s]
                    for s, e in entries.items()
                )
            entry = self.hub.entry(tap.project, tap.step)
        except NotFound:
            return False
        step = entry.step
        match tap:
            case Answer():
                given = one_line(tap.answer)
                return any(
                    q.answered and f"{q.text} → {q.answer}" == f"{tap.question} → {given}"
                    for q in entry.questions
                )
            case Checked():
                return step.checked is not None and self._done_at(entry) == tap.done_at
            case Changes():
                asked = step.review is not None and step.review.comment == one_line(tap.comment)
                return asked and step.state in (State.changes, State.doing)
            case StartStep():
                return step.state not in (State.todo, State.changes) and not gone(entry)
            case StopStep():
                return step.state != State.doing or entry.run_gone
            case _:
                return step.state == State.approved

    def _done_at(self, entry: StepEntry) -> datetime | None:
        at = self.shown(entry)
        return datetime.fromisoformat(at) if at else None

    def _now(self) -> datetime:
        return self.hub.now().astimezone()

    def _keep(
        self, tap_id: str, result: str | None, reason: str | None = None, **more: object
    ) -> None:
        now = self._now()
        if result is None and "payload" in (known := self.done.get(tap_id, {})):
            more = {"payload": known["payload"], **more}  # its file is gone: `read` begins again
        ack = {"result": result, "reason": reason, "at": now.isoformat(timespec="seconds")}
        self.done[tap_id] = ack | more
        for old in [k for k, a in self.done.items() if now - _at(a) > KEEP]:
            del self.done[old]
        bulk.save(self.path, self.done)


def _lane(tap: PlanLane) -> str:
    return f"{tap.date}/{tap.project}"


def _chat_of(tap: Written) -> str:
    return tap.chat if isinstance(tap, ChatMessage) else chat_id(tap.id)


def _at(ack: dict) -> datetime:
    return datetime.fromisoformat(ack["at"])


def remove(path: Path) -> None:
    try:
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    except OSError as exc:
        log.warning("phone: %r not removed: %s", path.name, exc)


def main() -> int:
    code = pair()
    print(f"Type this code in the app on the phone:\n\n    {code}\n")
    print("A phone paired before has to be paired again. The app needs `phone = true` in hub.toml.")
    return 0
