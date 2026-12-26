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


PERSONAL = Path.home() / ".claude-personal"
BACKUP = Path.home() / ".claude-backup"
CONFIG_DIRS = {"personal": PERSONAL, "backup": BACKUP}  # `claude`: the default ~/.claude


def config_dir(account: str) -> Path | None:
    """The account's own `CLAUDE_CONFIG_DIR`, None for the default login."""
    return CONFIG_DIRS.get(account)


def homes() -> dict[str, Path]:
    """Where each account keeps its files."""
    return {"claude": Path.home() / ".claude", **CONFIG_DIRS}


def account_env(account: str) -> dict[str, str]:
    """What a Claude process of this project's account needs on top of its environment."""
    return {"CLAUDE_CONFIG_DIR": str(d)} if (d := config_dir(account)) else {}
