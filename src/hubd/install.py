"""`hubd install-hook` / `uninstall-hook`: the hubd hook in Claude's settings, on seven events."""

import difflib
import json
import shlex
import sys
from collections.abc import Callable
from pathlib import Path

from hubd import session
from hubd.vault import _write_atomic

SETTINGS = Path.home() / ".claude" / "settings.json"
EVENT = "SessionEnd"  # the one a run needs: it ends the run
# shortcut: pins the hook to this venv's python, run install-hook again if the venv moves.
COMMAND = f"{shlex.quote(sys.executable)} -m hubd.hook"
_RUN = {"type": "command", "command": COMMAND}
# Stays while the chat is open; it ends with Claude, or when a newer one starts (`hubd.hook`).
# The timeout holds for `asyncRewake` hooks: 7 days.
_LISTEN = {
    "type": "command",
    "command": f"{COMMAND} listen",
    "asyncRewake": True,
    "timeout": 7 * 24 * 3600,
}
# After every round of tools of every session: 2 ms when it is not a hub run, 65 ms when it is.
_BATCH = {"type": "command", "command": f'[ -z "$HUB_RUN" ] || {COMMAND}'}
# Stays beside a permission prompt until it is answered, here or on the phone (1510).
_PERMIT = {"type": "command", "command": COMMAND, "timeout": 7 * 24 * 3600}
# Does nothing (`:`) and holds nothing up. With a hook on this event Claude writes its message to
# the session file before it asks, so the phone has the reason too (docs/permission-hook.md).
_FLUSH = {"type": "command", "command": f": {COMMAND}", "async": True}
HANDLERS = {
    EVENT: [_RUN],
    "Stop": [_RUN, _LISTEN],
    "Notification": [_RUN],
    "SessionStart": [_LISTEN],
    "PostToolBatch": [_BATCH],
    "PermissionRequest": [_PERMIT],
    "PreToolUse": [_FLUSH],
}
EVENTS = tuple(HANDLERS)
OPTIONAL = ("PermissionRequest", "PreToolUse")  # without them only the questions stay here


def is_ours(handler: dict) -> bool:
    return str(handler.get("command", "")).endswith(("-m hubd.hook", "-m hubd.hook listen"))


def installed(settings: dict, event: str = EVENT) -> bool:
    groups = settings.get("hooks", {}).get(event, [])
    return any(is_ours(h) for g in groups for h in g.get("hooks", []))


def hook_problem(path: Path = SETTINGS, event: str = EVENT) -> str | None:
    """Why hubd will not hear `event`; None when the hook is installed with this python.

    The default, SessionEnd, is the one a run needs; doctor asks for each of `EVENTS`.
    """
    try:
        data = json.loads(path.read_text()) if path.exists() else {}
    except (OSError, ValueError) as exc:
        return f"cannot read {path}: {exc}"
    groups = data.get("hooks", {}).get(event, [])
    commands = [h.get("command") for g in groups for h in g.get("hooks", []) if is_ours(h)]
    wanted = [h["command"] for h in HANDLERS[event]]
    if all(c in commands for c in wanted):
        return None
    if any(c in commands for c in wanted):
        return f"{event} hook is an older one: run hubd install-hook"
    if commands:
        return f"{event} hook points to another python: run hubd install-hook"
    return f"{event} hook missing: run hubd install-hook"


def with_hook(settings: dict) -> dict:
    new = uninstalled(settings)  # replaces an old entry, e.g. from another venv
    for event, handlers in HANDLERS.items():
        group = {"hooks": [dict(h) for h in handlers]}
        new.setdefault("hooks", {}).setdefault(event, []).append(group)
    return new


def uninstalled(settings: dict) -> dict:
    new = json.loads(json.dumps(settings))
    hooks = new.get("hooks", {})
    for event in EVENTS:
        groups = []
        for group in hooks.get(event, []):
            group["hooks"] = [h for h in group.get("hooks", []) if not is_ours(h)]
            if group["hooks"]:
                groups.append(group)
        if groups:
            hooks[event] = groups
        else:
            hooks.pop(event, None)
    if "hooks" in new and not hooks:
        del new["hooks"]
    return new


def confirm_write(path: Path, old: str, new: str, ask: Callable[[str], str] = input) -> bool:
    """Show the diff of `path`, ask y/N."""
    sys.stdout.writelines(
        difflib.unified_diff(
            old.splitlines(keepends=True), new.splitlines(keepends=True), str(path), str(path)
        )
    )
    try:
        answer = ask(f"Write {path}? [y/N] ")
    except EOFError:  # no terminal to ask: treat as no
        answer = ""
    if answer.strip().lower() != "y":
        print("nothing written")
        return False
    return True


def write(path: Path, settings: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text("{}\n")  # _write_atomic copies the mode of an existing file
    _write_atomic(path, (json.dumps(settings, indent=2) + "\n").encode())


def change(
    edit: Callable[[dict], dict],
    path: Path = SETTINGS,
    ask: Callable[[str], str] = input,
) -> int:
    """Show the diff of `path`, ask, then write. Nothing to change = nothing asked."""
    text = path.read_text() if path.exists() else "{}\n"
    old = json.loads(text)
    new = edit(old)
    if new == old:
        print(f"{path}: already up to date")
        return 0
    new_text = json.dumps(new, indent=2) + "\n"
    if not confirm_write(path, text, new_text, ask):
        return 1
    write(path, new)
    print(f"{path}: written")
    return 0


def change_all(edit: Callable[[dict], dict], ask: Callable[[str], str] = input) -> int:
    """`change` for each login that is there: every one has its own settings.json."""
    own = [d for d in session.CONFIG_DIRS.values() if d.is_dir()]
    return max(change(edit, path, ask) for path in [SETTINGS, *(d / "settings.json" for d in own)])
