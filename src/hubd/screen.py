"""The PC's screen on the phone, for one test (1610). `sprint/notes/screen-share.md` has the tries.

Whoever connects has the whole laptop. So it is on for one test only, on the Tailscale address only,
with a new password each time, and it goes off in more than one way: hubd ends it, and what hubd
starts ends by itself when hubd is gone.
"""

import asyncio
import base64
import json
import logging
import os
import secrets
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from hubd import step_report
from hubd.daemon import Hub
from hubd.states import InvalidTransition

log = logging.getLogger(__name__)

LONGEST = timedelta(minutes=30)
LEFT = 120.0  # seconds after the viewer left
TICK = 1.0
USER = "sprint-hub"
# `apart`: a small desktop of its own that only the phone sees. `whole`: the real screen.
Show = Literal["apart", "whole"]


@dataclass
class Look:
    """What to show, and what to open on it."""

    show: Show
    address: str | None  # an address on this PC; the browser opens it
    folder: Path  # where a terminal opens
    title: str  # of the popup on the PC
    text: str


class Share(Protocol):
    async def start(self, look: Look, password: str, said: Callable[[int | None], None]) -> str:
        """Share the screen; returns `host:port`. Raises `InvalidTransition` with the reason.
        `said`: called with how many viewers there are, and with None when it ended by itself."""

    async def stop(self) -> None:
        """Nothing listens any more when this returns. Does nothing when it is off."""


class FakeShare:
    """Shares nothing, for tests and the demo."""

    def __init__(self) -> None:
        self.looks: list[Look] = []
        self.passwords: list[str] = []
        self.running = False
        self.refuse: str | None = None
        self.said: Callable[[int | None], None] = lambda _: None

    async def start(self, look: Look, password: str, said: Callable[[int | None], None]) -> str:
        if self.refuse:
            raise InvalidTransition(self.refuse)
        self.looks.append(look)
        self.passwords.append(password)
        self.running, self.said = True, said
        return "100.64.0.1:5900"

    async def stop(self) -> None:
        self.running = False


@dataclass
class On:
    project: str
    step: str
    show: Show
    until: datetime
    ends: float  # `hub.clock`
    secret: str
    left: float | None = None  # `hub.clock` when the viewer left


class Screen:
    """Turns the share on for a step's test, and always off again."""

    def __init__(self, hub: Hub, share: Share):
        self.hub, self.share = hub, share
        self.on: On | None = None
        self.lock = asyncio.Lock()

    async def turn_on(self, project: str, step: str, show: Show, key: str) -> None:
        """`key`: of the phone that asks; only it can read the password."""
        async with self.lock:
            if self.on:
                if (self.on.project, self.on.step, self.on.show) == (project, step, show):
                    return  # tapped twice: he goes on with the one that is on
                raise InvalidTransition(f"the screen is shared already, for step {self.on.step}")
            self.hub.entry(project, step)
            where = step_report.folder(self.hub.vault, project, step)
            if (test := step_report.test(where)) is None:
                raise InvalidTransition(f"the report of step {step} names nothing to test")
            until = self.hub.now().astimezone() + LONGEST
            look = Look(
                show,
                test["text"] if test["opens"] else None,
                repo if (repo := self.hub.repo(project)) and repo.is_dir() else Path.home(),
                "Your phone sees this screen"
                if show == "whole"
                else "Your phone uses this PC, on a screen of its own",
                f"Step {step}, until {until:%H:%M}. Click here to turn it off.",
            )
            password = secrets.token_hex(16)
            ended = On(project, step, show, until, self.hub.clock() + LONGEST.total_seconds(), "")
            at = await self.share.start(look, password, lambda n: self._said(ended, n))
            host, _, port = at.rpartition(":")
            what = {"host": host, "port": int(port), "user": USER, "password": password}
            ended.secret = seal(key, what | {"until": until.isoformat(timespec="seconds")})
            self.on = ended
            log.warning("screen: on for %s %s (%s), until %s", project, step, show, until)
            self._changed()

    async def turn_off(self, why: str) -> None:
        async with self.lock:
            if (on := self.on) is None:
                return
            on.ends = self.hub.clock()  # when `stop` fails: still on, and tried again each tick
            await self.share.stop()
            self._off(on, why)

    def view(self) -> dict | None:
        """For the PC app. `None`: it is off."""
        if (on := self.on) is None:
            return None
        until = on.until.isoformat(timespec="seconds")
        return {"project": on.project, "step": on.step, "show": on.show, "until": until}

    def for_phone(self) -> dict | None:
        return self.view() and {**self.view(), "secret": self.on.secret}

    def _said(self, of: On, viewers: int | None) -> None:
        if viewers is None:
            self._off(of, "it ended by itself, or Anis turned it off on the PC")
        else:
            of.left = None if viewers else self.hub.clock()

    def _off(self, of: On, why: str) -> None:
        if self.on is not of:  # `stop` says it too
            return
        self.on = None
        log.warning("screen: off, %s", why)
        self._changed()

    def _changed(self) -> None:
        self.hub.emit({"type": "screen", "screen": self.view()})

    async def tick(self) -> None:
        if (on := self.on) is None:
            return
        now = self.hub.clock()
        if now >= on.ends:
            await self.turn_off("30 minutes are over")
        elif on.left is not None and now - on.left >= LEFT:
            await self.turn_off("the viewer left 2 minutes ago")

    async def loop(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await self.tick()
            except Exception:
                log.exception("screen: not turned off")
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), TICK)


def _aes(key: str) -> AESGCM:
    return AESGCM(HKDF(SHA256(), 32, None, b"sprint-hub screen v1").derive(key.encode()))


def seal(key: str, what: dict) -> str:
    """docs/phone-format.md, "The password of the screen"."""
    nonce = os.urandom(12)
    sealed = _aes(key).encrypt(nonce, json.dumps(what).encode(), None)
    return base64.b64encode(nonce + sealed).decode()


def unseal(key: str, secret: str) -> dict | None:
    """What the app does; None: another key, or somebody changed it."""
    try:
        data = base64.b64decode(secret, validate=True)
        return json.loads(_aes(key).decrypt(data[:12], data[12:], None))
    except (InvalidTag, ValueError):
        return None
