"""Open a report as a page in the browser Anis has open, and go there (1704)."""

import hashlib
import json
import shlex
import subprocess
from pathlib import Path

from hubd import apps, report_page, session
from hubd.runners.base import Unavailable

PAGES = Path.home() / ".cache" / "sprint-hub" / "pages"
NONE_OPEN = "1"  # the workspace a browser starts on when none is open
_ROUTER = "omarchy-browser.desktop"  # only hands links on to the real default
_ASK = (
    ["omarchy-cmd-default-browser"],
    ["xdg-settings", "get", "default-web-browser"],
    ["xdg-mime", "query", "default", "x-scheme-handler/http"],
)


def open_report(text: str, base: Path, title: str) -> None:
    """Write the page of `text` and show it. Raises `Unavailable` with the reason in one line."""
    try:
        new = report_page.render(text, base, title)
        PAGES.mkdir(mode=0o700, parents=True, exist_ok=True)
        page = PAGES / f"{hashlib.sha256(str(base).encode()).hexdigest()[:16]}.html"
        same = page.is_file() and page.read_text() == new
        page.write_text(new)
        _show(page.as_uri(), title, same, session.env())
    except (OSError, subprocess.SubprocessError) as exc:
        raise Unavailable(str(exc)) from exc


def _default(env: dict[str, str]) -> apps.App:
    # Without the desktop's name the tools skip its own list, which names the router.
    for argv in _ASK:
        try:
            out = subprocess.run(
                argv, capture_output=True, text=True, timeout=10,
                env=env if argv[0].startswith("omarchy") else env | {"XDG_CURRENT_DESKTOP": ""},
            ).stdout.strip()  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            continue
        if out and out != _ROUTER and (app := apps.find(out, env)):
            return app
    raise Unavailable("no default browser found")


def _classes(app: apps.App) -> set[str]:
    """The window classes the browser may have: its entry's, else a guess from its names."""
    program = Path(app.argv[0]).name
    short = program.removesuffix("-bin").removesuffix("-stable").removesuffix("-browser")
    names = (app.window, app.id.removesuffix(".desktop"), program, short)
    return {n.casefold() for n in names if n}


def _windows(env: dict[str, str]) -> list[dict] | None:
    """Every window, the last focused first; None without Hyprland."""
    try:
        out = subprocess.run(
            ["hyprctl", "clients", "-j"], capture_output=True, text=True, timeout=5, env=env
        ).stdout
        return sorted(json.loads(out), key=lambda c: c["focusHistoryID"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError):
        return None


def _dispatch(what: str, env: dict[str, str]) -> None:
    done = subprocess.run(
        ["hyprctl", "dispatch", what], capture_output=True, text=True, timeout=5, env=env
    )
    if done.stdout.strip() != "ok":  # it exits 0 also when it refuses
        raise Unavailable(f"hyprctl said {done.stdout.strip() or done.stderr.strip() or 'nothing'}")


def _show(url: str, title: str, same: bool, env: dict[str, str]) -> None:
    app = _default(env)
    argv = [*app.argv, url]
    if (windows := _windows(env)) is None:
        # shortcut: without Hyprland the browser is hubd's child and ends with a restart of hubd.
        subprocess.Popen(argv, env=env, start_new_session=True)
        return
    names = _classes(app)
    mine = [c for c in windows if str(c.get("class", "")).casefold() in names]
    # A browser cannot be told to reuse a tab. If this very page is the tab on show, go there only.
    shown = next((c for c in mine if f"{c.get('title')} ".startswith(f"{title} ")), None)
    there = (shown if same else None) or next(iter(mine), None)
    if there:
        # The window first: the browser gives the new tab to the one focused last.
        _dispatch(f'hl.dsp.focus({{ window = "address:{there["address"]}" }})', env)
        if same and shown:
            return
        rules = ""
    else:
        _dispatch(f'hl.dsp.focus({{ workspace = "{NONE_OPEN}" }})', env)
        rules = f', {{ workspace = "{NONE_OPEN}" }}'
    # Hyprland starts it, not hubd: a browser it opens outlives hubd.
    line = json.dumps(shlex.join(argv), ensure_ascii=False)
    _dispatch(f"hl.dsp.exec_cmd({line}{rules})", env)
