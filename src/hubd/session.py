"""The desktop session's environment, for the programs hubd starts (notify-send, the terminal)."""

import os
import subprocess
from pathlib import Path

# systemd starts hubd at login, before the compositor exists. Once it runs, the user manager
# holds WAYLAND_DISPLAY, HYPRLAND_INSTANCE_SIGNATURE and the rest (uwsm exports them there).
_MARKER = "WAYLAND_DISPLAY"


def env() -> dict[str, str]:
    """`os.environ`, plus what the user manager knows and this process lacks."""
    merged = dict(os.environ)
    if _MARKER in merged:
        return merged
    try:
        shown = subprocess.run(
            ["systemctl", "--user", "show-environment"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return merged  # no systemd: nothing more to learn
    for line in shown.splitlines():
        key, sep, value = line.partition("=")
        if sep and key not in merged:
            merged[key] = value
    return merged


# Each account's own `CLAUDE_CONFIG_DIR`, from `accounts` in hub.toml (`use`). `claude`, the default
# login in ~/.claude, needs none and is not in it.
CONFIG_DIRS = {name: Path.home() / f".claude-{name}" for name in ("personal", "backup")}


def use(folders: dict[str, str], home: Path) -> None:
    """The accounts are these from now on: name -> folder, `~/` is in `home`."""
    global CONFIG_DIRS
    CONFIG_DIRS = {
        name: home / folder[2:] if folder.startswith("~/") else Path(folder)
        for name, folder in folders.items()
        if name != "claude"
    }


def config_dir(account: str) -> Path | None:
    """The account's own `CLAUDE_CONFIG_DIR`, None for the default login."""
    return CONFIG_DIRS.get(account)


def homes(home: Path | None = None) -> dict[str, Path]:
    """Where each account keeps its files."""
    return {"claude": (home or Path.home()) / ".claude", **CONFIG_DIRS}


def unknown(account: str) -> str | None:
    """Why nothing can run in this account: it is not in the list. None: it is."""
    if account in homes():
        return None
    return f"there is no account {account} in hub.toml: pick another one, or add it again"


def account_env(account: str) -> dict[str, str]:
    """What a Claude process of this project's account needs on top of its environment."""
    if why := unknown(account):
        raise LookupError(why)  # never the default login instead
    return {"CLAUDE_CONFIG_DIR": str(d)} if (d := config_dir(account)) else {}
