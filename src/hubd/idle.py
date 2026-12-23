"""Is somebody at the PC (1405)? The profile Auto follows it: Away or Laptop.

Asked of Hyprland itself, over its Wayland socket: `ext-idle-notify` sees keyboard and mouse,
`hyprland-lock-notify` the lock. Not of logind: nothing on Omarchy sets its `IdleHint`. Nor of the
idle service of the Omarchy shell: "stay awake", which a night of runs needs, turns it off.
"""

import asyncio
import logging
import os
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from hubd import session

log = logging.getLogger(__name__)

MINUTES = 10  # without keyboard or mouse: nobody is there
RETRY = 30.0  # seconds until Hyprland is asked again: hubd starts before it


class Idle(Protocol):
    async def watch(self, said: Callable[[bool], None]) -> None:
        """Calls `said(True)` when nobody is at the PC any more (`MINUTES`, or a locked screen) and
        `said(False)` when somebody is again, or when it cannot tell. Goes on until cancelled."""


class FakeIdle:
    """A made-up person at the PC, for tests and the demo."""

    def __init__(self) -> None:
        self.minutes, self.locked = 0.0, False
        self.said: Callable[[bool], None] = lambda _: None

    async def watch(self, said: Callable[[bool], None]) -> None:
        self.said = said
        self._tell()
        await asyncio.Event().wait()

    def quiet(self, minutes: float) -> None:
        self.minutes = minutes
        self._tell()

    def touch(self) -> None:
        self.quiet(0)

    def lock(self, on: bool) -> None:
        self.locked = on
        self._tell()

    def _tell(self) -> None:
        self.said(self.locked or self.minutes >= MINUTES)


# Wayland: a message is the object's id, its size and what is asked of it, then the arguments. The
# ids are given here, in the order the objects are made: Hyprland refuses a gap.
DISPLAY, REGISTRY, SYNCED, SEAT, NOTIFIER, LOCKER, IDLE, LOCK = range(1, 9)
NEEDED = {
    "wl_seat": (SEAT, 1),
    "ext_idle_notifier_v1": (NOTIFIER, 2),  # 2: also while a video keeps the screen on
    "hyprland_lock_notifier_v1": (LOCKER, 1),
}


class HyprlandIdle:
    def __init__(self) -> None:
        self.error = ""  # logged once

    async def watch(self, said: Callable[[bool], None]) -> None:
        while True:
            try:
                await self._listen(said)
            except Exception as exc:  # whatever Hyprland sends or not: hubd goes on
                if self.error != (error := str(exc)):
                    self.error = error
                    log.warning("nobody tells if the PC is used, Auto is Laptop: %s", error)
            said(False)
            await asyncio.sleep(RETRY)

    async def _listen(self, said: Callable[[bool], None]) -> None:
        env = await asyncio.to_thread(session.env)
        if not (display := env.get("WAYLAND_DISPLAY")):
            raise OSError("no Wayland session")
        folder = Path(env.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
        reader, writer = await asyncio.open_unix_connection(folder / display)
        try:
            writer.write(_ask(DISPLAY, 1, _int(REGISTRY)) + _ask(DISPLAY, 0, _int(SYNCED)))
            offered = {}
            while (event := await _event(reader))[0] != SYNCED:
                if event[:2] == (REGISTRY, 0):
                    (name, size), rest = struct.unpack_from("=II", event[2]), event[2][8:]
                    version = struct.unpack_from("=I", rest, _padded(size))[0]
                    offered[rest[: size - 1].decode()] = name, version
            for interface, (new, version) in NEEDED.items():
                name, newest = offered.get(interface, (0, 0))
                if newest < version:
                    raise OSError(f"Hyprland has no {interface} {version}")
                args = _int(name) + _text(interface) + _int(version) + _int(new)
                writer.write(_ask(REGISTRY, 0, args))
            limit = MINUTES * 60_000
            writer.write(_ask(NOTIFIER, 2, _int(IDLE) + _int(limit) + _int(SEAT)))
            writer.write(_ask(LOCKER, 1, _int(LOCK)))
            gone = {IDLE: False, LOCK: False}
            while True:
                thing, what, _ = await _event(reader)
                if thing in gone:
                    gone[thing] = what == 0  # 0: idled, locked. 1: resumed, unlocked
                    self.error = ""
                    said(any(gone.values()))
        finally:
            writer.close()


def _int(n: int) -> bytes:
    return struct.pack("=I", n)


def _padded(size: int) -> int:
    return (size + 3) // 4 * 4


def _text(text: str) -> bytes:
    data = text.encode() + b"\0"
    return _int(len(data)) + data.ljust(_padded(len(data)), b"\0")


def _ask(thing: int, what: int, args: bytes) -> bytes:
    return struct.pack("=II", thing, (8 + len(args)) << 16 | what) + args


async def _event(reader: asyncio.StreamReader) -> tuple[int, int, bytes]:
    """The next event: whose, which, its arguments."""
    thing, head = struct.unpack("=II", await reader.readexactly(8))
    args = await reader.readexactly((head >> 16) - 8)
    if (thing, head & 0xFFFF) == (DISPLAY, 0):  # Hyprland closes the socket after it
        raise OSError(f"Hyprland said {args[12:].rstrip(b'\0').decode(errors='replace')}")
    return thing, head & 0xFFFF, args
