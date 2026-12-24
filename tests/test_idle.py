"""Is somebody at the PC (1405): the adapter against a made-up Hyprland, over a real socket."""

import asyncio
import contextlib
import struct
from collections.abc import Awaitable, Callable
from pathlib import Path

import pytest

from hubd import idle
from hubd.idle import FakeIdle, HyprlandIdle

OFFER = {
    "wl_compositor": 6,
    "wl_seat": 9,
    "ext_idle_notifier_v1": 2,
    "hyprland_lock_notifier_v1": 1,
}


def event(thing: int, what: int, *args: int | str) -> bytes:
    body = b""
    for a in args:
        if isinstance(a, int):
            body += struct.pack("=I", a)
        else:
            data = a.encode() + b"\0"
            body += struct.pack("=I", len(data)) + data + b"\0" * (-len(data) % 4)
    return struct.pack("=II", thing, (8 + len(body)) << 16 | what) + body


class Hyprland:
    """Written from the protocols' xml files and Hyprland's `IdleNotify.cpp`, not from `idle.py`."""

    def __init__(self, offer: dict[str, int]) -> None:
        self.offer = list(offer.items())
        self.kinds = {1: "wl_display"}  # object id -> its interface
        self.made: dict[str, int] = {}  # interface -> object id
        self.timeout = 0
        self.idled = False
        self.locked = False
        self.writer: asyncio.StreamWriter | None = None

    async def serve(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self.kinds, self.made, self.writer = {1: "wl_display"}, {}, writer
        with contextlib.suppress(asyncio.IncompleteReadError):
            while True:
                thing, head = struct.unpack("=II", await reader.readexactly(8))
                body = await reader.readexactly((head >> 16) - 8)
                self.asked(self.kinds[thing], head & 0xFFFF, body)
        writer.close()

    def new(self, kind: str, thing: int) -> None:
        assert thing == max(self.kinds) + 1  # libwayland refuses a gap
        self.kinds[thing], self.made[kind] = kind, thing

    def asked(self, kind: str, what: int, body: bytes) -> None:
        ints = struct.unpack(f"={len(body) // 4}I", body)
        match kind, what:
            case "wl_display", 1:
                self.new("wl_registry", ints[0])
                for name, (interface, version) in enumerate(self.offer, 1):
                    self.writer.write(event(ints[0], 0, name, interface, version))
            case "wl_display", 0:
                self.new("wl_callback", ints[0])
                self.writer.write(event(ints[0], 0, 7) + event(1, 1, ints[0]))
            case "wl_registry", 0:
                interface, newest = self.offer[ints[0] - 1]
                assert body[8 : 8 + ints[1] - 1].decode() == interface and ints[-2] <= newest
                self.new(interface, ints[-1])
                if interface == "wl_seat":
                    self.writer.write(event(ints[-1], 0, 3))  # it has a keyboard and a mouse
            case "ext_idle_notifier_v1", 2:
                self.new("idle", ints[0])
                self.timeout = ints[1]
                assert self.kinds[ints[2]] == "wl_seat"
            case "hyprland_lock_notifier_v1", 1:
                self.new("lock", ints[0])
                if self.locked:
                    self.writer.write(event(ints[0], 0))
            case _:
                raise AssertionError((kind, what))

    def quiet(self, minutes: float) -> None:
        """The time since the last touch, as its timer sees it."""
        if (now := minutes * 60_000 >= self.timeout) != self.idled:
            self.idled = now
            self.writer.write(event(self.made["idle"], 0 if now else 1))

    def lock(self, on: bool) -> None:
        self.locked = on
        self.writer.write(event(self.made["lock"], 0 if on else 1))


def play(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    then: Callable[[Hyprland, list[bool]], Awaitable[None]],
    offer: dict[str, int] = OFFER,
    locked: bool = False,
) -> None:
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setenv("WAYLAND_DISPLAY", "w")
    monkeypatch.setattr(idle, "RETRY", 0.01)

    async def go() -> None:
        pc, said = Hyprland(offer), []
        pc.locked = locked
        async with await asyncio.start_unix_server(pc.serve, tmp_path / "w"):
            task = asyncio.create_task(HyprlandIdle().watch(said.append))
            try:
                await then(pc, said)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(asyncio.wait_for(go(), 10))


async def until(true: Callable[[], object]) -> None:
    while not true():
        await asyncio.sleep(0.005)


def test_nine_and_ten_minutes_a_touch_and_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def then(pc: Hyprland, said: list[bool]) -> None:
        await until(lambda: "lock" in pc.made)
        pc.quiet(9.9)
        await asyncio.sleep(0.05)
        assert said == []
        pc.quiet(10)
        await until(lambda: said == [True])
        pc.quiet(0)
        await until(lambda: said == [True, False])
        pc.lock(True)  # at once
        await until(lambda: said[2:] == [True])
        pc.quiet(10)
        await until(lambda: said[3:] == [True])
        pc.quiet(0)  # the password: still locked
        await until(lambda: said[4:] == [True])
        pc.lock(False)
        await until(lambda: said[5:] == [False])

    play(tmp_path, monkeypatch, then)


def test_a_screen_locked_before_hubd_started(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def then(pc: Hyprland, said: list[bool]) -> None:
        await until(lambda: said == [True])

    play(tmp_path, monkeypatch, then, locked=True)


def test_hyprland_restarts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def then(pc: Hyprland, said: list[bool]) -> None:
        await until(lambda: "lock" in pc.made)
        pc.quiet(10)
        await until(lambda: said == [True])
        pc.made, pc.idled = {}, False
        pc.writer.close()
        await until(lambda: said == [True, False])  # it cannot tell: as if somebody is there
        await until(lambda: "lock" in pc.made)
        pc.quiet(10)
        await until(lambda: said == [True, False, True])

    play(tmp_path, monkeypatch, then)
    assert caplog.text.count("Auto is Laptop") == 1


def test_a_hyprland_without_the_protocol_is_said_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    async def then(_: Hyprland, said: list[bool]) -> None:
        await until(lambda: len(said) > 3)
        assert not any(said)

    play(tmp_path, monkeypatch, then, offer={**OFFER, "ext_idle_notifier_v1": 1})
    assert caplog.text.count("Hyprland has no ext_idle_notifier_v1 2") == 1


def test_an_error_of_hyprland_is_read() -> None:
    async def go() -> None:
        reader = asyncio.StreamReader()
        reader.feed_data(event(1, 0, 6, 3, "bad object"))
        with pytest.raises(OSError, match="Hyprland said bad object"):
            await idle._event(reader)

    asyncio.run(go())


def test_the_fake_counts_the_same_way() -> None:
    async def go() -> None:
        fake, said = FakeIdle(), []
        task = asyncio.create_task(fake.watch(said.append))
        await asyncio.sleep(0)
        fake.quiet(9)
        fake.quiet(10)
        fake.touch()
        fake.lock(True)
        assert said == [False, False, True, False, True]
        task.cancel()

    asyncio.run(go())
