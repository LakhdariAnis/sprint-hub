"""`hubd doctor`: check the Claude Code setup and theme hubd depends on. One ✔/✘ line per check."""

import os
import shutil
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from hubd import fence, install, phone_inbox, room, service, syncthing, theme
from hubd.model import State
from hubd.runners import claude
from hubd.settings import load_current, load_settings
from hubd.vault import load_vault, vault_path

RESTART = "systemctl --user restart syncthing"  # it watches every folder again
WARNING = "warning:"  # a line that is not a failure, but is not fine either


def _run(*argv: str) -> str:
    return subprocess.run(argv, capture_output=True, text=True, timeout=10, check=True).stdout


def checks(settings: Path = install.SETTINGS) -> list[tuple[bool, str]]:
    exe = shutil.which("claude")
    if exe is None:
        return [(False, "claude not on PATH"), *_hook(settings)]
    results = [(True, f"claude at {exe}")]
    try:
        results.append((True, f"version {_run(exe, '--version').strip()}"))
        help_text = _run(exe, "--help")
    except (OSError, subprocess.SubprocessError) as exc:
        return [*results, (False, f"claude does not run: {exc}"), *_hook(settings)]
    for flag in (claude.MODEL, claude.SESSION_ID, claude.RESUME):
        found = flag in help_text.split()
        results.append((found, f"flag {flag} {'in' if found else 'missing from'} claude --help"))
    found = claude.REMOTE_CONTROL in help_text.split()
    results.append(
        (True, "flag --remote-control in claude --help")
        if found
        else (False, "flag --remote-control missing from claude --help: update claude")
    )
    return [*results, *_hook(settings)]


def _hook(settings: Path) -> list[tuple[bool, str]]:
    problems = [(event, install.hook_problem(settings, event)) for event in install.EVENTS]
    if (first := problems[0][1]) and first.startswith("cannot read"):
        return [(False, first)]  # one unreadable file, one line
    return [(not p, p or f"{event} hook installed") for event, p in problems]


def _theme(path: Path) -> tuple[bool, str]:
    if path.is_file():
        return True, f"theme at {path}"
    return False, f"theme {path} not found: the app uses its default colours"


def _graphify() -> tuple[bool, str]:
    """Not a failure when missing: the code graph is opt-in per project (ADR 0004)."""
    exe = shutil.which("graphify")
    if exe is None:
        return True, f"{WARNING} graphify not on PATH: project graphs cannot be built"
    try:
        return True, f"{_run(exe, '--version').strip()} at {exe}"
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"graphify does not run: {exc}"


def _ffmpeg() -> tuple[bool, str]:
    """Not a failure when missing: only a report's big videos need it (1105)."""
    if exe := shutil.which("ffmpeg"):
        return True, f"ffmpeg at {exe}"
    return True, f"{WARNING} ffmpeg not on PATH: videos in step reports are not made smaller"


def _pandoc() -> tuple[bool, str]:
    """Not a failure when missing: only `open in browser` on a report needs it (1704)."""
    if exe := shutil.which("pandoc"):
        return True, f"pandoc at {exe}"
    return True, f"{WARNING} pandoc not on PATH: reports cannot be opened in the browser"


def _fence(vault: Path) -> tuple[bool, str]:
    """Not a failure when missing: runs start without it too (1401)."""
    if why := fence.problem():
        return True, f"{WARNING} runs have no RAM limit: {why}"
    small, medium, big = (f"{room.limit(size):g}" for size in room.SIZES.values())
    together = room.together(load_current(vault / "hub.toml").settings.runs_ram_gb)
    return True, (
        f"runs have a RAM limit: {small}, {medium} or {big} GB by the step's size, "
        f"{together:g} GB together"
    )


def _terminal(vault: Path) -> tuple[bool, str]:
    try:
        exe = load_settings(vault / "hub.toml").terminal[0]
    except (OSError, ValueError, IndexError) as exc:
        return False, f"cannot read the terminal from {vault / 'hub.toml'}: {exc}"
    found = shutil.which(exe)
    return (True, f"terminal at {found}") if found else (False, f"terminal {exe} not on PATH")


def _commands(vault: Path) -> list[tuple[bool, str]]:
    """Per project: every todo step needs its command, or its start is refused."""
    index = load_vault(vault)
    results = []
    for name, project in index.projects.items():
        todo = [
            e.step.step
            for e in index.steps
            if e.project == name and e.step.state == State.todo and e.step.by == "claude"
        ]
        commands = vault / project.repo / ".claude" / "commands" if project.repo else None
        if not todo or commands is None:
            continue
        missing = [s for s in todo if not (commands / f"sprint-{s}.md").is_file()]
        if missing:
            results.append((False, f"{name}: no command in {commands} for {', '.join(missing)}"))
        else:
            results.append((True, f"{name}: command for each of {len(todo)} todo steps"))
    return results


def _workspaces(vault: Path) -> list[tuple[bool, str]]:
    """Per project with a workspace: `hyprctl` found or not. A shared number warns."""
    projects = {n: p.workspace for n, p in load_vault(vault).projects.items() if p.workspace}
    hypr = shutil.which("hyprctl") is not None
    results = [
        (True, f"{name}: runs open on workspace {n}")
        if hypr
        else (
            False,
            f"{name}: workspace {n} needs hyprctl on PATH (Hyprland); its runs open anywhere",
        )
        for name, n in projects.items()
    ]
    for n in sorted(set(projects.values())):
        names = [name for name, w in projects.items() if w == n]
        if len(names) > 1:  # not a failure: the windows just tile together
            results.append((True, f"{WARNING} workspace {n} is shared by {', '.join(names)}"))
    return results


def _syncthing(
    vault: Path,
    fetch: Callable[[], dict] = syncthing.fetch,
    exe: str | None = None,
    late: Callable[[Path, float], list[str]] = syncthing.late_chats,
) -> list[tuple[bool, str]]:
    """Opt-in like graphify: no Syncthing is one hint, not a failure (the demo has none)."""
    exe = exe or shutil.which("syncthing")
    if exe is None:
        return [(True, f"{WARNING} syncthing not on PATH: the vault is not synced (docs/phone.md)")]
    try:
        info = fetch()
    except syncthing.Unreachable:
        return [(False, "syncthing is not running: systemctl --user enable --now syncthing")]
    results = [(True, f"syncthing at {exe}, running")]
    ids = info["folders"].get(os.path.normpath(vault))
    if ids is None:
        results.append((False, f"{vault} is not a Syncthing folder: add it (docs/phone.md)"))
    else:
        for device in (d for d in ids if d != info["me"]):
            name = info["devices"].get(device) or ""
            results.append(
                (bool(name), f"shared with {name or 'a device with no name'} ({device[:7]})")
            )
        if not any(d != info["me"] for d in ids):
            results.append((True, f"{WARNING} {vault} is shared with no other device"))
        results += _late_chats(vault, late)
    stignore = vault / ".stignore"
    if not stignore.is_file():
        results.append((False, f"no {stignore}: run hubd doctor --fix"))
    elif missing := syncthing.missing_ignores(vault):
        results.append((False, f"{stignore} misses {', '.join(missing)}: run hubd doctor --fix"))
    else:
        results.append((True, f".stignore at {stignore}"))
    return results


def _late_chats(vault: Path, late: Callable[[Path, float], list[str]]) -> list[tuple[bool, str]]:
    """Chats the phone does not get (1305); no line when there is none."""
    try:
        if not (names := late(vault, time.time())):
            return []
    except syncthing.Unreachable as exc:
        return [(False, f"syncthing did not say which chats it has: {exc}")]
    some = ", ".join(names[:3]) + (f" and {len(names) - 3} more" if len(names) > 3 else "")
    return [
        (
            False,
            f"syncthing has an old copy of {len(names)} chat(s), over a minute behind: {some}. "
            f"Run {RESTART}",
        )
    ]


def _phone(vault: Path, key: Path | None = None) -> list[tuple[bool, str]]:
    """Nothing unless `phone = true`: the key, who can read the keys, taps nobody acted on."""
    try:
        if not load_settings(vault / "hub.toml").phone:
            return []
    except (OSError, ValueError):
        return []  # the terminal line says why hub.toml is not read
    key = key or phone_inbox.KEY
    results = [
        (True, f"phone paired, key at {key}")
        if phone_inbox.load_key(key)
        else (False, "phone is on but there is no key: run hubd phone pair")
    ]
    # The pairing key, and the APK's signing key and its password (scripts/release-apk.sh).
    for path in (key, key.with_name("apk.p12"), key.with_name("apk.pass")):
        if path.is_file() and path.stat().st_mode & 0o077:
            results.append((False, f"others can read {path}: chmod 600 {path}"))
    old, hour_ago = 0, time.time() - 3600
    for tap in (vault / "phone" / "inbox").glob("*.json"):
        try:
            old += not tap.name.startswith(".") and tap.stat().st_mtime < hour_ago
        except OSError:
            pass  # hubd just removed it
    if old:
        results.append(
            (False, f"{old} file(s) in phone/inbox older than an hour: is hubd running?")
        )
    return results


def fix_for(text: str) -> str | None:
    """The command that fixes a failed line, when there is one."""
    if RESTART in text:
        return RESTART
    if "run hubd phone pair" in text:
        return "uv run hubd phone pair"
    if "run hubd doctor --fix" in text:
        return "uv run hubd doctor --fix"
    return "uv run hubd install-hook" if "run hubd install-hook" in text else None


def report(
    vault: Path, settings: Path = install.SETTINGS, theme_file: Path = theme.OMARCHY
) -> list[dict]:
    """Every check as `{ok, text, fix}`; `hubd doctor` and `GET /doctor` share it."""
    results = [
        *checks(settings),
        _theme(theme_file),
        _graphify(),
        _ffmpeg(),
        _pandoc(),
        _terminal(vault),
        _fence(vault),
        *_commands(vault),
        *_workspaces(vault),
        *_syncthing(vault),
        *_phone(vault),
    ]
    return [{"ok": ok, "text": text, "fix": None if ok else fix_for(text)} for ok, text in results]


def main(
    settings: Path = install.SETTINGS,
    theme_file: Path = theme.OMARCHY,
    service_state: Callable[[], str] | None = None,
    fix: bool = False,
) -> int:
    if fix and syncthing.ensure_stignore(vault_path()):
        print(f"wrote {vault_path() / '.stignore'}")
    results = report(vault_path(), settings, theme_file)
    for r in results:
        mark = "⚠" if r["text"].startswith(WARNING) else "✔" if r["ok"] else "✘"
        print(f"{mark} {r['text']}")
    # Info, not a check: hubd also runs without the service (bin/sprint-hub-app starts it).
    print(f"ℹ hubd service: {(service_state or service.state)()}")
    return 0 if all(r["ok"] for r in results) else 1
