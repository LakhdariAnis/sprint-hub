"""The PC's screen on the phone (1610): to try a step, to use an app of the PC, or all of it (1701).
`sprint/notes/screen-share.md` has the tries.

Whoever connects has the whole laptop. So it is on for 30 minutes at most, on the Tailscale address
only, with a new password each time, and it goes off in more than one way: hubd ends it, and what
hubd starts ends by itself when hubd is gone.
"""

import asyncio
import base64
import ipaddress
import json
import logging
import os
import secrets
import shlex
import shutil
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from hubd import apps, session, step_report
from hubd.apps import App
from hubd.daemon import Hub
from hubd.states import InvalidTransition

log = logging.getLogger(__name__)

LONGEST = timedelta(minutes=30)
LEFT = 120.0  # seconds after the viewer left
TICK = 1.0
START = 15.0  # seconds it gets to start
TAILNET = ipaddress.ip_network("100.64.0.0/10")  # what Tailscale gives out
USER = "sprint-hub"
# Not his own profile, and not in RAM: he logs in once.
BROWSER = Path("~/.local/state/sprint-hub/phone-browser").expanduser()
# `apart`: a small desktop of its own that only the phone sees. `whole`: the real screen.
Show = Literal["apart", "whole"]


@dataclass
class Look:
    """What to show, and what a step opens on it."""

    show: Show
    address: str | None  # an address on this PC; the browser opens it
    folder: Path | None  # where a terminal opens; None, and no address: nothing opens
    title: str  # of the popup on the PC
    text: str


class Share(Protocol):
    async def start(self, look: Look, password: str, said: Callable[[int | None], None]) -> str:
        """Share the screen; returns `host:port`. Raises `InvalidTransition` with the reason.
        `said`: called with how many viewers there are, and with None when it ended by itself."""

    async def stop(self) -> None:
        """Nothing listens any more when this returns. Does nothing when it is off."""

    def apps(self) -> list[App]:
        """The apps of this PC that the phone can open."""

    async def check(self, app: App) -> None:
        """Raises `InvalidTransition` when the app would open on the laptop's own screen."""

    async def open(self, app: App) -> None:
        """Open an app on the separate screen, which is on. Raises `InvalidTransition` when it
        shows nothing there."""


class FakeShare:
    """Shares nothing, for tests and the demo."""

    def __init__(self) -> None:
        self.looks: list[Look] = []
        self.passwords: list[str] = []
        self.running = False
        self.refuse: str | None = None
        self.opened: list[str] = []  # the ids, of this share
        self.busy: set[str] = set()  # the ids that run on the laptop already
        self.empty: set[str] = set()  # the ids that show no window
        self.said: Callable[[int | None], None] = lambda _: None

    async def start(self, look: Look, password: str, said: Callable[[int | None], None]) -> str:
        if self.refuse:
            raise InvalidTransition(self.refuse)
        self.looks.append(look)
        self.passwords.append(password)
        self.running, self.said, self.opened = True, said, []
        return "100.64.0.1:5900"

    async def stop(self) -> None:
        self.running = False

    def apps(self) -> list[App]:
        names = ("Blender", "Calculator", "Document Viewer", "Media Viewer", "Obsidian", "Zed")
        return [App(f"{n.lower().replace(' ', '-')}.desktop", n, (n,)) for n in names]

    async def check(self, app: App) -> None:
        if app.id in self.busy:
            raise InvalidTransition(runs_already(app))

    async def open(self, app: App) -> None:
        if app.id in self.empty:
            raise InvalidTransition(no_window(app))
        self.opened.append(app.id)


def runs_already(app: App) -> str:
    return f"{app.name} is open on the laptop, so it would open there: take the whole screen"


def no_window(app: App) -> str:
    return f"{app.name} opened no window"


# First on the PATH of the separate desktop, under the names in `KEEPS`: what an app there would
# hand to the laptop's own desktop (its systemd, its open browser) starts here instead. The browsers
# get a profile of their own, in $PHONE_BROWSER.
KEEP = r"""#!/bin/bash
bin=$(dirname "$0") name=$(basename "$0")
real=${REAL:-$(type -aP "$name" | grep -vm1 "^$bin/")}
unset REAL
start() {
  REAL=$(type -P "$1") name=$(basename "$1")
  if [ -x "$bin/$name" ] && [ "$REAL" != "$bin/$name" ]; then export REAL; else unset REAL; fi
  [ -x "$bin/$name" ] && set -- "$bin/$name" "${@:2}"
  exec "$@"
}
case $name in
  systemd-run | uwsm | uwsm-app) # the command comes after `--`, or after their options
    [ "$name" = uwsm ] && shift
    for arg; do [ "$arg" = -- ] && while [ "$1" != -- ]; do shift; done && break; done
    while [[ $1 = -* ]]; do shift; done
    start "$@" ;;
  browser)
    for name in chromium google-chrome-stable brave firefox zen-browser; do
      type -aP "$name" | grep -qv "^$bin/" && start "$name" "$@"
    done
    echo "no browser to open" >&2; exit 1 ;;
  xdg-open)
    [[ $1 = http://* || $1 = https://* ]] && start browser "$@"
    exec "$real" "$@" ;;
  firefox | zen*) # Firefox does not make the folder itself
    profile=$PHONE_BROWSER/${name%%-*} && mkdir -p "$profile"
    exec "$real" --profile "$profile" "$@" ;;
  *) exec "$real" --user-data-dir="$PHONE_BROWSER/${name%-stable}" --no-first-run \
      --ozone-platform=wayland --no-default-browser-check --password-store=basic \
      --hide-crash-restore-bubble "$@" ;;
esac
"""
KEEPS = (
    *("systemd-run", "uwsm", "uwsm-app", "xdg-open", "browser", "chromium", "brave"),
    *("google-chrome", "google-chrome-stable", "firefox", "zen", "zen-bin", "zen-browser"),
)

# Runs as a systemd unit of its own. Its input is a pipe that only hubd holds: first the config of
# wayvnc, then an empty line, then one line for each app to open. When hubd ends, in whatever way,
# the pipe closes, so the unit ends and systemd kills all that is in it. The password is only in
# `RUNTIME_DIRECTORY`, in RAM: it goes too.
SCRIPT = r"""
cd "$RUNTIME_DIRECTORY" && umask 077 || exit 1
ip=$1 show=$2 url=$3 folder=$4 title=$5 text=$6 output=$7 keep=$8 keeps=$9
export PHONE_BROWSER=${10}
exec 3<&0
while IFS= read -r line <&3 && [ "$line" ]; do printf '%s\n' "$line"; done > config
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:secp384r1 -sha384 -days 2 -nodes \
  -keyout key.pem -out cert.pem -subj /CN=sprint-hub -addext "subjectAltName=IP:$ip" \
  2>/dev/null || exit 1

# Runs a command on the separate desktop. It finds nothing of the laptop's own: no Wayland, no
# Hyprland, no D-Bus (an open app would get the window, and Chromium would leave this unit).
run=$PWD
inside() (
  cd && umask 022
  exec env -u HYPRLAND_INSTANCE_SIGNATURE XDG_RUNTIME_DIR="$run" PATH="$run/bin:$PATH" \
    DBUS_SESSION_BUS_ADDRESS=disabled: MOZ_ENABLE_WAYLAND=1 \
    CHROME_USER_DATA_DIR="$PHONE_BROWSER/other" "$@"
)
windows() { timeout 1 swaymsg -s "$sock" -t get_tree -r 2>/dev/null | grep -o '"pid":' | wc -l; }
# Opens what one line of hubd asks for, and says if a window came.
open() {
  local id=${1%% *} before=$(windows) came=true gone=0 pid
  eval "set -- ${1#* }"
  inside uwsm-app -- "$@" >/dev/null 2>&1 & pid=$!
  for _ in {1..60}; do
    sleep 0.1
    [ "$(windows)" -gt "$before" ] && break
    kill -0 $pid 2>/dev/null || gone=$((gone + 1))
    [ $gone -gt 20 ] && came=false && break
  done
  printf '{"method":"app","params":{"id":"%s","window":%s}}\n' "$id" $came
}

desk=
if [ "$show" = apart ]; then
  mkdir -p bin "$PHONE_BROWSER"
  printf '%s' "$keep" > bin/keep && chmod 700 bin/keep
  for name in $keeps; do
    case $name in browser | zen-bin) ;; *) command -v "$name" >/dev/null || continue ;; esac
    ln bin/keep "bin/$name"
  done
  cat > sway.conf <<'END'
swaybg_command -
output HEADLESS-1 mode --custom 1600x720@60Hz
default_border none
workspace_layout tabbed
bindsym Mod4+Return exec xdg-terminal-exec --dir="$FOLDER"
bindsym Mod4+w kill
bindsym Mod4+Left focus left
bindsym Mod4+Right focus right
exec echo $WAYLAND_DISPLAY $DISPLAY $SWAYSOCK > "$XDG_RUNTIME_DIR/display"
END
  unset DISPLAY WAYLAND_DISPLAY
  FOLDER=${folder:-$HOME} WLR_BACKENDS=headless WLR_LIBINPUT_NO_DEVICES=1 \
    inside sway -c "$run/sway.conf" >&2 3<&- & desk=$!
  until [ -s display ]; do kill -0 $desk || exit 1; sleep 0.05; done
  read -r WAYLAND_DISPLAY DISPLAY sock < display
  export DISPLAY WAYLAND_DISPLAY=$run/$WAYLAND_DISPLAY
  output=HEADLESS-1
fi

# -R: a phone that resizes the screen can put it on top of another one (1609).
wayvnc -C config -S "$PWD/ctl" ${output:+-o "$output"} -R -L warning >&2 3<&- & vnc=$!
wayvncctl -S "$PWD/ctl" --wait --json event-receive 3<&- &

# logind waits for this one before the PC sleeps.
systemd-inhibit --what=sleep --mode=delay --who=sprint-hub --why="turns the screen share off" \
  bash -c 'grep -qm1 "PrepareForSleep (true" < <(gdbus monitor --system \
    --dest org.freedesktop.login1 --object-path /org/freedesktop/login1)
    kill -9 "$0"' $vnc 3<&- & nap=$!

# Closed without a click on it: shown again. It stays as long as the share does.
popup() {
  while [ "$(notify-send -a sprint-hub -u critical -p -A default="Turn off" "$title" "$text" |
    tee popup | tail -n1)" != default ]; do sleep 2; done
}
popup 3<&- & popup=$!

if [ "$show" = whole ]; then
  # Not in this unit: his browser goes on when the share ends.
  [ "$url" ] && uwsm-app -- xdg-open "$url" >&2 3<&- &
elif [ "$url" ]; then
  inside browser "$url" >/dev/null 2>&1 3<&- &
elif [ "$folder" ]; then
  inside xdg-terminal-exec --dir="$folder" >&2 3<&- &
fi

while IFS= read -r line <&3; do open "$line" 3<&- & done & hub=$!
wait -n $hub $vnc $nap $popup $desk
kill -9 $vnc 2>/dev/null
[ -s popup ] && timeout 2 gdbus call --session --dest org.freedesktop.Notifications \
  --object-path /org/freedesktop/Notifications \
  --method org.freedesktop.Notifications.CloseNotification "$(head -n1 popup)" >/dev/null 2>&1
# Nobody sees it any more. The apps get 2 seconds to close as if he closed them himself. Not only
# their windows: a browser writes its logins after that.
running() {
  for of in $(grep -lsz "^XDG_RUNTIME_DIR=$run\$" /proc/[0-9]*/environ); do
    cat "${of%environ}comm" 2>/dev/null
  done | grep -qvxE 'sway|swaybg|Xwayland'
}
if [ "$desk" ] && timeout 1 swaymsg -s "$sock" '[all] kill' >/dev/null 2>&1; then
  end=$((SECONDS + 2))
  while running && [ $SECONDS -le $end ]; do sleep 0.05; done
fi
exit 0
"""


class WayvncShare:
    """wayvnc over Tailscale; the phone shows it in AVNC (docs/decisions/0006)."""

    def __init__(self, slice_: str = "app.slice", port: int = 5900, browser: Path = BROWSER):
        """`browser`: where the browsers on the separate screen keep their profile."""
        self.slice, self.port, self.browser = slice_, port, browser
        self.env: list[str] = []  # more for systemd-run: tests give it stand-ins
        self.unit = ""
        self.process: asyncio.subprocess.Process | None = None
        self.reader: asyncio.Task | None = None
        self.opening: dict[str, asyncio.Future[bool]] = {}  # each app that is opened now

    def apps(self) -> list[App]:
        return apps.installed(session.env())

    async def check(self, app: App) -> None:
        if app.id in apps.ALWAYS or Path(app.argv[0]).name in KEEPS:
            return  # these stay on the separate screen, also when he has them open
        env = await asyncio.to_thread(session.env)
        try:
            clients = json.loads(await _run("hyprctl", "clients", "-j", env=env))
            classes = {str(c["class"]).casefold() for c in clients}
        except (OSError, TimeoutError, ValueError, KeyError, TypeError):
            classes = set()
        own = {app.id.removesuffix(".desktop").casefold(), app.window.casefold()} - {""}
        if own & classes or await asyncio.to_thread(apps.runs, app, self.unit):
            raise InvalidTransition(runs_already(app))

    async def open(self, app: App) -> None:
        line = shlex.join(app.argv)
        if (process := self.process) is None or "\n" in line:
            raise InvalidTransition(no_window(app))
        number = secrets.token_hex(4)
        self.opening[number] = done = asyncio.get_running_loop().create_future()
        try:
            process.stdin.write(f"{number} {line}\n".encode())
            await process.stdin.drain()
            came = await asyncio.wait_for(done, START)
        except (OSError, TimeoutError):
            came = False
        finally:
            del self.opening[number]
        if not came:
            raise InvalidTransition(no_window(app))

    async def start(self, look: Look, password: str, said: Callable[[int | None], None]) -> str:
        env = await asyncio.to_thread(session.env)
        needed = ["wayvnc", "openssl", "systemd-run", *(["sway"] if look.show == "apart" else [])]
        if missing := [name for name in needed if not shutil.which(name)]:
            raise InvalidTransition(f"{missing[0]} is not installed on the laptop")
        host = await self._address()
        output = await self._output(env) if look.show == "whole" else ""
        self.unit = f"hubscreen-{secrets.token_hex(4)}"
        args = [host, look.show, look.address or "", str(look.folder or ""), look.title, look.text]
        args += [output, KEEP, " ".join(KEEPS), str(self.browser)]
        self.process = await asyncio.create_subprocess_exec(
            *("systemd-run", "--user", "--pipe", "--wait", "--quiet", "--collect"),
            *(f"--slice={self.slice}", f"--unit={self.unit}.service", "--expand-environment=no"),
            *("-p", f"RuntimeDirectory={self.unit}", "-p", "RuntimeDirectoryMode=0700"),
            # In case hubd hangs: it ends the share itself just before.
            *("-p", f"RuntimeMaxSec={LONGEST.total_seconds() + 15:.0f}"),
            *("-p", "KillSignal=SIGKILL", *self.env),
            *("bash", "-c", SCRIPT, "hubscreen", *args),
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
        )
        config = {
            "use_relative_paths": "true",
            "address": host,
            "port": self.port,
            "enable_auth": "true",
            "username": USER,
            "password": password,
            "private_key_file": "key.pem",
            "certificate_file": "cert.pem",
        }
        try:
            lines = "".join(f"{k}={v}\n" for k, v in config.items())
            self.process.stdin.write(f"{lines}\n".encode())
            await self.process.stdin.drain()
            async with asyncio.timeout(START):
                # wayvnc answers here only after it listens.
                while b"wayvnc-startup" not in (line := await self.process.stdout.readline()):
                    if not line:
                        raise OSError("it ended at once")
        except (OSError, TimeoutError) as exc:
            await self.stop()
            log.warning("screen: did not start: %r", exc)
            raise InvalidTransition(
                "the screen share did not start: the log of hubd on the laptop says why"
            ) from exc
        except asyncio.CancelledError:
            self.process.stdin.close()
            raise
        self.reader = asyncio.create_task(self._events(self.process, self.unit, said))
        return f"{host}:{self.port}"

    async def stop(self) -> None:
        if (process := self.process) is None:
            return
        process.stdin.close()
        try:
            await asyncio.wait_for(process.wait(), 5)
        except TimeoutError:
            await _run("systemctl", "--user", "kill", "--signal=KILL", f"{self.unit}.service")
            await asyncio.wait_for(process.wait(), 5)  # raises: it is still on
        self.process = None

    async def _events(
        self, process: asyncio.subprocess.Process, unit: str, said: Callable[[int | None], None]
    ) -> None:
        """One viewer: the newest. A phone that lost its connection must get in again, while wayvnc
        can still take the old one for alive."""
        viewers: list[str] = []
        path = f"/run/user/{os.getuid()}/{unit}/ctl"
        while line := await process.stdout.readline():
            try:
                event = json.loads(line)
                method, viewer = event["method"], event.get("params", {}).get("id")
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if method == "app":
                if (done := self.opening.get(viewer)) and not done.done():
                    done.set_result(event["params"]["window"])
            elif method == "client-connected":
                try:
                    for old in viewers:
                        await _run("wayvncctl", "-S", path, "client-disconnect", old)
                except (OSError, TimeoutError):
                    log.exception("screen: two viewers, so it goes off")
                    process.stdin.close()
                viewers = [*viewers, viewer]
                said(len(viewers))
            elif method == "client-disconnected":
                viewers = [v for v in viewers if v != viewer]
                said(len(viewers))
        await process.wait()
        for done in self.opening.values():
            if not done.done():
                done.set_result(False)
        said(None)

    async def _address(self) -> str:
        """The PC's own Tailscale address: nothing else is ever listened on."""
        try:
            status = json.loads(await _run("tailscale", "status", "--json"))
            state, ips = status["BackendState"], status["Self"]["TailscaleIPs"] or []
        except (OSError, TimeoutError, ValueError, KeyError, TypeError):
            raise InvalidTransition("Tailscale does not run on the laptop") from None
        if state != "Running":
            raise InvalidTransition(f"Tailscale is not connected on the laptop ({state})")
        for ip in ips:
            if ipaddress.ip_address(ip) in TAILNET:
                return ip
        raise InvalidTransition("Tailscale gave the laptop no address")

    async def _output(self, env: dict[str, str]) -> str:
        """The screen Anis used last; empty: wayvnc takes the first one."""
        try:
            screens = json.loads(await _run("hyprctl", "monitors", "-j", env=env))
            return next((s["name"] for s in screens if s["focused"]), "")
        except (OSError, TimeoutError, ValueError, KeyError, TypeError):
            return ""


async def _run(*argv: str, env: dict[str, str] | None = None) -> bytes:
    process = await asyncio.create_subprocess_exec(
        *argv, env=env, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE
    )
    try:
        return (await asyncio.wait_for(process.communicate(), 5))[0]
    except TimeoutError:
        process.kill()
        raise


@dataclass
class On:
    project: str | None  # None, and no step: for an app, or for the whole screen as it is
    step: str | None
    show: Show
    until: datetime
    ends: float  # `hub.clock`
    secret: str
    apps: list[str] = field(default_factory=list)  # the ids opened on it, the last one last
    left: float | None = None  # `hub.clock` when the viewer left
    why: str = "it ended by itself, or Anis turned it off on the PC"  # that it went off


class Screen:
    """Turns the share on for a step's test or an app, and always off again."""

    def __init__(self, hub: Hub, share: Share):
        self.hub, self.share = hub, share
        self.on: On | None = None
        self.lock = asyncio.Lock()

    async def turn_on(self, project: str, step: str, show: Show, key: str) -> None:
        """To try a step. `key`: of the phone that asks; only it can read the password."""
        async with self.lock:
            if on := self.on:
                if (on.project, on.step, on.show) == (project, step, show):
                    return  # tapped twice: he goes on with the one that is on
                of = f"for step {on.step}" if on.step else "without a step"
                raise InvalidTransition(f"the screen is shared already, {of}")
            self.hub.entry(project, step)
            where = step_report.folder(self.hub.vault, project, step)
            if (test := step_report.test(where)) is None:
                raise InvalidTransition(f"the report of step {step} names nothing to test")
            address = test["text"] if test["opens"] else None
            folder = repo if (repo := self.hub.repo(project)) and repo.is_dir() else Path.home()
            await self._start(show, key, project, step, address, folder)

    async def whole(self, key: str) -> None:
        """The real screen as it is, for no step."""
        async with self.lock:
            if self.on and self.on.show == "whole":
                return
            await self._end("the whole screen comes instead")
            await self._start("whole", key)

    async def open(self, app_id: str, key: str) -> None:
        """An app of the PC on the separate screen: on the one that is on, or on a new one."""
        app = apps.pick(app_id, await asyncio.to_thread(self.share.apps))
        async with self.lock:
            await self.share.check(app)  # first: a refusal ends nothing
            if fresh := not (self.on and self.on.show == "apart"):
                await self._end("an app on the separate screen comes instead")
                await self._start("apart", key)
            on = self.on
        # Without the lock: it can take seconds, and turning it off must not wait for that.
        try:
            await self.share.open(app)
        except InvalidTransition:
            if fresh and self.on is on and not on.apps:
                await self.turn_off(f"{app.id} did not open on it")
            if self.on is not on or app.id not in on.apps:
                raise  # else it is there: many apps have one window only
        if self.on is on:
            on.apps.append(app.id)
            self._changed()

    async def _start(
        self,
        show: Show,
        key: str,
        project: str | None = None,
        step: str | None = None,
        address: str | None = None,
        folder: Path | None = None,
    ) -> None:
        """No step: nothing opens on it by itself."""
        until = self.hub.now().astimezone() + LONGEST
        ends = " That closes the apps on it." if show == "apart" else ""
        look = Look(
            show,
            address,
            folder,
            "Your phone sees this screen"
            if show == "whole"
            else "Your phone uses this PC, on a screen of its own",
            f"{f'Step {step}, until' if step else 'Until'} {until:%H:%M}. "
            f"Click here to turn it off.{ends}",
        )
        password = secrets.token_hex(16)
        new = On(project, step, show, until, self.hub.clock() + LONGEST.total_seconds(), "")
        at = await self.share.start(look, password, lambda n: self._said(new, n))
        host, _, port = at.rpartition(":")
        what = {"host": host, "port": int(port), "user": USER, "password": password}
        new.secret = seal(key, what | {"until": until.isoformat(timespec="seconds")})
        self.on = new
        log.warning("screen: on for %s %s (%s), until %s", project, step, show, until)
        self._changed()

    async def turn_off(self, why: str) -> None:
        async with self.lock:
            await self._end(why)

    async def _end(self, why: str) -> None:
        """With the lock."""
        if (on := self.on) is None:
            return
        on.why = why
        on.ends = self.hub.clock()  # when `stop` fails: still on, and tried again each tick
        await self.share.stop()
        self._off(on)

    def view(self) -> dict | None:
        """For the PC app. `None`: it is off."""
        if (on := self.on) is None:
            return None
        until = on.until.isoformat(timespec="seconds")
        of = {
            "project": on.project,
            "step": on.step,
            "app": on.apps[-1] if on.apps else None,
            "show": on.show,
        }
        return of | {"until": until}

    def apps(self) -> list[dict]:
        """For the phone: an id for `open`, and a name."""
        return [{"id": a.id, "name": a.name} for a in self.share.apps()]

    def for_phone(self) -> dict | None:
        return self.view() and {**self.view(), "secret": self.on.secret}

    def _said(self, of: On, viewers: int | None) -> None:
        if viewers is None:
            self._off(of)
        else:
            of.left = None if viewers else self.hub.clock()

    def _off(self, of: On) -> None:
        if self.on is not of:  # `stop` says it too
            return
        self.on = None
        log.warning("screen: off, %s", of.why)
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
