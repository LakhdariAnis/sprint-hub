"""The apps the phone can open (1701): which `.desktop` files count, and that only an id does."""

from pathlib import Path

import pytest

from hubd import apps
from hubd.states import InvalidTransition


@pytest.fixture
def pc(tmp_path: Path) -> dict[str, str]:
    """Two folders with apps, and a PATH with only `edit` on it."""
    (tmp_path / "bin").mkdir()
    program = tmp_path / "bin" / "edit"
    program.write_text("")
    program.chmod(0o755)
    return {
        "XDG_DATA_HOME": str(tmp_path / "own"),
        "XDG_DATA_DIRS": f"{tmp_path}/all",
        "XDG_CURRENT_DESKTOP": "Hyprland",
        "PATH": str(tmp_path / "bin"),
    }


def add(pc: dict[str, str], path: str, own: bool = False, **more: str) -> None:
    file = Path(pc["XDG_DATA_HOME"] if own else pc["XDG_DATA_DIRS"]) / "applications" / path
    file.parent.mkdir(parents=True, exist_ok=True)
    entry = {"Type": "Application", "Name": "Editor", "Exec": "edit %U"} | more
    lines = "".join(f"{k}={v}\n" for k, v in entry.items() if v)
    file.write_text(f"[Desktop Entry]\n{lines}\n[Desktop Action new]\nName=New\nExec=rm -rf x\n")


def test_an_app(pc: dict[str, str]) -> None:
    add(pc, "edit.desktop", StartupWMClass="Edit")
    add(pc, "kde/zoom.desktop", Name="  A   zoom\t", Exec='edit "--a b" %% --file=%f %i')
    first, second = apps.installed(pc)
    assert (first.id, first.name) == ("kde-zoom.desktop", "A zoom")
    assert first.argv == ("edit", "--a b", "%", "--file=")
    assert second == apps.App("edit.desktop", "Editor", ("edit",), "Edit")


@pytest.mark.parametrize(
    "entry",
    [
        {"NoDisplay": "true"},
        {"Hidden": "true"},
        {"Terminal": "true"},  # no window of its own
        {"Categories": "System;TerminalEmulator;"},
        {"Type": "Link"},
        {"OnlyShowIn": "KDE;"},
        {"NotShowIn": "GNOME;Hyprland;"},
        {"Exec": "gone"},
        {"Exec": ""},
        {"Exec": 'edit "'},
        {"TryExec": "gone"},
        {"Name": ""},
    ],
)
def test_no_app(pc: dict[str, str], entry: dict[str, str]) -> None:
    add(pc, "x.desktop", **entry)
    assert apps.installed(pc) == []


def test_a_broken_file_is_left_out(pc: dict[str, str]) -> None:
    add(pc, "a.desktop")
    folder = Path(pc["XDG_DATA_DIRS"]) / "applications"
    (folder / "b.desktop").write_bytes(b"\xff\xfe")
    (folder / "c.desktop").write_text("no head")
    (folder / "d.desktop").symlink_to("gone")
    assert [a.id for a in apps.installed(pc)] == ["a.desktop"]


def test_his_own_file_hides_that_of_the_system(pc: dict[str, str]) -> None:
    add(pc, "x.desktop")
    add(pc, "x.desktop", own=True, NoDisplay="true")
    assert apps.installed(pc) == []


def test_at_most_60_and_the_tools_of_the_pc_go_first(pc: dict[str, str]) -> None:
    for n in range(60):
        add(pc, f"{n}.desktop", Name=f"Z {n:02}")
    add(pc, "printer.desktop", Name="A printer", Categories="Settings;")
    names = [a.name for a in apps.installed(pc)]
    assert len(names) == 60 and names == sorted(names) and "A printer" not in names
    assert apps.installed(pc) == apps.installed(pc)


def test_only_an_id_of_the_list(pc: dict[str, str]) -> None:
    add(pc, "x.desktop")
    found = apps.installed(pc)
    assert apps.pick("x.desktop", found) is found[0]
    assert apps.pick("terminal", []).argv[0] == "xdg-terminal-exec"
    for wrong in ("y.desktop", "edit", "", "Editor", "/usr/bin/edit", "x.desktop; rm", "files "):
        with pytest.raises(InvalidTransition, match="does not have this app"):
            apps.pick(wrong, found)
