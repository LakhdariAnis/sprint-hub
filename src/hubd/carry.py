"""One of Claude's chats made to go on in another account, as Anis's own `claude-move` does it: a
copy of its session file in the other account's folder, `claude --resume … --fork-session` with a
short message, and the copy is gone again. The old account keeps the old chat.

`moves` decides which chat, when, and what else changes.
"""

import asyncio
import json
import os
import re
import shutil
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from hubd import session
from hubd.messages import MOVED
from hubd.runners.claude import MODEL, RESUME, SESSION_ID

# https://code.claude.com/docs/en/cli-reference (tried with 2.1.354)
FORK = "--fork-session"  # go on under a new id, `--session-id`
TIMEOUT = 300.0  # seconds: a long chat is read once by the other account


class NotMoved(Exception):
    """Nothing changed, and why."""


@dataclass
class Found:
    """A chat of Claude: whose it is and what its session file says."""

    account: str
    path: Path
    folder: Path | None = None  # where it ran last
    title: str = ""
    model: str | None = None  # the last one that answered


class Carrier(Protocol):
    def find(self, chat: str) -> Found | None:
        """The chat's session file; None: there is none."""
        ...

    def is_open(self, chat: str) -> bool:
        """Is a Claude window on it, also one hubd did not open?"""
        ...

    async def carry(
        self,
        chat: str,
        new: str,
        account: str,
        folder: Path,
        model: str | None,
        note: Callable[[dict], None],
    ) -> None:
        """Make the chat `new` of `account`, with all that was said in `chat`. `note` gets what
        `undo` needs, before the first file changes. `NotMoved`: the account cannot go on."""
        ...

    def undo(self, noted: dict, keep: bool = False) -> None:
        """Put the files back as they were; `keep`: the new chat stays. Twice does no harm."""
        ...


class ClaudeFiles:
    def __init__(self, homes: Callable[[], dict[str, Path]] = session.homes, claude="claude"):
        self.homes, self.claude = homes, claude

    def find(self, chat: str) -> Found | None:
        found = []
        for account, home in self.homes().items():
            for path in (home / "projects").glob(f"*/{chat}.jsonl"):
                with suppress(OSError):
                    found.append((path.stat().st_mtime, account, path))
        if not found:
            return None
        _, account, path = max(found)  # resumed in another folder: the newest goes on
        return _read(Found(account, path))

    def is_open(self, chat: str) -> bool:
        for home in self.homes().values():
            for path in (home / "sessions").glob("*.json"):
                with suppress(OSError, ValueError, KeyError, TypeError):
                    s = json.loads(path.read_text())
                    if s["sessionId"] == chat and Path(f"/proc/{s['pid']}").exists():
                        return True
        return False

    async def carry(
        self,
        chat: str,
        new: str,
        account: str,
        folder: Path,
        model: str | None,
        note: Callable[[dict], None],
    ) -> None:
        if (found := self.find(chat)) is None:
            raise NotMoved("Claude has no file of this chat")
        # Claude looks for a chat in the folder named after the one it is started in.
        cwd = found.folder if found.folder and found.folder.is_dir() else folder
        if not cwd.is_dir():
            raise NotMoved(f"its folder {cwd} is not there any more")
        there = self.homes()[account] / "projects" / _slug(cwd) / f"{chat}.jsonl"
        noted = {
            "copy": str(there),
            "aside": str(there.with_name(f"{chat}.{new}.old")),
            "had": there.exists(),  # a file of that account: never the copy
            "new": str(there.with_name(f"{new}.jsonl")),
        }
        if there == found.path:
            raise NotMoved(f"it is in {account} already")
        note(noted)
        try:
            # shortcut: hubd waits while the file is copied, some 0.1 s for 100 MB.
            there.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            if noted["had"]:
                there.rename(noted["aside"])
            shutil.copy2(found.path, there)
            await self._fork(chat, new, account, cwd, model)
            if not Path(noted["new"]).is_file():
                raise NotMoved("Claude said yes, but made no chat")
        except BaseException as exc:
            self.undo(noted)
            if isinstance(exc, OSError):
                raise NotMoved(f"its file was not copied: {exc}") from exc
            raise
        self.undo(noted, keep=True)

    async def _fork(self, chat: str, new: str, account: str, cwd: Path, model: str | None) -> None:
        args = ["--print", RESUME, chat, FORK, SESSION_ID, new, *([MODEL, model] if model else [])]
        # Not HUB_RUN: the hook must not take the short message for a step's turn.
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_CONFIG_DIR", "HUB_RUN")}
        try:
            process = await asyncio.create_subprocess_exec(
                self.claude, *args, MOVED,
                cwd=cwd,
                env=env | session.account_env(account),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )  # fmt: skip
        except OSError as exc:
            raise NotMoved(f"Claude did not start: {exc}") from exc
        try:
            out, _ = await asyncio.wait_for(process.communicate(), TIMEOUT)
        except TimeoutError:
            raise NotMoved(f"{account} did not answer in {TIMEOUT / 60:.0f} minutes") from None
        finally:
            if process.returncode is None:  # too slow, or hubd ends
                process.kill()
                await process.wait()
        if process.returncode:
            said = " ".join(out.decode(errors="replace").split()) or "it did not say why"
            raise NotMoved(f"{account} cannot go on with it: {said[:300]}")

    def undo(self, noted: dict, keep: bool = False) -> None:
        copy, aside, new = Path(noted["copy"]), Path(noted["aside"]), Path(noted["new"])
        if aside.exists():
            aside.replace(copy)  # over the copy
        elif not noted["had"]:
            copy.unlink(missing_ok=True)
        # else the file that was there never went aside, or is back
        if not keep:
            new.unlink(missing_ok=True)
            shutil.rmtree(new.with_suffix(""), ignore_errors=True)  # its tool results


def _slug(folder: Path) -> str:
    """How Claude names the folder of the chats that ran in `folder` (seen in 2.1.354)."""
    return re.sub(r"[^A-Za-z0-9]", "-", str(folder))


def _read(found: Found) -> Found:
    """Fill in what the file says of the chat. It is not documented: what is odd is left out."""
    first = None
    with suppress(OSError), found.path.open(errors="replace") as lines:
        for line in lines:
            if not any(k in line for k in ('"cwd"', '"ai-title"', '"custom-title"')):
                continue
            with suppress(ValueError, AttributeError, TypeError, KeyError):
                d = json.loads(line)
                found.title = d.get("customTitle") or d.get("aiTitle") or found.title
                if isinstance(cwd := d.get("cwd"), str):
                    first = first or Path(cwd)
                    if _slug(Path(cwd)) == found.path.parent.name:
                        found.folder = Path(cwd)
                if d.get("type") == "assistant" and d["message"]["model"].startswith("claude-"):
                    found.model = d["message"]["model"]
    found.folder = found.folder or first
    return found


@dataclass
class FakeFiles:
    """Demo and tests: every chat is there, and moving one touches no file of Claude.

    `sessions`: where `FakeChat` writes its chats down; the new one gets a copy, with the lines the
    short message leaves in it.
    """

    delay: float = 0.0
    sessions: Path | None = None
    fails: str | None = None  # why the next ones do not go
    opened: set[str] = field(default_factory=set)  # chats a window is on
    chats: dict[str, Found] = field(default_factory=dict)  # those started in a terminal
    carried: list[tuple[str, str, str, str | None]] = field(default_factory=list)
    undone: list[dict] = field(default_factory=list)

    def find(self, chat: str) -> Found | None:
        return self.chats.get(chat)

    def is_open(self, chat: str) -> bool:
        return chat in self.opened

    async def carry(
        self,
        chat: str,
        new: str,
        account: str,
        folder: Path,
        model: str | None,
        note: Callable[[dict], None],
    ) -> None:
        note({"new": new})
        await asyncio.sleep(self.delay)
        if self.fails:
            raise NotMoved(self.fails)
        self.carried.append((chat, new, account, model))
        for path in self.sessions.glob(f"*/{chat}.jsonl") if self.sessions else ():
            said = [("user", MOVED), ("assistant", "ok")]
            lines = [
                {"type": who, "message": {"role": who, "content": [{"type": "text", "text": text}]}}
                for who, text in said
            ]
            more = "".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines)
            path.with_stem(new).write_text(path.read_text() + more)

    def undo(self, noted: dict, keep: bool = False) -> None:
        if not keep:
            self.undone.append(noted)
