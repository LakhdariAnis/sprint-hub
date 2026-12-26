"""The list of Claude accounts (1707): what each one has, and adding one, naming it, logging in and
taking it out. Anis logs in himself in a terminal: hubd never asks for a password, code or token,
and never copies one. The list is `accounts` in hub.toml.
"""

import asyncio
import json
import os
import re
import shutil
import tempfile
from contextlib import suppress
from pathlib import Path

from pydantic import ValidationError

from hubd import accounts, install, session
from hubd.chats import Chats
from hubd.daemon import Hub, NotFound
from hubd.model import ACCOUNT, State
from hubd.settings import YAML_WORDS, ClaudeAccount, Current, Settings, reason, save_settings
from hubd.states import InvalidTransition

# What a new account gets from another one, as personal and backup got it: copies, so a change in
# one is not a change in the other. All else in a folder of Claude belongs to its login: the
# credentials, `.claude.json`, the chats, what claude.ai synced.
FILES = ("CLAUDE.md", "plugins/installed_plugins.json", "plugins/known_marketplaces.json")
FOLDERS = ("skills", "commands", "agents", "hooks", "themes")
SECRET = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|HEADERS)$")  # an `env` name in settings.json
OF_CLAUDE = (".claude.json", ".credentials.json", "settings.json", "projects")


class Logins:
    def __init__(self, hub: Hub, chats: Chats, current: Current) -> None:
        self.hub, self.chats, self.current = hub, chats, current
        self.lock = asyncio.Lock()  # one change at a time

    async def view(self) -> list[dict]:
        """Every account with all that the PC shows. The mail address is for the PC only: it goes
        into no event, no log and no file."""
        rows, homes = self.hub.usage_view(), session.homes(self.hub.home)
        projects = self.hub.index.projects.items()
        for row in rows:
            name = row["account"]
            row["folder"] = accounts._tilde(homes[name], self.hub.home)
            row["projects"] = sorted(p for p, s in projects if s.account == name)
            row["open"] = [c.id for c in self._open_chats(name)]
            known = accounts.who(name, self.hub.home) if row["login"] else {}
            row |= {"mail": known.get("mail"), "plan": known.get("plan")}
            row["chats"] = await asyncio.to_thread(_count, homes[name])
            row["hooks"] = install.hook_problem(homes[name] / "settings.json")
        return rows

    def like(self) -> str:
        """The account a new one is made like, when Anis names none: the last one that is there."""
        homes = session.homes(self.hub.home)
        return [n for n, home in homes.items() if n == "claude" or home.is_dir()][-1]

    async def add(self, name: str, folder: str | None, like: str | None) -> dict:
        """Puts a new account in the list and opens a terminal for its login, unless it has one.

        `folder`: one of Claude that is there already, taken in as it is; None: `~/.claude-<name>`
        is made. `like`: the account whose skills, plugins, `CLAUDE.md` and settings a new one gets
        a copy of; None: nothing."""
        async with self.lock:
            homes = session.homes(self.hub.home)
            if not re.fullmatch(ACCOUNT, name) or name in YAML_WORDS:
                raise InvalidTransition(
                    "a name is 1–20 small letters, digits or -, starts with a letter, "
                    "and is not a word like on or no"
                )
            if name in homes:
                raise InvalidTransition(f"there is an account {name} already")
            if like is not None and like not in homes:
                raise InvalidTransition(f"there is no account {like}")
            path = self._taken(folder) if folder else self.hub.home / f".claude-{name}"
            shown = accounts._tilde(path, self.hub.home)
            new = self._settings(self._listed() | {name: ClaudeAccount(folder=shown)})
            if folder is None and os.path.lexists(path):
                raise InvalidTransition(f"{shown} is there already: take that folder in")
            try:
                if folder:
                    await asyncio.to_thread(_hook, path)
                else:
                    await asyncio.to_thread(_make, path, homes[like] if like else None)
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                raise InvalidTransition(f"{shown}: {exc}") from exc
            self._save(new)
            await self.hub.check_logins()
        problem = None
        if not self.hub.signed.get(name):
            try:
                await self.login(name)
            except InvalidTransition as exc:  # it is in the list: Anis can try the login again
                problem = str(exc)
        return {**await self._row(name), "problem": problem}

    async def login(self, name: str) -> None:
        """Opens a terminal where Anis logs in, also when hubd thinks he is: Claude can refuse a
        login that looks good. `Hub.check_logins` sees when it is done."""
        await self.hub.runner.login(name, self._home(name))

    async def change(self, name: str, fields: dict) -> dict:
        """Its title and colour; None takes one away. The name stays."""
        self._home(name)
        async with self.lock:
            listed = self._listed()
            self._save(self._settings(listed | {name: listed[name].model_copy(update=fields)}))
        return await self._row(name)

    async def remove(self, name: str) -> dict:
        """Out of the list, nothing else: its folder stays. InvalidTransition: who uses it."""
        home = self._home(name)
        if name == "claude":
            raise InvalidTransition("claude stays: chats without a project use it")
        async with self.lock:
            # Nothing waits from here to the save, so nothing starts to use it in between.
            if users := self._users(name, home):
                raise InvalidTransition(f"{name} is in use: {', '.join(users)}")
            left = {k: v for k, v in self._listed().items() if k != name}
            self._save(self._settings(left))
        for known in (self.hub.usage, self.hub.logins, self.hub.signed):
            known.pop(name, None)
        chats = await asyncio.to_thread(_count, home)
        shown = accounts._tilde(home, self.hub.home)
        text = f"{name} is out of the list. Its folder {shown} stays, with its {chats} chats"
        return {"folder": shown, "chats": chats, "text": text}

    async def _row(self, name: str) -> dict:
        return next(r for r in await self.view() if r["account"] == name)

    def _home(self, name: str) -> Path:
        if not (home := session.homes(self.hub.home).get(name)):
            raise NotFound(f"no account {name}")
        return home

    def _open_chats(self, name: str) -> list:
        chats = self.chats.chats.values()
        return [c for c in chats if c.open and self.chats.account_of(c) == name]

    def _users(self, name: str, home: Path) -> list[str]:
        index = self.hub.index
        steps = [
            f"step {e.project} {e.step.step}"
            for e in index.steps
            if e.step.account == name and e.step.state != State.approved
        ]
        moves = [m for m in self.hub.moves.values() if m["state"] in ("waiting", "moving")]
        return [
            *(f"project {p}" for p, s in index.projects.items() if s.account == name),
            *steps,
            *(f'chat "{c.title or "New chat"}"' for c in self._open_chats(name)),
            *("a chat that moves to it" for m in moves if m["to"] == name),
            *("a Claude that runs in it now" for _ in range(_running(home))),
        ]

    def _taken(self, folder: str) -> Path:
        """The folder of Claude that Anis names, checked."""
        home = self.hub.home
        path = home / folder[2:] if folder.startswith("~/") else Path(folder)
        if not path.is_absolute():
            raise InvalidTransition("the folder must start with / or ~/")
        path = Path(os.path.normpath(path))
        if not path.is_dir():
            raise InvalidTransition(f"there is no folder {folder}")
        real = path.resolve()
        for name, other in session.homes(home).items():
            if other.resolve() == real:
                raise InvalidTransition(f"{folder} is the folder of {name} already")
        if not any((path / known).exists() for known in OF_CLAUDE):
            raise InvalidTransition(f"{folder} is not a folder of Claude")
        return path

    def _listed(self) -> dict[str, ClaudeAccount]:
        return self.current.settings.accounts

    def _settings(self, listed: dict[str, ClaudeAccount]) -> Settings:
        """hub.toml with these accounts."""
        if self.current.error:  # hubd runs with the defaults: a save would lose what he wrote
            raise InvalidTransition(f"repair hub.toml first: {self.current.error}")
        plain = {"accounts": {name: a.model_dump() for name, a in listed.items()}}
        try:
            return Settings.model_validate(self.current.settings.model_dump() | plain)
        except ValidationError as exc:
            raise InvalidTransition(reason(exc)) from None

    def _save(self, new: Settings) -> None:
        save_settings(self.hub.vault / "hub.toml", new)
        self.current.settings = self.hub.limits = new
        session.use(new.folders(), self.hub.home)
        self.hub.usage_changed()


def _count(home: Path) -> int:
    return sum(1 for _ in (home / "projects").glob("*/*.jsonl"))


def _running(home: Path) -> int:
    """How many Claude processes have this folder, by the files Claude keeps of them."""
    n = 0
    for path in (home / "sessions").glob("*.json"):
        with suppress(OSError, ValueError, KeyError, TypeError):
            n += Path(f"/proc/{int(json.loads(path.read_text())['pid'])}").exists()
    return n


def _hook(folder: Path) -> None:
    """hubd's hooks in its settings.json, beside all that is there."""
    path = (folder / "settings.json").resolve()  # a link stays a link
    settings = json.loads(path.read_text()) if path.exists() else {}
    if (new := install.with_hook(settings)) != settings:
        install.write(path, new)


def _make(folder: Path, source: Path | None) -> None:
    """The whole folder or none: it gets its name when all is in it."""
    made = Path(tempfile.mkdtemp(prefix=f"{folder.name}.", dir=folder.parent))  # 0700
    try:
        settings = _copy(source, made) if source else {}
        install.write(made / "settings.json", install.with_hook(settings))
        made.rename(folder)
    except BaseException:
        shutil.rmtree(made, ignore_errors=True)
        raise


def _copy(source: Path, to: Path) -> dict:
    """What the accounts share. Returns the settings, without keys and tokens."""

    def not_shared(at: str, names: list[str]) -> set[str]:
        out = {n for n in names if n == ".credentials.json"}
        if Path(at) == source / "skills":  # Claude's own: the skills of that login's claude.ai
            out |= {n for n in names if n.startswith(".") or n == "synced"}
        return out

    for name in FOLDERS:
        if (source / name).is_dir():
            shutil.copytree(source / name, to / name, symlinks=True, ignore=not_shared)
    for name in FILES:
        if (source / name).is_file():
            (to / name).parent.mkdir(exist_ok=True)
            shutil.copy2(source / name, to / name)
    path = source / "settings.json"
    settings = json.loads(path.read_text()) if path.exists() else {}
    settings.pop("apiKeyHelper", None)
    if isinstance(env := settings.get("env"), dict):
        settings["env"] = {k: v for k, v in env.items() if not SECRET.search(k)}
    return settings
