import json
import shutil
import subprocess
from pathlib import Path

import pytest

from hubd import browser
from hubd.runners.base import Unavailable

TITLE = "demo 01 · report"


class Desktop:
    """A fake `hyprctl` and default-browser tools. `windows` None: no Hyprland."""

    def __init__(self, windows: list[dict] | None, answer: str = "ok") -> None:
        self.windows, self.answer = windows, answer
        self.dispatched: list[str] = []
        self.spawned: list[list[str]] = []

    def run(self, argv: list[str], **kw) -> subprocess.CompletedProcess:
        out = ""
        if argv[0] == "xdg-settings":
            out = "omarchy-browser.desktop\n"  # as on Omarchy: not the browser itself
        elif argv[0] == "xdg-mime":
            out = "zen.desktop\n"
        elif argv[1:] == ["clients", "-j"]:
            out = "HYPRLAND_INSTANCE_SIGNATURE not set" if self.windows is None else ""
            out = out or json.dumps(self.windows)
        elif argv[0] == "hyprctl":
            self.dispatched.append(argv[2])
            out = self.answer
        else:
            raise FileNotFoundError(argv[0])
        return subprocess.CompletedProcess(argv, 0, out, "")


def window(address: str, workspace: int, last: int, klass: str = "zen", title: str = "x") -> dict:
    ids = {"address": address, "class": klass, "title": title, "focusHistoryID": last}
    return ids | {"workspace": {"id": workspace}}


@pytest.fixture
def desktop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    entry = tmp_path / "data" / "applications" / "zen.desktop"
    entry.parent.mkdir(parents=True)
    exe = tmp_path / "zen-bin"
    exe.write_text("#!/bin/sh\n")
    exe.chmod(0o755)
    entry.write_text(
        f"[Desktop Entry]\nType=Application\nName=Zen\nExec={exe} %u\nStartupWMClass=zen\n"
    )
    env = {"XDG_DATA_HOME": str(tmp_path / "data"), "PATH": str(tmp_path)}
    env["XDG_DATA_DIRS"] = str(tmp_path / "none")  # not this PC's browsers
    monkeypatch.setattr(browser.session, "env", lambda: env)
    monkeypatch.setattr(browser, "PAGES", tmp_path / "pages")
    monkeypatch.setattr(browser.report_page, "render", lambda text, base, title: f"<p>{text}")

    def make(windows: list[dict] | None, answer: str = "ok") -> Desktop:
        d = Desktop(windows, answer)
        monkeypatch.setattr(subprocess, "run", d.run)
        monkeypatch.setattr(subprocess, "Popen", lambda argv, **kw: d.spawned.append(argv))
        return d

    return make


def opened(d: Desktop, text: str = "a") -> list[str]:
    browser.open_report(text, Path("/vault/reports/01"), TITLE)
    return d.dispatched


@pytest.mark.parametrize("workspace", [1, 7])
def test_a_tab_in_the_open_window_wherever_it_is(desktop, workspace: int) -> None:
    d = desktop([window("0xf", 2, 0, "foot"), window("0xa", workspace, 1)])
    focus, start = opened(d)
    assert focus == 'hl.dsp.focus({ window = "address:0xa" })'
    assert start.startswith("hl.dsp.exec_cmd(") and ".html" in start and "zen-bin" in start
    assert "workspace" not in start  # no second window, no jump


def test_two_windows_the_last_focused_one(desktop) -> None:
    d = desktop([window("0xa", 1, 5), window("0xb", 4, 2)])
    assert opened(d)[0] == 'hl.dsp.focus({ window = "address:0xb" })'


def test_no_browser_open_starts_on_workspace_1(desktop) -> None:
    d = desktop([window("0xf", 2, 0, "foot"), window("0xs", 3, 1, "sprint-hub-app")])
    focus, start = opened(d)
    assert focus == 'hl.dsp.focus({ workspace = "1" })'
    assert start.endswith(', { workspace = "1" })')


def test_without_hyprland_only_the_browser(desktop) -> None:
    d = desktop(None)
    assert opened(d) == []
    assert d.spawned[0][0].endswith("zen-bin") and d.spawned[0][1].startswith("file://")


def test_the_same_page_on_show_gets_no_second_tab(desktop) -> None:
    opened(desktop([window("0xa", 1, 0)]))
    shown = [window("0xa", 1, 0), window("0xb", 4, 1, title=f"{TITLE} — Zen Browser")]
    assert opened(desktop(shown)) == ['hl.dsp.focus({ window = "address:0xb" })']
    # The report changed: the tab on show is old, so a new one.
    assert len(opened(desktop(shown), "b")) == 2


def test_hyprctl_refusing_is_one_line(desktop) -> None:
    with pytest.raises(Unavailable, match="hyprctl said no such window"):
        opened(desktop([window("0xa", 1, 0)], "no such window"))


def test_no_default_browser(desktop, tmp_path: Path) -> None:
    d = desktop([])
    shutil.rmtree(tmp_path / "data")
    with pytest.raises(Unavailable, match="no default browser"):
        opened(d)
