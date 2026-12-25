"""The screen share for real, on a desktop of its own that nobody sees: `HUBD_REAL=1` runs it.

Never Anis's screen, never his browser, and no popup: `notify-send` and `uwsm-app` are stand-ins.
"""

import asyncio
import json
import os
import secrets
import signal
import socket
import ssl
import struct
import subprocess
import sys
import threading
import time
import zlib
from collections.abc import Callable, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from hubd import apps
from hubd.apps import App
from hubd.screen import USER, Look, WayvncShare
from hubd.states import InvalidTransition

PORT = 5987
PASSWORD = os.environ.setdefault("HUBD_TEST_PASSWORD", secrets.token_hex(16))  # a child has it too

pytestmark = pytest.mark.skipif(not os.environ.get("HUBD_REAL"), reason="HUBD_REAL=1 runs it")


def until(check: Callable[[], object], seconds: float = 10) -> object:
    end = time.monotonic() + seconds
    while not (got := check()):
        assert time.monotonic() < end, "nothing happened"
        time.sleep(0.02)
    return got


def listens() -> list[str]:
    """The addresses that something listens on, at the test's port."""
    out = subprocess.run(["ss", "-ltnH"], capture_output=True, text=True).stdout
    return [x.split()[3] for x in out.splitlines() if x.split()[3].endswith(f":{PORT}")]


def left() -> str:
    """What is there of a share after it went off."""
    units = ["systemctl", "--user", "list-units", "--all", "--no-legend", "hubscreen-*"]
    folders = [str(p) for p in Path(f"/run/user/{os.getuid()}").glob("hubscreen-*")]
    return subprocess.run(units, capture_output=True, text=True).stdout + " ".join(folders)


class Viewer:
    """A small VNC app: TLS with a name and a password, as AVNC does it."""

    def __init__(self, host: str, password: str = PASSWORD):
        plain = socket.create_connection((host, PORT), timeout=5)
        assert plain.recv(12) == b"RFB 003.008\n"
        plain.sendall(b"RFB 003.008\n")
        kinds = plain.recv(plain.recv(1)[0])
        assert 1 not in kinds and 2 not in kinds  # no password, or the weak one of old
        plain.sendall(b"\x13" + b"")  # VeNCrypt
        assert plain.recv(2) == b"\0\2"
        plain.sendall(b"\0\2")
        assert plain.recv(1) == b"\0"
        plain.recv(4 * plain.recv(1)[0])
        plain.sendall(struct.pack(">I", 262))  # X509Plain
        assert plain.recv(1) == b"\1"
        context = ssl.create_default_context()
        context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
        self.socket = context.wrap_socket(plain)
        name, word = USER.encode(), password.encode()
        self.socket.sendall(struct.pack(">II", len(name), len(word)) + name + word)
        if self.read(4) != b"\0\0\0\0":
            raise PermissionError
        self.socket.sendall(b"\1")
        self.size = struct.unpack(">HH", self.read(4))
        self.read(16)
        self.read(struct.unpack(">I", self.read(4))[0])

    def read(self, n: int) -> bytes:
        data = b""
        while len(data) < n:
            if not (part := self.socket.recv(n - len(data))):
                raise ConnectionError
            data += part
        return data

    def gone(self) -> bool:
        self.socket.settimeout(0.2)
        try:
            return self.socket.recv(1) == b""
        except TimeoutError:
            return False
        except OSError:
            return True

    def picture(self, path: Path) -> None:
        """What the phone sees, as a PNG."""
        width, height = self.size
        rgbx = struct.pack(">BBBBHHHBBBxxx", 32, 24, 0, 1, 255, 255, 255, 0, 8, 16)
        self.socket.sendall(b"\0\0\0\0" + rgbx + struct.pack(">BxHi", 2, 1, 0))
        self.socket.sendall(struct.pack(">BBHHHH", 3, 0, 0, 0, width, height))
        rows = [bytearray(width * 4) for _ in range(height)]
        assert self.read(1) == b"\0"
        self.read(1)
        for _ in range(struct.unpack(">H", self.read(2))[0]):
            x, y, w, h, kind = struct.unpack(">HHHHi", self.read(12))
            assert kind == 0
            for row in range(y, y + h):
                rows[row][x * 4 : (x + w) * 4] = self.read(w * 4)
        for row in rows:
            row[3::4] = b"\xff" * width

        def chunk(name: bytes, data: bytes) -> bytes:
            check = struct.pack(">I", zlib.crc32(name + data))
            return struct.pack(">I", len(data)) + name + data + check

        head = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
        body = zlib.compress(b"".join(b"\0" + bytes(r) for r in rows))
        png = chunk(b"IHDR", head) + chunk(b"IDAT", body) + chunk(b"IEND", b"")
        path.write_bytes(b"\x89PNG\r\n\x1a\n" + png)


@pytest.fixture
def quiet(tmp_path: Path) -> Iterator[Path]:
    """Stand-ins first on the PATH of systemd's units, and all of it stopped at the end."""
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    (stubs / "notify-send").write_text(
        f'#!/bin/sh\necho "$@" >> {tmp_path}/popups\necho 7\n'
        f"while [ ! -e {tmp_path}/click ]; do sleep 0.05; done\necho default\n"
    )
    (stubs / "gdbus").write_text(
        f'#!/bin/sh\nif [ "$1" = monitor ]; then\n  echo Monitoring\n'
        f"  while [ ! -e {tmp_path}/sleep ]; do sleep 0.05; done\n"
        '  echo "/org/freedesktop/login1: org.x.PrepareForSleep (true,)"; sleep 60\n'
        f'else echo "$@" >> {tmp_path}/closed; fi\n'
    )
    (stubs / "uwsm-app").write_text(f'#!/bin/sh\necho "$@" >> {tmp_path}/opened\n')
    for stub in stubs.iterdir():
        stub.chmod(0o755)
    assert listens() == []
    yield tmp_path
    subprocess.run(["systemctl", "--user", "stop", "hubtest.slice"], capture_output=True)


class Quiet(WayvncShare):
    """In the test's slice, with the stand-ins, and on this PC only."""

    def __init__(self, folder: Path, host: str = "127.0.0.1", display: str = ""):
        super().__init__(slice_="hubtest.slice", port=PORT, browser=folder / "browser")
        path = f"PATH={folder}/stubs:/usr/bin"
        self.env = [f"--setenv={path}", *([f"--setenv=WAYLAND_DISPLAY={display}"] * bool(display))]
        self.host = host

    async def _address(self) -> str:
        return self.host

    async def _output(self, env: dict[str, str]) -> str:
        return ""


def look(folder: Path, /, **change: object) -> Look:
    base = {"show": "apart", "address": None, "folder": folder, "title": "On", "text": "T"}
    return Look(**base | change)


def test_a_share_from_start_to_done(quiet: Path) -> None:
    said: list[int | None] = []

    async def go() -> None:
        share = Quiet(quiet)
        assert await share.start(look(quiet), PASSWORD, said.append) == f"127.0.0.1:{PORT}"
        assert listens() == [f"127.0.0.1:{PORT}"]
        with pytest.raises(PermissionError):
            await asyncio.to_thread(Viewer, "127.0.0.1", "wrong")
        assert said == []  # who does not know the password is no viewer
        first = await asyncio.to_thread(Viewer, "127.0.0.1")
        assert first.size == (1600, 720)
        await asyncio.to_thread(until, lambda: said == [1])
        second = await asyncio.to_thread(Viewer, "127.0.0.1")
        assert await asyncio.to_thread(until, first.gone)  # one viewer: the newest
        await asyncio.to_thread(until, lambda: said[-1] == 1 and 2 in said)
        if out := os.environ.get("HUBD_PICTURE"):
            await asyncio.sleep(3)
            await asyncio.to_thread(second.picture, Path(out))
        second.socket.close()
        await asyncio.to_thread(until, lambda: said[-1] == 0)
        processes = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
        assert PASSWORD not in processes
        await share.stop()
        assert listens() == [] and left() == ""
        await asyncio.sleep(0.1)
        assert said[-1] is None

    asyncio.run(go())
    assert "Turn off On T" in (quiet / "popups").read_text()
    assert "CloseNotification 7" in (quiet / "closed").read_text()


def test_an_address_opens_on_the_screen_of_its_own(quiet: Path) -> None:
    """Chromium for real, inside the small desktop."""
    asked: list[str] = []

    class Page(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(self.path)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"<h1>hello</h1>")

        def log_message(self, *_: object) -> None: ...

    page = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=page.serve_forever, daemon=True).start()

    async def go() -> None:
        share = Quiet(quiet)
        url = f"http://127.0.0.1:{page.server_port}/try?a=$HOME&b=(1)"
        await share.start(look(quiet, address=url), PASSWORD, lambda _: None)
        await asyncio.to_thread(until, lambda: "/try?a=$HOME&b=(1)" in asked, 15)
        if out := os.environ.get("HUBD_PICTURE"):
            await asyncio.sleep(2)
            viewer = await asyncio.to_thread(Viewer, "127.0.0.1")
            await asyncio.to_thread(viewer.picture, Path(out).with_suffix(".page.png"))
        await share.stop()

    asyncio.run(go())
    page.shutdown()
    assert listens() == [] and left() == ""


class Desk:
    """The windows of a sway, asked from itself: `display` is a file it wrote."""

    def __init__(self, display: Path):
        self.socket = display.read_text().split()[-1]

    @classmethod
    def of(cls, share: Quiet) -> "Desk":
        return cls(Path(f"/run/user/{os.getuid()}/{share.unit}/display"))

    def windows(self) -> list[str]:
        argv = ["swaymsg", "-s", self.socket, "-t", "get_tree", "-r"]
        found, todo = [], [json.loads(subprocess.run(argv, capture_output=True).stdout)]
        while todo:
            node = todo.pop()
            todo += node["nodes"] + node["floating_nodes"]
            if node.get("pid"):
                found.append(node["app_id"] or node.get("window_properties", {}).get("class", ""))
        return found


def on_the_laptop() -> set[str]:
    """The windows Anis has: none may come from here."""
    out = subprocess.run(["hyprctl", "clients", "-j"], capture_output=True, text=True).stdout
    try:
        return {c["address"] for c in json.loads(out) if c["class"] in ("folio", "chromium")}
    except ValueError:
        return set()  # no Hyprland


def test_files_browser_and_terminal_open_there(quiet: Path) -> None:
    before = on_the_laptop()

    async def go() -> None:
        share = Quiet(quiet)
        await share.start(look(quiet, folder=None), PASSWORD, lambda _: None)
        desk = Desk.of(share)
        assert desk.windows() == []
        for n, app in enumerate(("terminal", "files", "browser"), 1):
            await share.open(apps.ALWAYS[app])
            assert len(desk.windows()) == n, app
        assert on_the_laptop() <= before
        if out := os.environ.get("HUBD_PICTURE"):
            await asyncio.sleep(2)
            viewer = await asyncio.to_thread(Viewer, "127.0.0.1")
            for _ in range(2):  # the first one can be from before the windows
                await asyncio.to_thread(viewer.picture, Path(out).with_suffix(".apps.png"))
                await asyncio.sleep(1)
        assert (quiet / "browser").stat().st_mode & 0o777 == 0o700
        await share.stop()

    asyncio.run(go())
    assert not (quiet / "opened").exists()  # `uwsm-app` starts apps on the laptop's screen
    assert listens() == [] and left() == ""


def test_what_an_app_hands_to_the_laptop_stays_there(quiet: Path) -> None:
    """As Omarchy's own launchers do it, and with quotes in it."""
    title = "a  b; $HOME 'c'"
    foot = ("foot", f"--title={title}", "sleep", "60")
    launcher = App("x", "X", ("systemd-run", "--user", "--unit=x", "uwsm-app", "--", *foot))

    async def go() -> None:
        share = Quiet(quiet)
        await share.start(look(quiet, folder=None), PASSWORD, lambda _: None)
        await share.open(launcher)
        assert Desk.of(share).windows() == ["foot"]
        ps = subprocess.run(["ps", "-eo", "args"], capture_output=True, text=True).stdout
        assert title in ps
        with pytest.raises(InvalidTransition, match="Gone opened no window"):
            await share.open(App("gone", "Gone", ("true",)))
        opening = asyncio.create_task(share.open(App("slow", "Slow", ("sleep", "60"))))
        await asyncio.sleep(0.3)
        start = time.monotonic()
        await share.stop()
        assert time.monotonic() - start < 4
        with pytest.raises(InvalidTransition):
            await opening

    asyncio.run(go())
    assert not (quiet / "opened").exists()
    assert listens() == [] and left() == ""


def test_an_app_can_save_before_it_ends(quiet: Path) -> None:
    """Closed as a window is closed, not killed at once."""
    end = f"trap 'echo saved > {quiet}/saved' HUP; sleep 60 & wait"
    editor = App("e", "E", ("foot", "sh", "-c", end))

    async def go() -> None:
        share = Quiet(quiet)
        await share.start(look(quiet, folder=None), PASSWORD, lambda _: None)
        await share.open(editor)
        await share.stop()

    asyncio.run(go())
    assert (quiet / "saved").read_text() == "saved\n"
    assert left() == ""


def test_an_app_that_runs_on_the_laptop(quiet: Path) -> None:
    program = quiet / "hubd-test-app"
    program.write_text("#!/bin/sh\nsleep 60\n")
    program.chmod(0o755)
    app = App("hubd-test.desktop", "Test", (str(program),))
    asyncio.run(Quiet(quiet).check(app))
    process = subprocess.Popen([program])
    try:
        with pytest.raises(InvalidTransition, match="Test is open on the laptop"):
            asyncio.run(Quiet(quiet).check(app))
        asyncio.run(Quiet(quiet).check(apps.ALWAYS["files"]))
    finally:
        process.kill()
        process.wait()


def test_a_login_is_there_the_next_time(quiet: Path) -> None:
    """The page gives a cookie; a new share, minutes or days later, still has it."""
    cookies: list[str | None] = []

    class Page(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/":
                cookies.append(self.headers["Cookie"])
            self.send_response(200)
            self.send_header("Set-Cookie", "login=yes; Max-Age=86400")
            self.end_headers()

        def log_message(self, *_: object) -> None: ...

    page = HTTPServer(("127.0.0.1", 0), Page)
    threading.Thread(target=page.serve_forever, daemon=True).start()

    async def go() -> None:
        for n in (1, 2):
            share = Quiet(quiet)
            await share.start(look(quiet, folder=None), PASSWORD, lambda _: None)
            url = f"http://127.0.0.1:{page.server_port}/"
            await share.open(App("x", "X", ("browser", url)))
            await asyncio.to_thread(until, lambda n=n: len(cookies) == n, 15)
            await asyncio.sleep(0.5)
            await share.stop()

    asyncio.run(go())
    page.shutdown()
    assert cookies == [None, "login=yes"]


def laptop(quiet: Path) -> str:
    """Another hidden desktop that plays the real screen; returns its Wayland display."""
    config = quiet / "sway.conf"
    config.write_text(
        "swaybg_command -\noutput HEADLESS-1 mode --custom 800x600@60Hz\n"
        f"exec echo $WAYLAND_DISPLAY $SWAYSOCK > {quiet}/display\n"
    )
    argv = ["systemd-run", "--user", "--quiet", "--collect", "--slice=hubtest.slice"]
    argv += ["--setenv=WLR_BACKENDS=headless", "--setenv=WLR_LIBINPUT_NO_DEVICES=1"]
    subprocess.run([*argv, "sway", "-c", str(config)], check=True)
    return until(lambda: (p := quiet / "display").exists() and p.read_text().split())[0]


def test_a_browser_that_is_open_on_the_laptop_gets_nothing(quiet: Path) -> None:
    """Chromium runs there with its normal profile, in a home of its own."""
    home = quiet / "home"
    home.mkdir()
    env = [f"--setenv=HOME={home}", f"--setenv=XDG_CONFIG_HOME={home}/.config"]
    env += ["--setenv=DBUS_SESSION_BUS_ADDRESS=disabled:"]
    display = laptop(quiet)
    argv = ["systemd-run", "--user", "--quiet", "--collect", "--slice=hubtest.slice", *env]
    argv += [f"--setenv=WAYLAND_DISPLAY={display}", "/usr/bin/chromium", "--no-first-run"]
    subprocess.run([*argv, "--ozone-platform=wayland", "--password-store=basic"], check=True)
    there = Desk(quiet / "display")
    until(there.windows, 15)
    lock = home / ".config/chromium/SingletonLock"
    before = lock.readlink()

    async def go() -> None:
        share = Quiet(quiet)
        share.env += env
        await share.start(look(quiet, folder=None), PASSWORD, lambda _: None)
        desk = Desk.of(share)
        ways = [("xdg-open", "http://127.0.0.1:1/"), ("chromium",), ("env", "/usr/bin/chromium")]
        ways += [("/usr/bin/chromium",), ("uwsm-app", "--", "/usr/bin/chromium")]
        for n, way in enumerate(ways):
            await share.open(App("x", "X", way))
            assert there.windows() == ["chromium"], way
            assert len(desk.windows()) == n + 1, way
        await share.stop()

    asyncio.run(go())
    assert there.windows() == ["chromium"] and lock.readlink() == before
    assert listens() == []


def test_the_whole_screen(quiet: Path) -> None:
    """The "real screen" is another hidden desktop here. His own browser gets the address."""
    display = laptop(quiet)

    async def go() -> None:
        share = Quiet(quiet, display=display)
        whole = look(quiet, show="whole", address="http://127.0.0.1:1/x")
        await share.start(whole, PASSWORD, lambda _: None)
        viewer = await asyncio.to_thread(Viewer, "127.0.0.1")
        assert viewer.size == (800, 600)
        await asyncio.to_thread(until, (quiet / "opened").exists)
        await share.stop()

    asyncio.run(go())
    assert (quiet / "opened").read_text() == "-- xdg-open http://127.0.0.1:1/x\n"
    assert listens() == [] and left() == ""


@pytest.mark.parametrize("sign", ["click", "sleep"])
def test_it_ends_by_itself(quiet: Path, sign: str) -> None:
    said: list[int | None] = []

    async def go() -> None:
        await Quiet(quiet).start(look(quiet), PASSWORD, said.append)
        (quiet / sign).touch()
        await asyncio.to_thread(until, lambda: said == [None])

    asyncio.run(go())
    assert listens() == [] and left() == ""


def test_a_port_that_is_taken_is_refused(quiet: Path) -> None:
    with socket.socket() as other:
        other.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        other.bind(("127.0.0.1", PORT))
        other.listen()
        with pytest.raises(InvalidTransition, match="did not start"):
            asyncio.run(Quiet(quiet).start(look(quiet), PASSWORD, lambda _: None))
    assert left() == ""


HUBD = """
import asyncio, sys
from pathlib import Path
from test_screen_real import PASSWORD, Quiet, look

async def go():
    await Quiet(Path(sys.argv[1])).start(look(Path(sys.argv[1])), PASSWORD, lambda _: None)
    print("on", flush=True)
    await asyncio.sleep(60)

asyncio.run(go())
"""


@pytest.mark.parametrize("how", [signal.SIGKILL, signal.SIGTERM])
def test_hubd_killed_and_nothing_listens(quiet: Path, how: signal.Signals) -> None:
    hubd = subprocess.Popen(
        [sys.executable, "-c", HUBD, str(quiet)],
        stdout=subprocess.PIPE,
        env=os.environ | {"PYTHONPATH": str(Path(__file__).parent)},
    )
    assert hubd.stdout.readline() == b"on\n"
    assert listens() == [f"127.0.0.1:{PORT}"]
    viewer = Viewer("127.0.0.1")
    hubd.send_signal(how)
    hubd.wait()
    until(lambda: listens() == [], 2)
    until(lambda: left() == "", 5)
    assert viewer.gone()
