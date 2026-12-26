"""Moves a chat of the app, a step or a chat of a terminal to another Claude account (1706).

`carry` makes the new chat; here is when it goes, and all that points to the old id. To Anis it is
the same chat. A move is kept in `moves.json` until it ended, so a hubd that starts in the middle of
one puts the files back and does it again. Those that are done stay: they say which chat is the
older half of another one.
"""

import asyncio
import logging
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import datetime, timedelta
from pathlib import Path

from hubd import bulk, session
from hubd.carry import Carrier, Found, NotMoved
from hubd.chats import Chat, Chats, Full
from hubd.daemon import STARTING, Hub, NotFound, _no_chat
from hubd.model import State
from hubd.states import InvalidTransition
from hubd.vault import StepEntry, move_chat

log = logging.getLogger(__name__)

EVERY = 2.0  # seconds between two looks at the moves that wait; the end of an answer is sooner
KEEP = timedelta(days=30)  # refused ones
MODELS = ("opus", "sonnet", "haiku")
MODEL, EFFORT = "sonnet", "medium"  # of a chat from a terminal whose file does not say it


class Moves:
    def __init__(self, hub: Hub, chats: Chats, files: Carrier) -> None:
        self.hub, self.chats, self.files = hub, chats, files
        self.path = hub.bulk_path.with_name("moves.json") if hub.bulk_path else None
        # Each: `id`, `chat` (its id before), `project` and `step` of a step's, `to`, `state`
        # (`waiting`, `moving`, `done` or `refused`), `reason`, `new` (its id after, None: it kept
        # it), `command` (goes on in a terminal; only of a chat from one), `at`, `ended`, `undo`
        # (what `carry` noted).
        self.all = hub.moves = bulk.load(self.path)
        self.wake = asyncio.Event()
        chats.answered, chats.move = self.wake.set, hub.move_of
        chats.full, chats.ran_out = hub.when_full, hub.ran_out

    async def ask(
        self,
        account: str,
        chat: str | None = None,
        project: str | None = None,
        step: str | None = None,
        move_id: str | None = None,
    ) -> dict:
        """Anis wants the chat, or the step's chat, in `account`. Returns the move: it is done a
        moment later, or right after the answer Claude writes now. InvalidTransition: why not."""
        if move_id and (known := self.all.get(move_id)):
            return known
        if account not in session.homes():
            raise InvalidTransition(f"there is no account {account}")
        if step is None and not self.chats.knows(chat) and (entry := self._step_of(chat)):
            project, step = entry.project, entry.step.step
        if step is not None:
            chat = self._step_ready(self.hub.entry(project, step)).step.runs[-1].session
        elif self.chats.knows(chat):
            project, chat = None, self.chats.get(chat).id
        if any(m["state"] == "moving" and m["chat"] == chat for m in self.all.values()):
            raise InvalidTransition("it is moving already")
        for m in [m for m in self.all.values() if m["state"] == "waiting" and m["chat"] == chat]:
            self._end(m, "refused", f"you chose {account} instead")
        move = {
            "id": move_id or uuid.uuid4().hex,
            "chat": chat,
            "project": project,
            "step": step,
            "to": account,
            "state": "waiting",
            "reason": None,
            "new": None,
            "command": None,
            "at": self._now(),
            "ended": None,
            "undo": None,
        }
        await self._can_go(move, now=False)
        self.all[move["id"]] = move
        if step is None and self.chats.knows(chat) and self.chats.get(chat).busy:
            move["reason"] = "Claude is answering: it moves right after that"
        self._changed(move)
        self.wake.set()
        return move

    async def loop(self, stop: asyncio.Event) -> None:
        self._recover()
        work = asyncio.create_task(self._work())
        await stop.wait()
        work.cancel()  # also in the middle of one: `carry` puts the files back
        await asyncio.gather(work, return_exceptions=True)

    async def _work(self) -> None:
        # shortcut: one after the other, some 10 seconds each. A task per move if that hurts.
        while True:
            self.wake.clear()
            for move in [m for m in self.all.values() if m["state"] == "waiting"]:
                await self.go(move)
            with suppress(TimeoutError):
                await asyncio.wait_for(self.wake.wait(), EVERY)

    async def go(self, move: dict) -> None:
        """Do it, or leave it waiting while Claude answers."""
        try:
            if move["step"] is not None:
                await self._step(move)
            elif self.chats.knows(move["chat"]):
                if (chat := self.chats.get(move["chat"])).busy:
                    return
                await self._chat(move, chat)
            else:
                await self._terminal(move)
            self._end(move, "done")
        except asyncio.CancelledError:  # hubd stops: the next one does it
            move.update(state="waiting", new=None, undo=None)
            self._save()
            raise
        except (NotMoved, InvalidTransition, NotFound, Full) as exc:
            self._end(move, "refused", str(exc))
        except Exception as exc:
            log.exception("move of %s", move["chat"])
            self._end(move, "refused", f"hubd failed: {exc!r}")

    async def _chat(self, move: dict, chat: Chat) -> None:
        async with self.chats.moving(chat):  # a message waits until it is over
            if chat.saved:
                await self._can_go(move, now=True)
                new = await self._carry(move, chat.cwd, chat.model)
            else:
                new = chat.id  # nothing was said: Claude has no file of it
            with self._undone(move):
                self.chats.moved(chat, new, move["to"])

    async def _step(self, move: dict) -> None:
        hub, old = self.hub, move["chat"]
        async with hub.lock:  # a start that goes on now has launched it by then
            entry = self._step_ready(hub.entry(move["project"], move["step"]))
            if entry.step.runs[-1].session != old:
                raise NotMoved("the step has a new chat since")
            hub.moving.add(old)  # it does not start meanwhile, and the lock is free
        try:
            await self._can_go(move, now=True)
            found = await asyncio.to_thread(self.files.find, old)
            if found and found.account == move["to"]:
                new = old  # the project had another account when it ran: only the step forgot
            else:
                folder = hub.run_dir(entry) or hub.vault
                new = await self._carry(move, folder, entry.step.runs[-1].model)
            async with hub.lock:
                with self._undone(move):
                    self._step_moved(hub.entry(move["project"], move["step"]), old, new, move["to"])
        finally:
            hub.moving.discard(old)

    def _step_moved(self, entry: StepEntry, old: str, new: str, account: str) -> None:
        runs = [
            r.model_copy(update={"session": new}) if r.session == old else r
            for r in entry.step.runs
        ]
        move_chat(entry.path, old, new, account)
        entry.step = entry.step.model_copy(update={"runs": runs, "account": account})
        self._follow(old, new)
        self.hub.emit({"type": "step", **self.hub.step_json(entry)})

    def _follow(self, old: str, new: str) -> None:
        """What hubd itself keeps of a step's chat. Nothing runs in it now."""
        for m in self.hub.messages.values():
            if m["session"] == old:
                m["session"] = new
        bulk.save(self.hub.messages_path, self.hub.messages)
        for known in (self.hub.asking, self.hub.working, self.hub.halted, self.hub.limited):
            known.discard(old)

    async def _terminal(self, move: dict) -> None:
        found = await asyncio.to_thread(self.files.find, move["chat"])
        if found is None:
            raise NotMoved("Claude has no file of this chat")
        await self._can_go(move, now=True)
        new = await self._carry(move, found.folder or self.hub.home, found.model)
        own = session.config_dir(move["to"])
        env = f"CLAUDE_CONFIG_DIR={own} " if own else ""
        move["command"] = f"{env}claude --resume {new}"
        with self._undone(move):
            self._adopt(move, new, found)

    def _adopt(self, move: dict, new: str, found: Found) -> None:
        """From here on it is a chat of the app: its window is closed, and Anis has to find it
        again. Where no chat of the app may run (his home folder), only `command` goes on."""
        try:
            folder, project = self.hub.chat_folder(str(found.folder))
        except (NotFound, InvalidTransition):
            return
        model = next((m for m in MODELS if m in (found.model or "")), MODEL)
        own = None if project else str(folder)
        chat = Chat(new, project, model, EFFORT, folder, folder=own, restored=True)
        chat.title = found.title or "Chat from a terminal"
        self.chats.adopt(chat, move["chat"], move["to"])

    async def _can_go(self, move: dict, now: bool) -> None:
        """InvalidTransition: why the chat cannot go there. `now`: right before it does, so the
        account is asked how much of it is used, and Claude is not in the chat any more."""
        hub, to = self.hub, move["to"]
        chat = self.chats.get(move["chat"]) if self.chats.knows(move["chat"]) else None
        if move["step"] is not None:
            entry = hub.entry(move["project"], move["step"])
            account, folder = hub.account(entry), hub.run_dir(entry) or hub.vault
        elif chat:
            account, folder = self.chats.account_of(chat), chat.cwd
            try:
                self.chats.check_folder(chat, to)
            except NotFound as exc:
                raise InvalidTransition(str(exc)) from None
        else:
            _uuid(move["chat"])
            found = await asyncio.to_thread(self.files.find, move["chat"])
            if found is None:
                raise NotFound(f"no chat {move['chat']}")
            account, folder = found.account, found.folder or hub.home
        if account == to:
            raise InvalidTransition(f"it is in {to} already")
        # A chat of the app that Claude is in now is hubd's own `claude`.
        ours = chat and not now and self.chats.live(chat.id)
        if not ours and await asyncio.to_thread(self.files.is_open, move["chat"]):
            raise InvalidTransition("it is open in a terminal: close it there first")
        if now:
            await hub.read_limits(to, now=True)
        if why := await asyncio.to_thread(hub.cannot_take, to, folder):
            raise InvalidTransition(why)

    async def _carry(self, move: dict, folder: Path, model: str | None) -> str:
        new = str(uuid.uuid4())
        move.update(state="moving", reason=None, new=new)

        def note(undo: dict) -> None:
            move["undo"] = undo
            self._save()  # before the first file changes

        self._changed(move)
        await self.files.carry(move["chat"], new, move["to"], folder, model, note)
        return new

    @contextmanager
    def _undone(self, move: dict) -> Iterator[None]:
        """The new chat goes again when the vault could not name it."""
        try:
            yield
        except BaseException:
            if move["undo"]:
                self.files.undo(move["undo"])
            raise

    def _step_of(self, chat: str | None) -> StepEntry | None:
        runs = ((e, e.step.runs[-1]) for e in self.hub.index.steps if e.step.runs)
        return next((e for e, last in runs if last.session == chat), None)

    def _step_ready(self, entry: StepEntry) -> StepEntry:
        """InvalidTransition: why the chat of the step cannot move now."""
        step = entry.step
        if why := _no_chat(step):
            raise InvalidTransition(f"step {step.step}: {why}")
        last = step.runs[-1]
        going = step.state == State.doing and not entry.run_gone
        if self.hub.runner.running(last.session) or (
            going and datetime.now() - last.started < STARTING
        ):
            where = "runs in a terminal: stop it" if going else "is open in a terminal: close it"
            raise InvalidTransition(f"step {step.step}: its chat {where} first")
        return entry

    def _recover(self) -> None:
        """hubd was killed in the middle of a move: finish it when the vault knows the new chat,
        else put the files back and do it again."""
        for move in [m for m in self.all.values() if m["state"] == "moving"]:
            old, new = move["chat"], move["new"]
            there = self.chats.knows(new) or self._step_of(new) is not None
            try:
                if move["undo"]:
                    self.files.undo(move["undo"], keep=there)
            except OSError as exc:
                log.exception("move of %s", old)
                self._end(move, "refused", f"hubd stopped in the middle, and then: {exc}")
                continue
            if there:
                self._follow(old, new)
                if self.chats.knows(new):
                    self.chats.take_files(old, new)
                self._end(move, "done")
            else:
                move.update(state="waiting", new=None, undo=None)
                self._save()

    def _end(self, move: dict, state: str, reason: str | None = None) -> None:
        move.update(state=state, reason=reason, ended=self._now(), undo=None)
        if state == "refused":
            move["new"] = None
        old = self.hub.now() - KEEP
        for k, m in list(self.all.items()):
            if m["state"] == "refused" and datetime.fromisoformat(m["ended"]) < old:
                del self.all[k]
        self._changed(move)

    def _changed(self, move: dict) -> None:
        self._save()
        if move["step"] is not None:
            with suppress(NotFound):
                entry = self.hub.entry(move["project"], move["step"])
                self.hub.emit({"type": "step", **self.hub.step_json(entry)})
        elif self.chats.knows(move["chat"]):
            chat = self.chats.get(move["chat"])
            self.hub.emit(
                {"type": "chat", "id": chat.id, "kind": "move", "move": self.hub.move_of(chat.id)}
            )

    def _save(self) -> None:
        bulk.save(self.path, self.all)

    def _now(self) -> str:
        return self.hub.now().isoformat(timespec="seconds")


def _uuid(chat: str) -> None:
    """It goes into a path."""
    try:
        good = str(uuid.UUID(chat)) == chat
    except (ValueError, AttributeError, TypeError):
        good = False
    if not good:
        raise NotFound(f"no chat {chat}")
