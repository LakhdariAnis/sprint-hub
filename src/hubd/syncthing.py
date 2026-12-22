"""Syncthing, the one place hubd talks to it: the REST config call, `.stignore`, conflict copies."""

import json
import os
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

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
// Chat logs can be big or private. Remove the // to keep them off the phone.
// /chats/
"""


# What must be there: an app on the phone could write a `hub.toml` with its own `terminal`.
NEEDED = ("/phone/**.tmp", "/hub.toml")


class Unreachable(Exception):
    """Syncthing is installed but its REST API does not answer."""


def fetch(config_dirs: list[Path] = CONFIG_DIRS) -> dict:
    """`{"me": id, "devices": {id: name}, "folders": {path: [ids]}}` from the running Syncthing.

    The key and the address come from `config.xml`. Raises Unreachable, never anything else.
    """
    try:
        gui = next(
            ET.parse(d / "config.xml").getroot().find("gui")
            for d in config_dirs
            if (d / "config.xml").is_file()
        )
        key = gui.findtext("apikey", "")
        address = gui.findtext("address", "127.0.0.1:8384")
        tls = gui.get("tls") == "true"
        base = f"http{'s' if tls else ''}://{address}"

        def get(path: str) -> dict:
            request = urllib.request.Request(base + path, headers={"X-API-Key": key})
            with urllib.request.urlopen(request, timeout=5) as response:  # noqa: S310
                return json.load(response)

        config, status = get("/rest/config"), get("/rest/system/status")
        return {
            "me": status["myID"],
            "devices": {d["deviceID"]: d.get("name", "") for d in config["devices"]},
            "folders": {
                os.path.normpath(os.path.expanduser(f["path"])): [
                    d["deviceID"] for d in f["devices"]
                ]
                for f in config["folders"]
            },
        }
    except (StopIteration, AttributeError, KeyError, OSError, ValueError, ET.ParseError) as exc:
        # StopIteration / AttributeError: no config.xml or no <gui>. ssl and URL errors are OSError.
        raise Unreachable(str(exc) or type(exc).__name__) from None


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
