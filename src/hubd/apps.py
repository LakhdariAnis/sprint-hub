"""The apps of this PC that the phone can open (1701), from the installed `.desktop` files."""

import configparser
import logging
import os
import re
import shlex
import shutil
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from hubd.states import InvalidTransition

log = logging.getLogger(__name__)

MOST = 60
NAME = 60  # characters


@dataclass(frozen=True)
class App:
    id: str  # `obsidian.desktop`; the three of `ALWAYS` have no ending
    name: str
    argv: tuple[str, ...]
    window: str = ""  # the class its windows say they have
    system: bool = False  # a tool for the PC itself: the first to go when there are too many


# Always there, not in the list. `browser` is made by `screen.py`, on its own desktop.
ALWAYS = {
    "files": App("files", "Files", ("xdg-open", str(Path.home()))),
    "browser": App("browser", "Browser", ("browser",)),
    "terminal": App("terminal", "Terminal", ("xdg-terminal-exec", f"--dir={Path.home()}")),
}


def installed(env: Mapping[str, str]) -> list[App]:
    """Those with a window of their own, by name. `env`: of the desktop session."""
    found: dict[str, App | None] = {}
    for folder in _folders(env):
        for path in sorted(folder.rglob("*.desktop")):
            app_id = "-".join(path.relative_to(folder).parts)
            if app_id not in found:  # the first folder wins, also when it hides the app
                found[app_id] = _read(path, app_id, env)

    def by_name(app: App) -> tuple[str, str]:
        return app.name.casefold(), app.id

    apps = sorted((a for a in found.values() if a), key=lambda a: (a.system, *by_name(a)))
    if left := apps[MOST:]:
        log.debug("apps: the phone does not get %s", ", ".join(a.id for a in left))
    return sorted(apps[:MOST], key=by_name)


def find(app_id: str, env: Mapping[str, str]) -> App | None:
    """The app of the entry `app_id` (`zen.desktop`), from the folder that wins."""
    path = next((p for f in _folders(env) if (p := f / app_id).is_file()), None)
    return _read(path, app_id, env) if path else None


def _folders(env: Mapping[str, str]) -> list[Path]:
    home = env.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    folders = [home, *(env.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    return [Path(f) / "applications" for f in folders if f]


def pick(app_id: str, apps: list[App]) -> App:
    """The app of an id from the phone: one that hubd lists itself, nothing else."""
    if app := ALWAYS.get(app_id) or next((a for a in apps if a.id == app_id), None):
        return app
    raise InvalidTransition("the laptop does not have this app")


def runs(app: App, unit: str = "") -> bool:
    """Does it run already? Then it would open its window there. Not counted: what runs in the
    systemd unit `unit`. Goes by names, so an app whose program is called otherwise is missed."""
    name = app.argv[-1] if Path(app.argv[0]).name == "env" else app.argv[0]
    name = Path(name).name
    own = str(Path.home())
    for folder in Path("/proc").glob("[0-9]*"):
        try:
            if folder.stat().st_uid != os.getuid():
                continue
            words = (folder / "cmdline").read_bytes().decode(errors="replace").split("\0")
            if unit and unit in (folder / "cgroup").read_text():
                continue
        except OSError:  # it ended
            continue
        # The program, and the script or the app folder that an interpreter got.
        for word in [words[0], *[w for w in words[1:] if not w.startswith("-")][:1]]:
            path = Path(word.removesuffix(" (deleted)"))
            system = path.is_absolute() and not word.startswith(own)
            if path.name == name or (system and name in path.parts):
                return True
    return False


def _read(path: Path, app_id: str, env: Mapping[str, str]) -> App | None:
    """None: broken, hidden, or without a window of its own."""
    file = configparser.RawConfigParser(
        strict=False, delimiters=("=",), comment_prefixes=("#",), interpolation=None
    )
    try:
        file.read_string(path.read_text())
        entry = file["Desktop Entry"]
        argv = _argv(entry.get("Exec", ""))
    except (OSError, ValueError, KeyError, configparser.Error):
        return None
    desktops = set(env.get("XDG_CURRENT_DESKTOP", "").split(":"))

    def words(key: str) -> set[str]:
        return {w for w in entry.get(key, "").split(";") if w}

    def there(program: str) -> bool:
        return bool(shutil.which(program, path=env.get("PATH")))

    name = " ".join(entry.get("Name", "").split())[:NAME]
    if (
        entry.get("Type") != "Application"
        or any(entry.get(key) == "true" for key in ("NoDisplay", "Hidden", "Terminal"))
        or "TerminalEmulator" in words("Categories")  # `terminal` is there for them
        or (words("OnlyShowIn") and not words("OnlyShowIn") & desktops)
        or words("NotShowIn") & desktops
        or not (name and argv and there(argv[0]) and there(entry.get("TryExec") or argv[0]))
    ):
        return None
    system = bool(words("Categories") & {"System", "Settings"})
    return App(app_id, name, argv, entry.get("StartupWMClass", ""), system)


def _argv(line: str) -> tuple[str, ...]:
    """`Exec` without the places for a file (`%U`): the phone names none."""
    parts = [re.sub(r"%(.)", lambda m: "%" * (m[1] == "%"), p) for p in shlex.split(line)]
    return tuple(p for p in parts if p)
