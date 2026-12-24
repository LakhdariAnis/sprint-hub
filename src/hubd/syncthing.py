"""Syncthing, the one place hubd talks to it: the REST config call, `.stignore`, conflict copies."""

import json
import os
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from datetime import datetime
from pathlib import Path
from typing import Any

CONFIG_DIRS = [
    Path("~/.local/state/syncthing").expanduser(),
    Path("~/.config/syncthing").expanduser(),
]
STIGNORE = """\
// Written by hubd. Obsidian rewrites its window layout on every open: never sync that.
.obsidian/workspace*
// Half-written files of the phone app: it renames them when they are whole.
/phone/**.tmp
// Holds a command that hubd runs: it never comes from another device.
/hub.toml
// What Claude made for Anis: hubd copies what may go to /phone/files.
/projects/*/reports/*/files
/chats/scratch/files
// Chat logs can be big or private. Remove the // to keep them off the phone.
// /chats/
"""


# What must be there: an app on the phone could write a `hub.toml` with its own `terminal`.
# The files Claude made: without their lines the big ones and the internship's would go too.
NEEDED = ("/phone/**.tmp", "/hub.toml", "/projects/*/reports/*/files", "/chats/scratch/files")
LATE = 60  # seconds Syncthing gets to notice a change; its watcher waits 10


class Unreachable(Exception):
    """Syncthing is installed but its REST API does not answer."""


@contextmanager
def _api(config_dirs: list[Path]) -> Iterator[Callable[[str], Any]]:
    """GET on the running Syncthing's REST API; the key and the address come from `config.xml`.
    Raises Unreachable, never anything else, also for an answer that is not as expected."""
    try:
        found = [d / "config.xml" for d in config_dirs if (d / "config.xml").is_file()]
        gui = ET.parse(found[0]).getroot().find("gui")
        key = gui.findtext("apikey", "")
        address = gui.findtext("address", "127.0.0.1:8384")
        tls = gui.get("tls") == "true"
        base = f"http{'s' if tls else ''}://{address}"

        def get(path: str) -> Any:
            request = urllib.request.Request(base + path, headers={"X-API-Key": key})
            with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
                return json.load(response)

        yield get
    except (LookupError, TypeError, AttributeError, OSError, ValueError, ET.ParseError) as exc:
        # LookupError / AttributeError: no config.xml or no <gui>. ssl and URL errors are OSError.
        raise Unreachable(str(exc) or type(exc).__name__) from None


def _path(folder: dict) -> str:
    return os.path.normpath(os.path.expanduser(folder["path"]))


def fetch(config_dirs: list[Path] = CONFIG_DIRS) -> dict:
    """`{"me": id, "devices": {id: name}, "folders": {path: [ids]}}` from the running Syncthing.
    Raises Unreachable."""
    with _api(config_dirs) as get:
        config, status = get("/rest/config"), get("/rest/system/status")
        return {
            "me": status["myID"],
            "devices": {d["deviceID"]: d.get("name", "") for d in config["devices"]},
            "folders": {_path(f): [d["deviceID"] for d in f["devices"]] for f in config["folders"]},
        }


def late_chats(vault: Path, now: float, config_dirs: list[Path] = CONFIG_DIRS) -> list[str]:
    """The phone's chat files that changed over `LATE` seconds ago and that Syncthing still has an
    older copy of, or none: it does not watch their folder. `chats/<project>/<step>.json` or
    `free-chats/<chat>.json`.
    Raises Unreachable.

    shortcut: a chat that changed less than `LATE` ago is not judged, so one that Claude writes in
    all the time shows up at its first quiet minute. Remember the times between two looks if hubd
    ever checks this by itself."""
    changed = {}
    phone = vault / "phone"
    for path in [*phone.glob("chats/*/*.json"), *phone.glob("free-chats/*.json")]:
        with suppress(OSError):  # hubd just removed it
            if now - (at := path.stat().st_mtime) > LATE:
                changed[str(path.relative_to(phone))] = at
    if not changed:
        return []
    with _api(config_dirs) as get:
        ids = {_path(f): f["id"] for f in get("/rest/config")["folders"]}
        folder = ids[os.path.normpath(vault)]
        query = urllib.parse.urlencode({"folder": folder, "prefix": "phone"})
        has = dict(_files(get(f"/rest/db/browse?{query}")))
    # A second apart is the same: the two do not keep the same fractions.
    return sorted(name for name, at in changed.items() if at - has.get(name, 0.0) > 1)


def _files(tree: list[dict], above: str = "") -> Iterator[tuple[str, float]]:
    """Each file below a folder as `/rest/db/browse` gives it, and when it changed."""
    for item in tree:
        name = above + item["name"]
        yield from _files(item.get("children", []), f"{name}/")
        yield name, datetime.fromisoformat(item["modTime"]).timestamp() if "modTime" in item else 0


def missing_ignores(vault: Path) -> list[str]:
    lines = (vault / ".stignore").read_text(errors="replace").splitlines()
    return [n for n in NEEDED if n not in lines]


def ensure_stignore(vault: Path) -> bool:
    """Write `.stignore` if missing, else add the `NEEDED` lines; True when written. Nothing else in
    an existing file is changed."""
    path = vault / ".stignore"
    try:
        with path.open("x") as f:
            f.write(STIGNORE)
    except FileExistsError:
        if not (missing := missing_ignores(vault)):
            return False
        with path.open("a") as f:
            f.write("\n" + "\n".join(missing) + "\n")
    return True


def conflicts(vault: Path) -> list[str]:
    """Vault-relative paths of Syncthing's conflict copies. Nothing merges or deletes them."""
    found = []
    for folder, names, files in vault.walk():
        names[:] = [n for n in names if n not in (".trash", ".git")]  # not walked at all
        found += [folder / f for f in files if ".sync-conflict-" in f]
    return sorted(str(p.relative_to(vault)) for p in found)
